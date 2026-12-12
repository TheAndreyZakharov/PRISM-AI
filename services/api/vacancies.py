"""Vacancy records and immutable requirement versions."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, Field, StringConstraints, field_validator
from sqlalchemy import func, insert, select, update

from services.api.db.schema import (
    company_profile,
    vacancy,
    vacancy_requirements,
    vacancy_timing,
)
from services.api.local_store import (
    OPERATOR,
    Archive,
    Cursor,
    Limit,
    LocalModel,
    Search,
    Text,
    archive_filter,
    engine_for,
    event_time,
    mutation,
    page,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros

VacancyStatus = Literal["draft", "open", "paused", "closed"]
AssessmentStage = Literal["screening", "assessment", "interview"]
Money = Annotated[int, Field(strict=True, ge=0, le=9_007_199_254_740_991)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Revision = Annotated[int, Field(strict=True, ge=1)]


class Criterion(LocalModel):
    key: Text
    label: Text
    kind: Literal["skill", "experience", "education", "certification"]
    mandatory: bool
    weight: Annotated[float, Field(ge=0, le=1)]
    minimum_months: Annotated[int, Field(ge=0)] | None = None
    synonyms: list[Text] = Field(default_factory=list, max_length=100)
    evidence_rule: Text | None = None
    source: Text | None = None


class RequirementsInput(LocalModel):
    criteria: list[Criterion] = Field(max_length=200)
    applicable_stages: list[AssessmentStage]
    reason: Text

    @field_validator("criteria")
    @classmethod
    def unique_criteria(cls, values):
        if len({item.key for item in values}) != len(values):
            raise ValueError("Criterion keys must be unique.")
        return values

    @field_validator("applicable_stages")
    @classmethod
    def unique_stages(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("Applicable stages must be unique.")
        return values


class RequirementsUpdate(RequirementsInput):
    expected_version: Revision


class VacancyFields(LocalModel):
    title: Text | None = None
    role_family: Text | None = None
    department: Text | None = None
    seniority: Text | None = None
    location: Text | None = None
    work_format: Text | None = None
    description: str = Field(default="", max_length=30000)
    team: Text | None = None
    salary_min_minor: Money | None = None
    salary_max_minor: Money | None = None
    salary_currency: Currency | None = None


class VacancyCreate(VacancyFields):
    title: Text
    role_family: Text
    requirements: RequirementsInput


class VacancyPatch(VacancyFields):
    status: VacancyStatus | None = None
    status_occurred_at: AwareDatetime | None = None
    archived: bool | None = None


STATUS_CHANGES = {
    "draft": {"open", "closed"},
    "open": {"paused", "closed"},
    "paused": {"open", "closed"},
    "closed": {"open"},
}
router = APIRouter(prefix="/v1/vacancies")


def latest_requirements(vacancy_id):
    return (
        select(func.max(vacancy_requirements.c.version))
        .where(vacancy_requirements.c.vacancy_id == vacancy_id)
        .scalar_subquery()
    )


def _view(row):
    fields = {name: row[name] for name in VacancyFields.model_fields}
    return {
        **fields,
        "id": row["id"],
        "status": row["status"],
        "requirements_version": row["requirements_version"],
        "created_at": instant(row["created_at"]),
        "archived_at": instant(row["archived_at"]),
    }


def _base():
    return select(
        vacancy, latest_requirements(vacancy.c.id).label("requirements_version")
    )


def _get(db, record_id):
    row = db.execute(_base().where(vacancy.c.id == record_id)).mappings().one_or_none()
    if row is None:
        raise ApiError(404, "not_found", "Вакансия не найдена.")
    return row


def _check_fields(fields):
    minimum, maximum = fields.get("salary_min_minor"), fields.get("salary_max_minor")
    if not fields.get("title") or not fields.get("role_family"):
        raise ApiError(
            422, "validation_failed", "Укажите название и семейство должности."
        )
    if (
        (minimum is not None or maximum is not None)
        and not fields.get("salary_currency")
    ) or (minimum is not None and maximum is not None and minimum > maximum):
        raise ApiError(
            422, "validation_failed", "Укажите корректный диапазон оплаты и валюту."
        )


def _requirements_view(row):
    return {
        name: row[name]
        for name in ("version", "author", "reason", "criteria", "applicable_stages")
    } | {
        "available_at": instant(row["available_at"]),
    }


def _insert_requirements(
    db, record_id: str, version: int, body: RequirementsInput, confirmed: int
):
    row = (
        db.execute(
            insert(vacancy_requirements)
            .values(
                vacancy_id=record_id,
                version=version,
                author=OPERATOR,
                available_at=confirmed,
                **body.model_dump(
                    mode="json", exclude={"expected_version"}, exclude_none=True
                ),
            )
            .returning(vacancy_requirements)
        )
        .mappings()
        .one()
    )
    return _requirements_view(row)


@router.get("")
def list_vacancies(
    request: Request,
    limit: Limit = 25,
    cursor: Cursor = None,
    archived: Archive = "exclude",
    q: Search = None,
    role_family: str | None = None,
    status: VacancyStatus | None = None,
    sort: Literal["created_desc", "created_asc", "title_asc"] = "created_desc",
):
    query = archive_filter(_base(), vacancy, archived)
    if q is not None:
        query = query.where(
            func.prism_fold(vacancy.c.title).contains(q.casefold(), autoescape=True)
        )
    if role_family is not None:
        query = query.where(vacancy.c.role_family == role_family)
    if status is not None:
        query = query.where(vacancy.c.status == status)
    order = (
        func.prism_fold(vacancy.c.title)
        if sort == "title_asc"
        else vacancy.c.created_at
    )
    with engine_for(request).connect() as db:
        return page(
            db,
            query,
            order,
            vacancy.c.id,
            descending=sort == "created_desc",
            limit=limit,
            cursor=cursor,
            scope=("vacancies", archived, q, role_family, status, sort),
            present=_view,
        )


@router.post("", status_code=201)
def create_vacancy(
    request: Request, body: VacancyCreate, idempotency_key: IdempotencyKey
):
    def write(db):
        data = body.model_dump(exclude={"requirements"})
        _check_fields(data)
        company = db.execute(
            select(company_profile.c.id).order_by(company_profile.c.id).limit(1)
        ).scalar_one_or_none()
        if company is None:
            company = db.execute(
                insert(company_profile)
                .values(
                    display_name="Организация",
                    timezone="Europe/Moscow",
                )
                .returning(company_profile.c.id)
            ).scalar_one()
        confirmed = now_micros()
        record_id = db.execute(
            insert(vacancy)
            .values(company_id=company, created_at=confirmed, **data)
            .returning(vacancy.c.id)
        ).scalar_one()
        _insert_requirements(db, record_id, 1, body.requirements, confirmed)
        return _view(_get(db, record_id))

    return mutation(request, idempotency_key, body, write)


@router.get("/{vacancy_id}")
def get_vacancy(request: Request, vacancy_id: UUID):
    with engine_for(request).connect() as db:
        return _view(_get(db, str(vacancy_id)))


@router.patch("/{vacancy_id}")
def update_vacancy(
    request: Request,
    vacancy_id: UUID,
    body: VacancyPatch,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        record_id = str(vacancy_id)
        current = _get(db, record_id)
        changes = body.model_dump(
            exclude_unset=True, exclude={"archived", "status_occurred_at"}
        )
        if not changes and body.archived is None:
            raise ApiError(422, "validation_failed", "Укажите изменение вакансии.")
        if current["archived_at"] is not None and body.archived is not False:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите вакансию из архива перед редактированием.",
            )
        status = changes.get("status", current["status"])
        if status is None or (
            status != current["status"]
            and status not in STATUS_CHANGES[current["status"]]
        ):
            raise ApiError(
                409,
                "invalid_transition",
                "Такое изменение статуса вакансии недоступно.",
            )
        if body.archived and status == "open":
            raise ApiError(
                409,
                "invalid_transition",
                "Приостановите или закройте вакансию перед архивированием.",
            )
        _check_fields(dict(current) | changes)
        confirmed = now_micros()
        if body.archived is not None:
            changes["archived_at"] = confirmed if body.archived else None
        if body.status_occurred_at is not None and status == current["status"]:
            raise ApiError(
                422, "validation_failed", "Дата статуса указывается при его изменении."
            )
        if status != current["status"] and status in {"open", "closed"}:
            occurred = event_time(body.status_occurred_at, confirmed)
            last = db.execute(
                select(func.max(vacancy_timing.c.occurred_at)).where(
                    vacancy_timing.c.vacancy_id == record_id,
                    vacancy_timing.c.kind.in_(["opened", "closed"]),
                )
            ).scalar_one()
            if last is not None and occurred < last:
                raise ApiError(
                    409,
                    "invalid_transition",
                    "Дата события раньше предыдущего статуса вакансии.",
                )
            db.execute(
                insert(vacancy_timing).values(
                    vacancy_id=record_id,
                    kind="opened" if status == "open" else "closed",
                    operator=OPERATOR,
                    occurred_at=occurred,
                    available_at=confirmed,
                )
            )
        db.execute(update(vacancy).where(vacancy.c.id == record_id).values(**changes))
        return _view(_get(db, record_id))

    return mutation(request, idempotency_key, body, write)


@router.get("/{vacancy_id}/requirements")
def list_requirements(request: Request, vacancy_id: UUID):
    with engine_for(request).connect() as db:
        row_by_id(db, vacancy, str(vacancy_id))
        rows = db.execute(
            select(vacancy_requirements)
            .where(
                vacancy_requirements.c.vacancy_id == str(vacancy_id),
            )
            .order_by(vacancy_requirements.c.version.desc())
        ).mappings()
        return [_requirements_view(row) for row in rows]


@router.post("/{vacancy_id}/requirements", status_code=201)
def create_requirement_version(
    request: Request,
    vacancy_id: UUID,
    body: RequirementsUpdate,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        record_id = str(vacancy_id)
        current = _get(db, record_id)
        if current["archived_at"] is not None:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите вакансию из архива перед редактированием.",
            )
        latest = current["requirements_version"]
        if latest != body.expected_version:
            raise ApiError(
                409,
                "revision_conflict",
                "Требования уже изменились. Обновите карточку.",
                current_revision=latest,
            )
        return _insert_requirements(db, record_id, latest + 1, body, now_micros())

    return mutation(request, idempotency_key, body, write)
