"""Versioned expenses, verified coverage and on-demand Bank of Russia rates."""

import re
import ssl
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener
from urllib.request import Request as UrlRequest
from uuid import UUID
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

import certifi
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from fastapi import APIRouter, Request
from pydantic import Field, StrictInt
from sqlalchemy import func, insert, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from services.api.db.schema import (
    company_profile,
    exchange_rate_snapshot,
    hiring_cost,
    hiring_cost_revision,
    vacancy,
    vacancy_cost_coverage,
)
from services.api.local_store import (
    Cursor,
    Limit,
    LocalModel,
    Text,
    engine_for,
    mutation,
    page,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.vacancies import Currency, Money

router = APIRouter(prefix="/v1")
CBR_SOURCE = "https://www.cbr.ru/scripts/XML_daily.asp"
MAX_RATE_BODY = 256_000
ZERO_DIGITS = {"JPY", "KRW", "VND", "XAF", "XOF"}
THREE_DIGITS = {"BHD", "KWD", "OMR", "TND", "JOD"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class ExpenseInput(LocalModel):
    category: Text
    currency: Currency
    amount_minor: Money
    incurred_on: date
    source: Text
    source_ref: Text


class CoverageInput(LocalModel):
    expected_revision: Annotated[StrictInt, Field(ge=0)]
    covered_through: date | None
    author: Text


class RateRequest(LocalModel):
    snapshot_on: date


def minor_digits(currency: str) -> int:
    if currency in ZERO_DIGITS:
        return 0
    if currency in THREE_DIGITS:
        return 3
    return 2


def _cbr_rates(data: bytes, day: date) -> list[dict]:
    root = fromstring(data)
    effective = datetime.strptime(root.attrib["Date"], "%d.%m.%Y").date()
    if root.tag != "ValCurs" or effective > day:
        raise ValueError("Unexpected Bank of Russia rate date or format.")
    rates = []
    seen = set()
    for item in root.findall("Valute"):
        currency = item.findtext("CharCode", "").strip()
        nominal = int(item.findtext("Nominal", "0"))
        value = Decimal(item.findtext("Value", "").replace(",", "."))
        if (
            not re.fullmatch(r"[A-Z]{3}", currency)
            or currency in seen
            or nominal <= 0
            or not value.is_finite()
            or value <= 0
        ):
            raise ValueError("Invalid Bank of Russia rate entry.")
        seen.add(currency)
        rates.append(
            {
                "currency": currency,
                "snapshot_on": day,
                "effective_on": effective,
                "rub_per_unit": format(value / nominal, "f"),
                "source": CBR_SOURCE,
            }
        )
    if not rates:
        raise ValueError("Bank of Russia returned no rates.")
    return rates


def fetch_cbr_rates(day: date) -> list[dict]:
    query = urlencode({"date_req": day.strftime("%d/%m/%Y")})
    request = UrlRequest(
        CBR_SOURCE + "?" + query, headers={"User-Agent": "PRISM-AI/1.0"}
    )
    try:
        context = ssl.create_default_context(cafile=certifi.where())
        with build_opener(
            ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context)
        ).open(request, timeout=10) as response:
            data = response.read(MAX_RATE_BODY + 1)
        if len(data) > MAX_RATE_BODY:
            raise ValueError("Exchange rate response exceeds the limit.")
        return _cbr_rates(data, day)
    except (
        OSError,
        URLError,
        TimeoutError,
        ValueError,
        InvalidOperation,
        ParseError,
        DefusedXmlException,
        KeyError,
    ):
        raise ApiError(
            503,
            "rates_unavailable",
            "Банк России не вернул проверяемые курсы. Повторите позже.",
        ) from None


def _profile_zone(db, role) -> ZoneInfo:
    profile = row_by_id(db, company_profile, role["company_id"])
    return ZoneInfo(profile["timezone"])


def _coverage(db, vacancy_id: str, cutoff: int | None = None):
    query = select(vacancy_cost_coverage).where(
        vacancy_cost_coverage.c.vacancy_id == vacancy_id
    )
    if cutoff is not None:
        query = query.where(vacancy_cost_coverage.c.available_at <= cutoff)
    return (
        db.execute(query.order_by(vacancy_cost_coverage.c.revision.desc()).limit(1))
        .mappings()
        .one_or_none()
    )


def _coverage_view(row):
    if row is None:
        return {
            "revision": 0,
            "covered_through": None,
            "author": None,
            "available_at": None,
        }
    return {
        "revision": row["revision"],
        "covered_through": row["covered_through"].isoformat()
        if row["covered_through"]
        else None,
        "author": row["author"],
        "available_at": instant(row["available_at"]),
    }


def _fx(db, currency, day):
    return (
        db.execute(
            select(exchange_rate_snapshot).where(
                exchange_rate_snapshot.c.currency == currency,
                exchange_rate_snapshot.c.snapshot_on == day,
            )
        )
        .mappings()
        .one_or_none()
    )


def _expense_view(row):
    return {
        key: row[key]
        for key in (
            "id",
            "category",
            "currency",
            "amount_minor",
            "amount_rub_kopecks",
            "incurred_on",
            "source",
            "source_ref",
            "fx_rate",
            "fx_date",
            "fx_source",
        )
    } | {
        "incurred_on": row["incurred_on"].isoformat(),
        "fx_date": row["fx_date"].isoformat() if row["fx_date"] else None,
        "available_at": instant(row["available_at"]),
    }


def historical_expenses(db, vacancy_ids, cutoff):
    revisions = hiring_cost_revision
    newest = (
        select(revisions.c.cost_id, func.max(revisions.c.available_at).label("at"))
        .where(revisions.c.available_at <= cutoff)
        .group_by(revisions.c.cost_id)
        .subquery()
    )
    return db.execute(
        select(
            hiring_cost.c.vacancy_id,
            hiring_cost.c.id,
            revisions.c.available_at,
            revisions.c["values"],
        )
        .join(revisions, revisions.c.cost_id == hiring_cost.c.id)
        .join(
            newest,
            (newest.c.cost_id == revisions.c.cost_id)
            & (newest.c.at == revisions.c.available_at),
        )
        .where(hiring_cost.c.vacancy_id.in_(vacancy_ids))
    ).mappings()


@router.get("/vacancies/{vacancy_id}/costs")
def list_costs(
    request: Request, vacancy_id: UUID, limit: Limit = 25, cursor: Cursor = None
):
    with engine_for(request).connect() as db:
        row_by_id(db, vacancy, str(vacancy_id))
        return page(
            db,
            select(hiring_cost).where(hiring_cost.c.vacancy_id == str(vacancy_id)),
            func.strftime("%Y-%m-%d", hiring_cost.c.incurred_on),
            hiring_cost.c.id,
            descending=True,
            limit=limit,
            cursor=cursor,
            scope=("costs", str(vacancy_id)),
            present=_expense_view,
        )


@router.post("/vacancies/{vacancy_id}/costs")
def upsert_cost(
    request: Request,
    vacancy_id: UUID,
    body: ExpenseInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        role = row_by_id(db, vacancy, str(vacancy_id))
        today = datetime.now(_profile_zone(db, role)).date()
        if body.incurred_on > today or role["archived_at"]:
            raise ApiError(
                422,
                "invalid_expense",
                "Расход относится к активной вакансии и прошедшей дате.",
            )
        now = now_micros()
        rate = _fx(db, body.currency, today) if body.currency != "RUB" else None
        rub = body.amount_minor if body.currency == "RUB" else None
        if rate:
            converted = (
                Decimal(body.amount_minor).scaleb(-minor_digits(body.currency))
                * Decimal(rate["rub_per_unit"])
                * 100
            )
            rub = int(converted.quantize(Decimal(1), rounding=ROUND_HALF_UP))
            if rub > 9_007_199_254_740_991:
                raise ApiError(
                    422,
                    "invalid_expense",
                    "Сумма после пересчёта превышает допустимый диапазон.",
                )
        attrs = body.model_dump() | {
            "amount_rub_kopecks": rub,
            "fx_rate": rate["rub_per_unit"] if rate else None,
            "fx_date": rate["snapshot_on"] if rate else None,
            "fx_source": rate["source"] if rate else None,
            "available_at": now,
        }
        saved = (
            db.execute(
                sqlite_insert(hiring_cost)
                .values(vacancy_id=str(vacancy_id), **attrs)
                .on_conflict_do_update(
                    index_elements=[
                        hiring_cost.c.vacancy_id,
                        hiring_cost.c.source,
                        hiring_cost.c.source_ref,
                    ],
                    set_=attrs,
                )
                .returning(hiring_cost)
            )
            .mappings()
            .one()
        )
        db.execute(
            insert(hiring_cost_revision).values(
                cost_id=saved["id"],
                available_at=now,
                values=body.model_dump(mode="json"),
            )
        )
        return _expense_view(saved)

    return mutation(request, idempotency_key, body, write)


@router.get("/vacancies/{vacancy_id}/cost-coverage")
def get_coverage(request: Request, vacancy_id: UUID):
    with engine_for(request).connect() as db:
        row_by_id(db, vacancy, str(vacancy_id))
        return _coverage_view(_coverage(db, str(vacancy_id)))


@router.post("/vacancies/{vacancy_id}/cost-coverage")
def record_coverage(
    request: Request,
    vacancy_id: UUID,
    body: CoverageInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        role = row_by_id(db, vacancy, str(vacancy_id))
        if (
            body.covered_through
            and body.covered_through > datetime.now(_profile_zone(db, role)).date()
        ):
            raise ApiError(
                422,
                "invalid_coverage",
                "Полноту расходов можно подтвердить только по наступившую дату.",
            )
        current = _coverage(db, str(vacancy_id))
        revision = current["revision"] if current else 0
        if revision != body.expected_revision:
            raise ApiError(409, "revision_conflict", "Полнота расходов уже изменилась.")
        row = (
            db.execute(
                insert(vacancy_cost_coverage)
                .values(
                    vacancy_id=str(vacancy_id),
                    revision=revision + 1,
                    covered_through=body.covered_through,
                    author=body.author,
                    available_at=now_micros(),
                )
                .returning(vacancy_cost_coverage)
            )
            .mappings()
            .one()
        )
        return _coverage_view(row)

    return mutation(request, idempotency_key, body, write)


@router.post("/fx/snapshots")
def capture_rates(request: Request, body: RateRequest, idempotency_key: IdempotencyKey):
    engine = engine_for(request)
    if body.snapshot_on > datetime.now(ZoneInfo("Europe/Moscow")).date():
        raise ApiError(422, "invalid_exchange_date", "Выберите наступившую дату.")
    with engine.connect() as db:
        existing = (
            db.execute(
                select(exchange_rate_snapshot.c.currency).where(
                    exchange_rate_snapshot.c.snapshot_on == body.snapshot_on
                )
            )
            .scalars()
            .all()
        )
    rates = fetch_cbr_rates(body.snapshot_on) if not existing else []

    def write(db):
        if rates:
            db.execute(
                sqlite_insert(exchange_rate_snapshot).on_conflict_do_nothing(
                    index_elements=[
                        exchange_rate_snapshot.c.snapshot_on,
                        exchange_rate_snapshot.c.currency,
                    ]
                ),
                [entry | {"fetched_at": now_micros()} for entry in rates],
            )
        count = db.execute(
            select(func.count())
            .select_from(exchange_rate_snapshot)
            .where(
                exchange_rate_snapshot.c.snapshot_on == body.snapshot_on,
            )
        ).scalar_one()
        return {
            "snapshot_on": body.snapshot_on.isoformat(),
            "currencies": count,
            "source": CBR_SOURCE,
        }

    return mutation(request, idempotency_key, body, write)
