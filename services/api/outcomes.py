"""Record confirmed observations after the candidate's actual start."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, Field, StrictBool, StrictInt
from sqlalchemy import insert, select

from ml.evaluation.definitions import quality_definitions
from ml.evaluation.quality import aggregate_quality, normalize_ramp_up
from services.api.db.schema import (
    application,
    company_profile,
    outcome,
    stage_event,
    vacancy,
    vacancy_timing,
)
from services.api.local_store import (
    LocalModel,
    Text,
    engine_for,
    event_time,
    mutation,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros

router = APIRouter(prefix="/v1/applications")
Revision = Annotated[StrictInt, Field(ge=0)]
Points = Annotated[StrictInt, Field(ge=0, le=10_000)]


class OutcomeInput(LocalModel):
    expected_version: Revision
    probation_passed: StrictBool | None = None
    performance_basis_points: Points | None = None
    window_start: date | None = None
    window_end: date | None = None
    productive_on: date | None = None
    left_on: date | None = None
    observed_through: date | None = None
    source: Text
    author: Text
    occurred_at: AwareDatetime


def _datetime(microseconds: int) -> datetime:
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=microseconds)


def start_event(db, application_id: str, cutoff: int):
    return (
        db.execute(
            select(vacancy_timing)
            .join(stage_event, stage_event.c.id == vacancy_timing.c.source_event_id)
            .where(
                stage_event.c.application_id == application_id,
                vacancy_timing.c.kind == "started",
                vacancy_timing.c.available_at <= cutoff,
                vacancy_timing.c.revoked_at.is_(None)
                | (vacancy_timing.c.revoked_at > cutoff),
            )
            .order_by(vacancy_timing.c.occurred_at, vacancy_timing.c.id)
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


def measured_quality(row, role_family: str) -> dict:
    start, left, observed = row["started_on"], row["left_on"], row["observed_through"]
    config = quality_definitions()
    checkpoint = start + timedelta(days=config["components"]["R12"]["checkpoint_day"])
    retained = (
        left > checkpoint
        if left is not None
        else True
        if observed and observed >= checkpoint
        else None
    )
    kpi = config["role_kpis"].get(role_family)
    ramp = None
    if kpi and row["productive_on"]:
        ramp = normalize_ramp_up((row["productive_on"] - start).days, kpi)
    # Coverage of employment alone cannot establish observation of the KPI threshold.
    points = row["performance_basis_points"]
    quality = aggregate_quality(
        points / 10_000 if points is not None else None,
        retained,
        row["probation_passed"],
        ramp,
    )
    return {
        "quality": quality.total,
        "performance": quality.performance,
        "retention_12m": int(quality.retention_12m)
        if quality.retention_12m is not None
        else None,
        "adaptation": quality.adaptation,
        "ramp_up_speed": quality.ramp_up_speed,
        "definition_version": config["version"],
    }


def _view(row, role_family):
    return {
        name: row[name].isoformat() if isinstance(row[name], date) else row[name]
        for name in (
            "id",
            "revision",
            "started_on",
            "probation_passed",
            "performance_basis_points",
            "window_start",
            "window_end",
            "productive_on",
            "left_on",
            "observed_through",
            "source",
            "author",
        )
    } | {
        "occurred_at": instant(row["occurred_at"]),
        "available_at": instant(row["available_at"]),
        "observed": measured_quality(row, role_family),
    }


def _checked_period(body, start, day):
    if any(
        actual is not None and not start <= actual <= day
        for actual in (
            body.window_start,
            body.window_end,
            body.productive_on,
            body.left_on,
            body.observed_through,
        )
    ):
        raise ApiError(
            422,
            "invalid_observation",
            "Даты наблюдений должны быть между выходом и датой отчёта.",
        )
    config = quality_definitions()["components"]["P"]
    first = start + timedelta(days=config["window_start_day"])
    last = start + timedelta(days=config["window_end_day"])
    if body.performance_basis_points is not None and (
        body.window_start != first
        or body.window_end != last
        or last > day
        or body.left_on is not None
        and body.left_on <= last
    ):
        raise ApiError(
            422,
            "invalid_performance_window",
            "Для оценки результативности нужна полная работа с 90-го по 180-й день.",
        )
    if (body.window_start is None) != (body.window_end is None) or (
        body.window_start and body.window_end < body.window_start
    ):
        raise ApiError(
            422,
            "invalid_performance_window",
            "Укажите начало и конец периода в правильном порядке.",
        )
    if body.left_on and (
        body.productive_on
        and body.productive_on >= body.left_on
        or body.observed_through
        and body.observed_through >= body.left_on
    ):
        raise ApiError(
            422,
            "invalid_observation",
            "Работа и достижение KPI учитываются до первого дня после ухода.",
        )


@router.get("/{application_id}/outcomes")
def list_outcomes(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        row = row_by_id(db, application, str(application_id))
        role = row_by_id(db, vacancy, row["vacancy_id"])
        records = db.execute(
            select(outcome)
            .where(outcome.c.application_id == str(application_id))
            .order_by(outcome.c.revision.desc())
            .limit(50)
        ).mappings()
        return [_view(item, role["role_family"]) for item in records]


@router.post("/{application_id}/outcomes", status_code=201)
def record_outcome(
    request: Request,
    application_id: UUID,
    body: OutcomeInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        row = row_by_id(db, application, str(application_id))
        if row["archived_at"] or row["stage"] != "hired":
            raise ApiError(
                409,
                "start_required",
                "Сначала подтвердите фактический выход кандидата.",
            )
        now = now_micros()
        started = start_event(db, row["id"], now)
        if started is None:
            raise ApiError(
                409,
                "start_required",
                "Сначала подтвердите фактический выход кандидата.",
            )
        role = row_by_id(db, vacancy, row["vacancy_id"])
        profile = row_by_id(db, company_profile, role["company_id"])
        timezone = ZoneInfo(profile["timezone"])
        occurred = event_time(body.occurred_at, now)
        if occurred < started["occurred_at"]:
            raise ApiError(
                422, "invalid_observation", "Отчёт не может предшествовать выходу."
            )
        first_day = _datetime(started["occurred_at"]).astimezone(timezone).date()
        day = body.occurred_at.astimezone(timezone).date()
        _checked_period(body, first_day, day)
        previous = (
            db.execute(
                select(outcome.c.revision)
                .where(outcome.c.application_id == row["id"])
                .order_by(outcome.c.revision.desc())
                .limit(1)
            ).scalar_one_or_none()
            or 0
        )
        if previous != body.expected_version:
            raise ApiError(
                409,
                "revision_conflict",
                "Результат изменился. Откройте текущую версию.",
            )
        saved = (
            db.execute(
                insert(outcome)
                .values(
                    **body.model_dump(exclude={"occurred_at", "expected_version"}),
                    application_id=row["id"],
                    revision=previous + 1,
                    started_on=first_day,
                    occurred_at=occurred,
                    available_at=now,
                )
                .returning(outcome)
            )
            .mappings()
            .one()
        )
        return _view(saved, role["role_family"])

    return mutation(request, idempotency_key, body, write)
