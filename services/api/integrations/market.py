"""Public vacancies, explicit captures and dated local comparison."""

import json
import re
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from statistics import mean, median
from time import monotonic, sleep
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field, model_validator
from sqlalchemy import insert, select, update

from services.api.db.schema import (
    company_profile,
    import_job,
    market_snapshot,
    vacancy,
    vacancy_requirements,
)
from services.api.integrations.http import request_json
from services.api.jobs import JobExecution, _queue
from services.api.local_store import (
    Cursor,
    Limit,
    LocalModel,
    engine_for,
    mutation,
    page,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.settings import DEFAULTS as PROFILE_DEFAULTS
from services.api.settings import TRUDVSEM_API, trudvsem_api_url
from services.api.vacancies import Currency, Money

router = APIRouter(prefix="/v1/market")
API = "https://api.hh.ru"
MAX_SEARCH_ITEMS = 2_000
PAGE_SIZE = 20
MAX_CAPTURE = 60
STALE_MICROS = 86_400_000_000
UUID_PATTERN = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
TRUDVSEM_PATH = re.compile(
    rf"/vacancy/card/([0-9]{{1,20}}|{UUID_PATTERN})/({UUID_PATTERN})"
)
DirectoryId = Annotated[
    str, Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_]+$")
]


class MarketQuery(LocalModel):
    provider: Literal["trudvsem", "hh_ru"] = "trudvsem"
    query: str = Field(min_length=1, max_length=200)
    area: DirectoryId | None = None
    professional_role: DirectoryId | None = None
    salary_minor: Money | None = None
    currency: Currency | None = None
    employment: DirectoryId | None = None
    schedule: DirectoryId | None = None
    work_format: DirectoryId | None = None
    synonyms: list[Annotated[str, Field(min_length=1, max_length=70)]] = Field(
        default_factory=list, max_length=5
    )
    result_limit: Annotated[int, Field(ge=1, le=100)] | None = None

    @model_validator(mode="after")
    def check_provider_filters(self):
        if self.provider == "trudvsem" and (
            not self.query.strip()
            or (self.area is not None and not re.fullmatch(r"[0-9]{13}", self.area))
            or self.synonyms
            or any(
                getattr(self, field) is not None
                for field in (
                    "professional_role",
                    "salary_minor",
                    "currency",
                    "employment",
                    "schedule",
                    "work_format",
                )
            )
        ):
            raise ValueError(
                "Работа России поддерживает поиск по тексту и коду региона."
            )
        if self.provider == "hh_ru" and self.result_limit is not None:
            raise ValueError("Лимит снимка доступен для источника «Работа России».")
        return self


class ScheduleInput(LocalModel):
    filters: MarketQuery
    interval_minutes: Annotated[int, Field(ge=15, le=1440)] | None


class MarketImport(LocalModel):
    snapshot_id: UUID
    provider_id: Annotated[str, Field(pattern=rf"^(?:[0-9]{{1,20}}|{UUID_PATTERN})$")]


class PublicLink(LocalModel):
    url: str = Field(min_length=1, max_length=500)


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, _attributes):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"br", "p", "li", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _plain_html(value):
    parser = _PlainText()
    parser.feed(str(value or "")[:100_000])
    return "\n".join(
        " ".join(line.split())
        for line in "".join(parser.parts).splitlines()
        if line.strip()
    )[:30_000]


def _search_params(query, page_number):
    text = query.query
    if query.synonyms:
        text = " OR ".join(
            f"({value})" for value in dict.fromkeys([query.query, *query.synonyms])
        )
    params = {"text": text, "page": page_number, "per_page": PAGE_SIZE}
    for field in ("area", "professional_role", "employment", "schedule", "work_format"):
        if value := getattr(query, field):
            params[field] = value
    if query.salary_minor is not None:
        params["salary"] = (query.salary_minor + 99) // 100
        params["only_with_salary"] = "true"
    if query.currency:
        params["currency"] = "RUR" if query.currency == "RUB" else query.currency
    return params


def _public_url(value: str, identity: str) -> str:
    try:
        url = urlsplit(str(value or ""))
        if (
            url.scheme == "https"
            and url.hostname
            and (url.hostname == "hh.ru" or url.hostname.endswith(".hh.ru"))
            and url.port in (None, 443)
            and not (url.username or url.password)
            and url.path == f"/vacancy/{identity}"
        ):
            return url._replace(query="", fragment="").geturl()
    except ValueError:
        pass
    return f"https://hh.ru/vacancy/{identity}"


def _listing(item):
    identity, title = str(item.get("id", "")), str(item.get("name", "")).strip()
    if not re.fullmatch(r"[0-9]{1,20}", identity) or not title:
        raise ApiError(
            502,
            "market_invalid_response",
            "hh.ru вернул карточку в неизвестном формате.",
        )
    salary = item.get("salary_range") or item.get("salary") or {}
    if not isinstance(salary, dict) or any(
        not isinstance(item[key], dict)
        for key in ("employer", "area")
        if item.get(key) is not None
    ):
        raise ApiError(
            502,
            "market_invalid_response",
            "hh.ru вернул карточку в неизвестном формате.",
        )
    currency = salary.get("currency")

    def amount(key):
        value = salary.get(key)
        return (
            int(value * 100)
            if isinstance(value, int | float) and 0 <= value <= 10_000_000_000
            else None
        )

    roles = [
        entry.get("name")
        for entry in item.get("professional_roles", []) or []
        if isinstance(entry, dict) and entry.get("name")
    ]
    known = {
        "provider_id": identity,
        "title": title[:200],
        "url": _public_url(item.get("alternate_url"), identity),
        "employer": (item.get("employer") or {}).get("name"),
        "location": (item.get("area") or {}).get("name"),
        "published_at": item.get("published_at"),
        "description": _plain_html(item.get("description")),
        "skills": [
            entry["name"][:200]
            for entry in item.get("key_skills", []) or []
            if isinstance(entry, dict) and isinstance(entry.get("name"), str)
        ][:100],
        "role_family": roles[0] if roles else None,
        "salary_min_minor": amount("from"),
        "salary_max_minor": amount("to"),
        "salary_currency": "RUB" if currency == "RUR" else currency,
        "salary_gross": salary.get("gross"),
    }
    return {key: value for key, value in known.items() if value is not None}


class MarketProvider:
    """Fetch only documented public vacancy endpoints."""

    def __init__(self, contact: str):
        self.headers = {"HH-User-Agent": f"PRISM-AI/0.1 ({contact})"}

    def _get(self, path, params=None):
        request = request_json(f"{API}{path}", query=params, headers=self.headers)
        if request.status in {0, 500, 502, 503, 504}:
            sleep(0.35)
            request = request_json(f"{API}{path}", query=params, headers=self.headers)
        data = request.data if isinstance(request.data, dict) else {}
        errors = data.get("errors") or []
        if any(
            isinstance(item, dict) and "captcha" in str(item.get("type", "")).lower()
            for item in errors
        ) or data.get("captcha_url"):
            raise ApiError(
                403, "market_captcha", "hh.ru потребовал CAPTCHA. Запрос остановлен."
            )
        if request.status == 403:
            raise ApiError(
                403, "market_forbidden", "hh.ru отказал в доступе к публичному запросу."
            )
        if request.status == 429:
            raise ApiError(
                429, "market_rate_limit", "hh.ru ограничил частоту запросов."
            )
        if request.status == 400:
            raise ApiError(
                400, "market_invalid_filters", "hh.ru отклонил параметры поиска."
            )
        if request.status == 404:
            raise ApiError(404, "market_vacancy_missing", "Вакансия больше недоступна.")
        if request.status != 200:
            raise ApiError(503, "market_unavailable", "hh.ru сейчас недоступен.")
        if not data:
            raise ApiError(
                502, "market_invalid_response", "hh.ru вернул неизвестный формат."
            )
        return data

    def detail(self, identity: str):
        if not re.fullmatch(r"[0-9]{1,20}", identity):
            raise ApiError(
                422,
                "market_invalid_link",
                "Укажите числовой идентификатор вакансии hh.ru.",
            )
        return _listing(self._get(f"/vacancies/{identity}"))

    def capture(self, query: MarketQuery, execution: JobExecution):
        candidates = {}
        page_number, found = 0, 0
        while (
            len(candidates) < MAX_CAPTURE
            and page_number < MAX_SEARCH_ITEMS // PAGE_SIZE
        ):
            if not execution.is_active():
                return None
            response = self._get("/vacancies", _search_params(query, page_number))
            items, pages = response.get("items"), response.get("pages")
            found = response.get("found")
            if (
                not isinstance(items, list)
                or type(pages) is not int
                or type(found) is not int
                or min(pages, found) < 0
            ):
                raise ApiError(
                    502,
                    "market_invalid_response",
                    "hh.ru вернул неизвестный формат выдачи.",
                )
            for item in items:
                if isinstance(item, dict):
                    view = _listing(item)
                    candidates.setdefault(view["provider_id"], view)
            page_number += 1
            if page_number >= pages or not items:
                break
        listings = list(candidates.values())[:MAX_CAPTURE]
        checked = []
        for index, listing in enumerate(listings):
            if not execution.progress(index, len(listings)):
                return None
            try:
                checked.append(listing | self.detail(listing["provider_id"]))
            except ApiError as error:
                if error.code == "market_vacancy_missing":
                    continue
                raise
            sleep(0.12)
        if not execution.progress(len(listings), len(listings)):
            return None
        return {
            "items": checked,
            "found": found,
            "limit_reached": found > len(listings),
        }


def _trudvsem_link(value):
    try:
        url = urlsplit(str(value or ""))
        match = TRUDVSEM_PATH.fullmatch(url.path)
        if (
            match
            and url.scheme in {"http", "https"}
            and url.hostname in {"trudvsem.ru", "www.trudvsem.ru"}
            and url.port in (None, 443 if url.scheme == "https" else 80)
            and url.username is None
            and url.password is None
        ):
            return match.groups()
    except ValueError:
        pass
    return None


def _trudvsem_amount(value):
    match = re.fullmatch(r"([0-9]{1,10})(?:\.([0-9]{1,2}))?", str(value))
    if match:
        amount = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
        return amount or None
    return None


def _object(value):
    return value if isinstance(value, dict) else {}


def _trudvsem_listing(entry):
    item = entry.get("vacancy") if isinstance(entry, dict) else None
    if not isinstance(item, dict):
        raise ApiError(
            502, "market_invalid_response", "Не удалось прочитать карточку вакансии."
        )
    identity = str(item.get("id", "")).lower()
    title = _plain_html(item.get("job-name"))
    link = _trudvsem_link(item.get("vac_url"))
    if not title or not link or identity != link[1].lower():
        raise ApiError(
            502, "market_invalid_response", "Не удалось прочитать карточку вакансии."
        )
    requirement = _object(item.get("requirement"))
    experience = str(requirement.get("experience", ""))
    sections = dict.fromkeys(
        _plain_html(value)
        for value in (
            item.get("duty"),
            requirement.get("qualification"),
            item.get("requirements"),
        )
    )
    skills = item.get("skills")
    minimum, maximum = (
        _trudvsem_amount(item.get(key)) for key in ("salary_min", "salary_max")
    )
    currency = str(item.get("currency") or "").strip(" «»").upper()
    if currency in {"RUR", "РУБ", "РУБ."}:
        currency = "RUB"
    fields = {
        "provider_id": identity,
        "title": title[:200],
        "url": f"https://trudvsem.ru/vacancy/card/{link[0]}/{link[1]}",
        "employer": _object(item.get("company")).get("name"),
        "location": _object(item.get("region")).get("name"),
        "role_family": _object(item.get("category")).get("specialisation"),
        "published_at": item.get("creation-date"),
        "experience_months": int(experience) * 12
        if re.fullmatch(r"[0-9]{1,2}", experience)
        else None,
        "description": "\n\n".join(filter(None, sections))[:30_000],
        "skills": list(
            dict.fromkeys(
                skill.strip()[:200]
                for skill in skills
                if isinstance(skill, str) and skill.strip()
            )
        )[:100]
        if isinstance(skills, list)
        else [],
        "salary_min_minor": minimum,
        "salary_max_minor": maximum,
        "salary_currency": currency
        if (minimum or maximum) and re.fullmatch(r"[A-Z]{3}", currency)
        else None,
    }
    return {key: value for key, value in fields.items() if value is not None}


class TrudvsemProvider:
    """Read only the public open-data vacancy API, without credentials."""

    def __init__(self, api_url=TRUDVSEM_API):
        self.api_url = api_url

    def _get(self, path="", params=None):
        url = f"{self.api_url}{path}"
        reply = request_json(url, query=params, timeout=15)
        if reply.status in {0, 500, 502, 503, 504}:
            sleep(0.35)
            reply = request_json(url, query=params, timeout=15)
        data = reply.data if isinstance(reply.data, dict) else {}
        status = str(data.get("status")) if reply.status == 200 else str(reply.status)
        failures = {
            "400": (
                400,
                "market_invalid_filters",
                "Источник отклонил параметры поиска.",
            ),
            "403": (403, "market_forbidden", "Источник отказал в доступе."),
            "404": (404, "market_vacancy_missing", "Вакансия больше недоступна."),
            "429": (429, "market_rate_limit", "Источник ограничил частоту запросов."),
        }
        if status in failures:
            raise ApiError(*failures[status])
        if reply.status != 200 or status.startswith("5"):
            raise ApiError(
                503, "market_unavailable", "Сервис «Работа России» сейчас недоступен."
            )
        meta, results = data.get("meta"), data.get("results")
        total = str(meta.get("total")) if isinstance(meta, dict) else ""
        items = results.get("vacancies") if isinstance(results, dict) else None
        if status == "200" and total == "0" and results == {}:
            return 0, []
        if (
            status != "200"
            or not re.fullmatch(r"[0-9]{1,10}", total)
            or not isinstance(items, list)
        ):
            raise ApiError(
                502, "market_invalid_response", "Источник вернул неизвестный формат."
            )
        return int(total), items

    def detail(self, company, identity):
        _, items = self._get(f"/vacancy/{company}/{identity}")
        if not items:
            raise ApiError(404, "market_vacancy_missing", "Вакансия больше недоступна.")
        result = _trudvsem_listing(items[0])
        if result["provider_id"] != identity.lower():
            raise ApiError(
                502, "market_invalid_response", "Источник вернул другую вакансию."
            )
        return result

    def capture(self, query: MarketQuery, execution: JobExecution):
        path = f"/region/{query.area}" if query.area else ""
        limit = query.result_limit or MAX_CAPTURE
        page_size = min(limit, PAGE_SIZE)
        listings = {}
        found = 0
        for offset in range(10):
            if not execution.is_active():
                return None
            total, items = self._get(
                path,
                {"text": query.query.strip(), "limit": page_size, "offset": offset},
            )
            if offset == 0:
                found = total
            for entry in items:
                listing = _trudvsem_listing(entry)
                listings.setdefault(listing["provider_id"], listing)
            collected = min(len(listings), limit)
            if not execution.progress(collected, max(collected, min(found, limit))):
                return None
            if len(listings) >= limit or not items or (offset + 1) * page_size >= total:
                break
        items = list(listings.values())[:limit]
        return {"items": items, "found": found, "limit_reached": found > len(items)}


def _stored_query(filters):
    return MarketQuery.model_validate({"provider": "hh_ru", **filters})


def _query_key(query):
    fields = query.model_dump(mode="json")
    if query.provider == "hh_ru":
        del fields["provider"], fields["result_limit"]
    return sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def _view(row):
    payload = row["vacancies"]
    return {
        "id": row["id"],
        "provider": row["provider"],
        "query_key": row["query_key"],
        "query": row["filters"] | {"provider": row["provider"]},
        "captured_at": instant(row["captured_at"]),
        "limit_reached": payload["limit_reached"],
        "listings": payload["items"],
        "found": payload["found"],
        "stale": now_micros() - row["captured_at"] > STALE_MICROS,
    }


def _provider_preferences(db):
    return (
        db.execute(select(company_profile.c.settings).limit(1)).scalar_one_or_none()
        or {}
    )


def _market_contact(db):
    contact = _provider_preferences(db).get("market_contact")
    if not contact:
        raise ApiError(
            422, "market_contact_required", "Укажите контакт для hh.ru в настройках."
        )
    return contact


def market_schedule(queue):
    due = {}
    interval_checked = 0

    def tick():
        nonlocal interval_checked
        now = monotonic()
        if now < interval_checked:
            return
        interval_checked = now + 10
        with queue.engine.connect() as db:
            config = (
                db.execute(
                    select(company_profile.c.settings).limit(1)
                ).scalar_one_or_none()
                or {}
            )
        rules = config.get("market_schedules", {})
        for key in list(due):
            if key not in rules:
                del due[key]
        for key, rule in rules.items():
            if rule["filters"].get("provider") != "trudvsem":
                continue
            minutes = rule["interval_minutes"]
            previous, timer = due.setdefault(key, (minutes, now + minutes * 60))
            if previous != minutes:
                due[key] = (minutes, now + minutes * 60)
                continue
            if now >= timer:
                due[key] = (minutes, now + minutes * 60)
                inputs = {"filters": rule["filters"]}
                with queue.engine.connect() as db:
                    pending = db.execute(
                        select(import_job.c.input_data).where(
                            import_job.c.kind == "market_capture",
                            import_job.c.state.in_(("queued", "running")),
                        )
                    ).scalars()
                    already_pending = any(entry == inputs for entry in pending)
                if not already_pending:
                    queue.enqueue(
                        "market_capture", f"schedule-{key}-{now_micros()}", inputs
                    )

    return tick


@router.get("/schedules")
def list_schedules(request: Request):
    with engine_for(request).connect() as db:
        settings = (
            db.execute(select(company_profile.c.settings).limit(1)).scalar_one_or_none()
            or {}
        )
        return {
            key: rule | {"filters": {"provider": "hh_ru", **rule["filters"]}}
            for key, rule in settings.get("market_schedules", {}).items()
        }


@router.post("/schedules")
def update_schedule(
    request: Request, body: ScheduleInput, idempotency_key: IdempotencyKey
):
    def save(db):
        profile = db.execute(select(company_profile).limit(1)).mappings().one_or_none()
        settings = profile["settings"] if profile else {}
        rules = dict(settings.get("market_schedules", {}))
        key = _query_key(body.filters)
        if body.interval_minutes is None:
            rules.pop(key, None)
        else:
            if body.filters.provider != "trudvsem":
                raise ApiError(
                    422,
                    "market_invalid_filters",
                    "Расписание доступно для источника «Работа России».",
                )
            if (
                body.filters.query.startswith("trudvsem.ru/vacancy/card/")
                or db.execute(
                    select(market_snapshot.c.id)
                    .where(market_snapshot.c.query_key == key)
                    .limit(1)
                ).scalar_one_or_none()
                is None
            ):
                raise ApiError(
                    422,
                    "market_schedule_needs_snapshot",
                    "Сначала сохраните снимок по этому запросу.",
                )
            if key not in rules and len(rules) >= 8:
                raise ApiError(
                    422,
                    "market_schedule_limit",
                    "Отключите один из восьми плановых запросов.",
                )
            rules[key] = {
                "interval_minutes": body.interval_minutes,
                "filters": body.filters.model_dump(mode="json"),
            }
        settings = settings | {"market_schedules": rules}
        if profile:
            db.execute(
                update(company_profile)
                .where(company_profile.c.id == profile["id"])
                .values(settings=settings)
            )
        elif rules:
            db.execute(
                insert(company_profile).values(**PROFILE_DEFAULTS, settings=settings)
            )
        return rules

    return mutation(request, idempotency_key, body, save)


def capture_market(execution: JobExecution, inputs: dict):
    query = _stored_query(inputs["filters"])
    query_key = _query_key(query)
    with execution.engine.connect() as db:
        provider = (
            TrudvsemProvider(trudvsem_api_url(_provider_preferences(db)))
            if query.provider == "trudvsem"
            else MarketProvider(_market_contact(db))
        )
    if identity := inputs.get("provider_id"):
        item = (
            provider.detail(inputs["company"], identity)
            if isinstance(provider, TrudvsemProvider)
            else provider.detail(identity)
        )
        payload = {
            "items": [item],
            "found": 1,
            "limit_reached": False,
        }
    else:
        payload = provider.capture(query, execution)
    if payload is None:
        return {}

    def save(db):
        snapshot_id = db.execute(
            insert(market_snapshot)
            .values(
                provider=query.provider,
                query_key=query_key,
                request_key=execution.job_id,
                filters=query.model_dump(mode="json", exclude_none=True),
                vacancies=payload,
                captured_at=now_micros(),
            )
            .returning(market_snapshot.c.id)
        ).scalar_one()
        return {"resource_id": snapshot_id, "succeeded": len(payload["items"])}

    execution.finish({}, save)
    return {}


@router.post("/snapshots", status_code=202)
def request_capture(
    request: Request, body: MarketQuery, idempotency_key: IdempotencyKey
):
    if body.provider == "hh_ru":
        with engine_for(request).connect() as db:
            _market_contact(db)
    return _queue(request).enqueue(
        "market_capture", idempotency_key, {"filters": body.model_dump(mode="json")}
    )


@router.post("/links", status_code=202)
def capture_link(request: Request, body: PublicLink, idempotency_key: IdempotencyKey):
    if link := _trudvsem_link(body.url):
        company, identity = link
        query = MarketQuery(query=f"trudvsem.ru/vacancy/card/{company}/{identity}")
        return _queue(request).enqueue(
            "market_capture",
            idempotency_key,
            {
                "filters": query.model_dump(mode="json"),
                "provider_id": identity,
                "company": company,
            },
        )
    try:
        parsed = urlsplit(body.url)
        identity = re.fullmatch(r"/vacancy/([0-9]{1,20})", parsed.path)
        valid = (
            identity
            and _public_url(body.url, identity[1])
            == parsed._replace(query="", fragment="").geturl()
        )
    except ValueError:
        valid = False
    if not valid:
        raise ApiError(
            422, "market_invalid_link", "Укажите публичную ссылку на карточку вакансии."
        )
    with engine_for(request).connect() as db:
        _market_contact(db)
    query = MarketQuery(provider="hh_ru", query=f"hh.ru/{identity[1]}")
    return _queue(request).enqueue(
        "market_capture",
        idempotency_key,
        {
            "filters": query.model_dump(mode="json"),
            "provider_id": identity[1],
        },
    )


@router.get("/snapshots")
def list_snapshots(
    request: Request,
    limit: Limit = 25,
    cursor: Cursor = None,
    query_key: str | None = None,
):
    query = select(market_snapshot)
    if query_key:
        query = query.where(market_snapshot.c.query_key == query_key)
    with engine_for(request).connect() as db:
        return page(
            db,
            query,
            market_snapshot.c.captured_at,
            market_snapshot.c.id,
            descending=True,
            limit=limit,
            cursor=cursor,
            scope=("market", query_key),
            present=_view,
        )


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(request: Request, snapshot_id: UUID):
    with engine_for(request).connect() as db:
        return _view(row_by_id(db, market_snapshot, str(snapshot_id)))


@router.get("/snapshots/{snapshot_id}/compare/{vacancy_id}")
def compare_market(request: Request, snapshot_id: UUID, vacancy_id: UUID):
    with engine_for(request).connect() as db:
        snapshot = _view(row_by_id(db, market_snapshot, str(snapshot_id)))
        role = row_by_id(db, vacancy, str(vacancy_id))
        criteria = (
            db.execute(
                select(vacancy_requirements.c.criteria)
                .where(
                    vacancy_requirements.c.vacancy_id == role["id"],
                )
                .order_by(vacancy_requirements.c.version.desc())
                .limit(1)
            ).scalar_one_or_none()
            or []
        )
    listings = snapshot["listings"]
    ruble_ranges = [
        item
        for item in listings
        if item.get("salary_currency") == "RUB"
        and item.get("salary_min_minor") is not None
        and item.get("salary_max_minor") is not None
        and item["salary_min_minor"] <= item["salary_max_minor"]
    ]
    comparable = [item for item in ruble_ranges if item.get("salary_gross") is True]
    advertised = [item for item in ruble_ranges if item.get("salary_gross") is None]
    experience = [
        item["experience_months"] for item in listings if "experience_months" in item
    ]
    required_experience = [
        item["minimum_months"]
        for item in criteria
        if item["kind"] == "experience"
        and item["mandatory"]
        and item.get("minimum_months") is not None
    ]
    skills_per_listing = [
        len(terms)
        for item in listings
        if (terms := {skill.casefold() for skill in item["skills"]})
    ]
    skills = Counter(skill for item in listings for skill in set(item["skills"]))
    normalized = [{skill.casefold() for skill in item["skills"]} for item in listings]
    descriptions = [
        " ".join(item["description"].casefold().split()) for item in listings
    ]
    local_skills = []
    for criterion in criteria:
        if criterion["kind"] == "skill":
            accepted = {
                term.casefold()
                for term in [criterion["label"], *criterion.get("synonyms", [])]
            }
            if snapshot["provider"] == "trudvsem":
                pattern = re.compile(
                    r"(?<!\w)(?:"
                    + "|".join(
                        re.escape(term) for term in sorted(accepted) if term.strip()
                    )
                    + r")(?!\w)"
                )
                count = sum(
                    bool(terms & accepted or pattern.search(description))
                    for terms, description in zip(normalized, descriptions, strict=True)
                )
            else:
                count = sum(bool(terms & accepted) for terms in normalized)
            local_skills.append((criterion["label"], count))
    return {
        "title": role["title"],
        "records": len(listings),
        "salary_n": len(comparable),
        "salary": _salary_summary(comparable),
        "advertised_salary_n": len(advertised),
        "advertised_salary": _salary_summary(advertised),
        "market_experience_months": _market_sample(experience),
        "local_experience_months": max(required_experience, default=None),
        "market_skill_counts": _market_sample(skills_per_listing),
        "local_skill_count": sum(item["kind"] == "skill" for item in criteria),
        "local_salary_min_minor": role["salary_min_minor"],
        "local_salary_max_minor": role["salary_max_minor"],
        "local_salary_currency": role["salary_currency"],
        "leading_skills": skills.most_common(20),
        "local_skills": local_skills,
    }


def _salary_summary(items):
    if len(items) < 30:
        return None
    return {
        "median_min_minor": median(item["salary_min_minor"] for item in items),
        "median_max_minor": median(item["salary_max_minor"] for item in items),
        "mean_min_minor": mean(item["salary_min_minor"] for item in items),
        "mean_max_minor": mean(item["salary_max_minor"] for item in items),
        "currency": "RUB",
    }


def _market_sample(values):
    return {"records": len(values), "mean": mean(values) if values else None}


@router.post("/import", status_code=202)
def prepare_market_import(
    request: Request, body: MarketImport, idempotency_key: IdempotencyKey
):
    with engine_for(request).connect() as db:
        snapshot = _view(row_by_id(db, market_snapshot, str(body.snapshot_id)))
    listing = next(
        (
            item
            for item in snapshot["listings"]
            if item["provider_id"] == body.provider_id
        ),
        None,
    )
    if listing is None:
        raise ApiError(
            404, "market_vacancy_missing", "Вакансия отсутствует в этом снимке."
        )
    lines = [
        f"Название: {listing['title']}",
        f"Профиль: {listing.get('role_family', '')}",
        f"Город: {listing.get('location', '')}",
        f"Источник: {listing['url']}",
        "",
        listing.get("description", ""),
    ]
    data = "\n".join(lines).encode()
    file = {
        "index": 0,
        "name": f"{'hh' if snapshot['provider'] == 'hh_ru' else 'trudvsem'}-{body.provider_id}.txt",
        "media_type": "text/plain",
        "size": len(data),
        "sha256": sha256(data).hexdigest(),
    }
    created = []

    def stage(job_id):
        created.append(request.app.state.documents.stage(job_id, 0, BytesIO(data)))

    try:
        return _queue(request).enqueue(
            "import_preview",
            idempotency_key,
            {
                "kind": "vacancy_text",
                "vacancy_id": None,
                "files": [file],
                "market_snapshot_id": str(body.snapshot_id),
            },
            prepare=stage,
        )
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
