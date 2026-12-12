"""Independent application histories and confirmed stage events."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import AwareDatetime, Field
from sqlalchemy import exists, func, insert, select, update

from services.api.db.schema import (
    application,
    assessment,
    candidate,
    interview,
    stage_event,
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
    Text,
    archive_filter,
    engine_for,
    event_time,
    micros,
    mutation,
    page,
    row_by_id,
)
from services.api.matching import application_has_skill
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.vacancies import AssessmentStage, Revision, latest_requirements

Stage = Literal[
    "new",
    "screening",
    "assessment",
    "interview",
    "offer",
    "hired",
    "rejected",
    "withdrawn",
]
MAIN_PATH = ("new", "screening", "assessment", "interview", "offer", "hired")
OPTIONAL = {"screening", "assessment", "interview"}
TERMINAL = {"hired", "rejected", "withdrawn"}
router = APIRouter(prefix="/v1/applications")


class ApplicationInput(LocalModel):
    candidate_id: UUID
    vacancy_id: UUID
    source: Text
    applied_at: AwareDatetime


class ApplicationPatch(LocalModel):
    expected_revision: Revision
    archived: bool | None = None
    requirements_version: Revision | None = None
    reason: Text


class StageCommand(LocalModel):
    expected_revision: Revision
    action: Literal["transition", "offer_accepted", "offer_revoked", "correction"]
    to_stage: Stage | None = None
    corrects_sequence: Revision | None = None
    occurred_at: AwareDatetime
    reason: Text


class AssessmentInput(LocalModel):
    stage: AssessmentStage
    score_basis_points: Annotated[int, Field(strict=True, ge=0, le=10000)]
    author: Text
    source: Text
    comment: str = Field(default="", max_length=10000)
    occurred_at: AwareDatetime


def _view(row):
    return (
        {
            name: row[name]
            for name in (
                "id",
                "candidate_id",
                "vacancy_id",
                "source",
                "stage",
                "revision",
                "requirements_version",
            )
        }
        | {
            "applied_at": instant(row["applied_at"]),
            "archived_at": instant(row["archived_at"]),
        }
        | {
            name: row[name]
            for name in ("vacancy_title", "candidate_display_name")
            if name in row
        }
    )


def _event_view(row):
    return (
        {
            name: row[name]
            for name in (
                "id",
                "application_id",
                "sequence",
                "event_type",
                "from_stage",
                "to_stage",
                "operator",
                "reason",
                "skipped_stages",
                "requirements_version",
            )
        }
        | {
            "application_revision": row["application_revision"] or row["sequence"],
            "occurred_at": instant(row["occurred_at"]),
            "available_at": instant(row["available_at"]),
        }
        | (
            {"corrects_sequence": row["corrects_sequence"]}
            if row["corrects_sequence"] is not None
            else {}
        )
    )


def _last(db, app_id, *types):
    query = select(stage_event).where(stage_event.c.application_id == app_id)
    if types:
        query = query.where(stage_event.c.event_type.in_(types))
    return (
        db.execute(query.order_by(stage_event.c.sequence.desc()).limit(1))
        .mappings()
        .one_or_none()
    )


def _append(
    db,
    row,
    event_type,
    previous,
    reason,
    occurred,
    confirmed,
    *,
    skipped=(),
    corrects=None,
):
    last = _last(db, row["id"])
    return (
        db.execute(
            insert(stage_event)
            .values(
                application_id=row["id"],
                vacancy_id=row["vacancy_id"],
                requirements_version=row["requirements_version"],
                sequence=last["sequence"] + 1 if last else 1,
                application_revision=row["revision"],
                event_type=event_type,
                from_stage=previous,
                to_stage=row["stage"],
                operator=OPERATOR,
                reason=reason,
                skipped_stages=list(skipped),
                corrects_sequence=corrects,
                occurred_at=occurred,
                available_at=confirmed,
            )
            .returning(stage_event)
        )
        .mappings()
        .one()
    )


def _update(db, row, expected, **changes):
    if row["revision"] != expected:
        raise ApiError(
            409,
            "revision_conflict",
            "Заявка уже изменилась. Обновите карточку.",
            current_revision=row["revision"],
        )
    return (
        db.execute(
            update(application)
            .where(application.c.id == row["id"])
            .values(
                revision=expected + 1,
                **changes,
            )
            .returning(application)
        )
        .mappings()
        .one()
    )


def _requirements(db, vacancy_id, version):
    row = (
        db.execute(
            select(vacancy_requirements).where(
                vacancy_requirements.c.vacancy_id == vacancy_id,
                vacancy_requirements.c.version == version,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "not_found", "Версия требований не найдена.")
    return row


def _active_acceptances(app_id):
    started_from = select(stage_event.c.id).where(
        stage_event.c.application_id == app_id
    )
    return (
        vacancy_timing.c.kind == "offer_accepted",
        vacancy_timing.c.revoked_at.is_(None),
        vacancy_timing.c.source_event_id.in_(started_from),
    )


def _has_acceptance(db, app_id, occurred):
    return db.execute(
        select(
            exists().where(
                *_active_acceptances(app_id), vacancy_timing.c.occurred_at <= occurred
            )
        )
    ).scalar_one()


def _timing(db, event, kind):
    db.execute(
        insert(vacancy_timing).values(
            vacancy_id=event["vacancy_id"],
            kind=kind,
            source_event_id=event["id"],
            operator=OPERATOR,
            occurred_at=event["occurred_at"],
            available_at=event["available_at"],
        )
    )


def _skip_and_validate(db, row, previous, next_stage, occurred):
    if previous in TERMINAL or previous == next_stage or next_stage == "new":
        raise ApiError(409, "invalid_transition", "Такой переход по этапам недоступен.")
    if next_stage in {"rejected", "withdrawn"}:
        return ()
    applicable = set(
        _requirements(db, row["vacancy_id"], row["requirements_version"])[
            "applicable_stages"
        ]
    )
    remaining = MAIN_PATH[MAIN_PATH.index(previous) + 1 :]
    eligible = next(
        (item for item in remaining if item not in OPTIONAL or item in applicable), None
    )
    if eligible != next_stage:
        raise ApiError(409, "invalid_transition", "Выберите ближайший применимый этап.")
    if previous in OPTIONAL:
        table = interview if previous == "interview" else assessment
        filters = [table.c.application_id == row["id"], table.c.occurred_at <= occurred]
        if table is assessment:
            filters.append(table.c.stage == previous)
        if not db.execute(select(exists().where(*filters))).scalar_one():
            raise ApiError(
                409, "assessment_required", "Сначала сохраните оценку текущего этапа."
            )
    if next_stage == "hired" and not _has_acceptance(db, row["id"], occurred):
        raise ApiError(
            409, "offer_acceptance_required", "Сначала подтвердите принятие оффера."
        )
    return remaining[: remaining.index(next_stage)]


@router.get("")
def list_applications(
    request: Request,
    limit: Limit = 25,
    cursor: Cursor = None,
    archived: Archive = "exclude",
    vacancy_id: UUID | None = None,
    candidate_id: UUID | None = None,
    stage: Stage | None = None,
    source: str | None = None,
    skill: str | None = None,
    q: Text | None = None,
    applied_from: AwareDatetime | None = None,
    applied_until: AwareDatetime | None = None,
    sort: Literal["applied_desc", "applied_asc", "stage_asc"] = "applied_desc",
):
    query = archive_filter(
        select(
            application,
            vacancy.c.title.label("vacancy_title"),
            candidate.c.display_name.label("candidate_display_name"),
        )
        .join(vacancy, vacancy.c.id == application.c.vacancy_id)
        .join(candidate, candidate.c.id == application.c.candidate_id),
        application,
        archived,
    )
    for name, value in (
        ("vacancy_id", vacancy_id),
        ("candidate_id", candidate_id),
        ("stage", stage),
        ("source", source),
    ):
        if value is not None:
            query = query.where(application.c[name] == str(value))
    if skill:
        query = query.where(application_has_skill(skill))
    if q is not None:
        term = q.casefold()
        query = query.where(
            (func.instr(func.prism_fold(candidate.c.display_name), term) > 0)
            | (func.instr(func.prism_fold(vacancy.c.title), term) > 0)
        )
    start, end = (
        micros(value) if value is not None else None
        for value in (applied_from, applied_until)
    )
    if start is not None:
        query = query.where(application.c.applied_at >= start)
    if end is not None:
        query = query.where(application.c.applied_at < end)
    if start is not None and end is not None and end <= start:
        raise ApiError(
            400, "invalid_filter", "Конец диапазона должен следовать за началом."
        )
    order = application.c.stage if sort == "stage_asc" else application.c.applied_at
    with engine_for(request).connect() as db:
        return page(
            db,
            query,
            order,
            application.c.id,
            descending=sort == "applied_desc",
            limit=limit,
            cursor=cursor,
            scope=(
                "applications",
                archived,
                str(vacancy_id),
                str(candidate_id),
                stage,
                source,
                skill,
                q,
                start,
                end,
                sort,
            ),
            present=_view,
        )


@router.post("", status_code=201)
def create_application(
    request: Request,
    response: Response,
    body: ApplicationInput,
    idempotency_key: IdempotencyKey,
):
    result = mutation(
        request, idempotency_key, body, lambda db: insert_application(db, body)
    )
    response.status_code = result["status"]
    return result["item"]


def insert_application(db, body: ApplicationInput):
    candidate_id, vacancy_id = str(body.candidate_id), str(body.vacancy_id)
    previous = (
        db.execute(
            select(application).where(
                application.c.candidate_id == candidate_id,
                application.c.vacancy_id == vacancy_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if previous is not None:
        return {"status": 200, "item": _view(previous)}
    person, role = (
        row_by_id(db, candidate, candidate_id),
        row_by_id(db, vacancy, vacancy_id),
    )
    if (
        person["archived_at"] is not None
        or role["archived_at"] is not None
        or role["status"] != "open"
    ):
        raise ApiError(
            409,
            "invalid_transition",
            "Выберите активного кандидата и открытую вакансию.",
        )
    confirmed = now_micros()
    occurred = event_time(body.applied_at, confirmed)
    version = db.execute(select(latest_requirements(vacancy_id))).scalar_one()
    row = (
        db.execute(
            insert(application)
            .values(
                candidate_id=candidate_id,
                vacancy_id=vacancy_id,
                requirements_version=version,
                applied_at=occurred,
                source=body.source,
            )
            .returning(application)
        )
        .mappings()
        .one()
    )
    _append(db, row, "created", None, "Подтверждён отклик", occurred, confirmed)
    return {"status": 201, "item": _view(row)}


@router.get("/{application_id}")
def get_application(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        return _view(row_by_id(db, application, str(application_id)))


@router.patch("/{application_id}")
def update_application(
    request: Request,
    application_id: UUID,
    body: ApplicationPatch,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        row = row_by_id(db, application, str(application_id))
        confirmed = now_micros()
        changes = {}
        if body.archived is not None:
            changes["archived_at"] = confirmed if body.archived else None
        version_changed = (
            body.requirements_version is not None
            and body.requirements_version != row["requirements_version"]
        )
        if version_changed:
            if (
                row["archived_at"] is not None and body.archived is not False
            ) or body.archived:
                raise ApiError(
                    409,
                    "invalid_transition",
                    "Восстановите заявку перед обновлением требований.",
                )
            _requirements(db, row["vacancy_id"], body.requirements_version)
            changes["requirements_version"] = body.requirements_version
        if not changes:
            raise ApiError(
                422,
                "validation_failed",
                "Укажите состояние архива или новую версию требований.",
            )
        updated = _update(db, row, body.expected_revision, **changes)
        if version_changed:
            _append(
                db,
                updated,
                "requirements_changed",
                row["stage"],
                body.reason,
                confirmed,
                confirmed,
            )
        return _view(updated)

    return mutation(request, idempotency_key, body, write)


@router.get("/{application_id}/events")
def list_events(
    request: Request, application_id: UUID, limit: Limit = 25, cursor: Cursor = None
):
    record = str(application_id)
    with engine_for(request).connect() as db:
        row_by_id(db, application, record)
        return page(
            db,
            select(stage_event).where(stage_event.c.application_id == record),
            stage_event.c.sequence,
            stage_event.c.id,
            descending=False,
            limit=limit,
            cursor=cursor,
            scope=("events", record),
            present=_event_view,
        )


@router.post("/{application_id}/events", status_code=201)
def append_event(
    request: Request,
    application_id: UUID,
    body: StageCommand,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        app_id = str(application_id)
        row = row_by_id(db, application, app_id)
        if row["revision"] != body.expected_revision:
            raise ApiError(
                409,
                "revision_conflict",
                "Заявка уже изменилась. Обновите карточку.",
                current_revision=row["revision"],
            )
        if row["archived_at"] is not None:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите заявку из архива перед изменением этапа.",
            )
        confirmed = now_micros()
        occurred = event_time(body.occurred_at, confirmed)
        previous = row["stage"]
        target = body.to_stage or previous
        skipped = ()
        corrected = None
        last = _last(
            db,
            app_id,
            "created",
            "transition",
            "correction",
            "offer_accepted",
            "offer_revoked",
        )
        if last and occurred < last["occurred_at"]:
            raise ApiError(
                409,
                "invalid_transition",
                "Дата события раньше последнего подтверждённого события.",
            )
        if (body.action == "correction") != (body.corrects_sequence is not None):
            raise ApiError(
                422, "validation_failed", "Исправление должно ссылаться на событие."
            )
        if body.action in {"transition", "correction"}:
            if body.to_stage is None:
                raise ApiError(422, "validation_failed", "Выберите новый этап.")
            if body.action == "correction":
                corrected = last
                if (
                    corrected is None
                    or corrected["event_type"] != "transition"
                    or corrected["sequence"] != body.corrects_sequence
                ):
                    raise ApiError(
                        409,
                        "invalid_transition",
                        "Исправить можно последний подтверждённый переход.",
                    )
                if target != corrected["from_stage"]:
                    skipped = _skip_and_validate(
                        db, row, corrected["from_stage"], target, occurred
                    )
                if corrected["to_stage"] == "hired":
                    db.execute(
                        update(vacancy_timing)
                        .where(vacancy_timing.c.source_event_id == corrected["id"])
                        .values(revoked_at=confirmed)
                    )
            else:
                skipped = _skip_and_validate(db, row, previous, target, occurred)
        elif (
            body.to_stage is not None
            or previous != "offer"
            or (
                _has_acceptance(db, app_id, occurred)
                == (body.action == "offer_accepted")
            )
        ):
            raise ApiError(
                409, "invalid_transition", "Проверьте текущее состояние оффера."
            )

        updated = _update(db, row, body.expected_revision, stage=target)
        event = _append(
            db,
            updated,
            body.action,
            previous,
            body.reason,
            occurred,
            confirmed,
            skipped=skipped,
            corrects=body.corrects_sequence,
        )
        if body.action == "offer_accepted":
            _timing(db, event, "offer_accepted")
        if target == "hired" and body.action in {"transition", "correction"}:
            _timing(db, event, "started")
        if body.action == "offer_revoked" or (
            previous == "offer" and target not in {"offer", "hired"}
        ):
            db.execute(
                update(vacancy_timing)
                .where(*_active_acceptances(app_id))
                .values(revoked_at=confirmed)
            )
        return _event_view(event)

    return mutation(request, idempotency_key, body, write)


def _assessment_view(row, stage):
    return {
        name: row[name]
        for name in ("id", "score_basis_points", "source", "author", "comment")
    } | {
        "stage": stage,
        "occurred_at": instant(row["occurred_at"]),
        "available_at": instant(row["available_at"]),
    }


@router.get("/{application_id}/assessments")
def list_assessments(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        app_id = str(application_id)
        row_by_id(db, application, app_id)
        records = [
            _assessment_view(row, row["stage"] if table is assessment else "interview")
            for table in (assessment, interview)
            for row in db.execute(
                select(table).where(table.c.application_id == app_id)
            ).mappings()
        ]
        return sorted(records, key=lambda row: (row["occurred_at"], row["id"]))


@router.post("/{application_id}/assessments", status_code=201)
def record_assessment(
    request: Request,
    application_id: UUID,
    body: AssessmentInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        app_id = str(application_id)
        current = row_by_id(db, application, app_id)
        if current["archived_at"] is not None or current["stage"] != body.stage:
            raise ApiError(
                409,
                "invalid_transition",
                "Оценку можно сохранить для текущего этапа активной заявки.",
            )
        confirmed = now_micros()
        occurred = event_time(body.occurred_at, confirmed)
        stage_opened = _last(db, app_id, "transition", "correction")
        if stage_opened and occurred < stage_opened["occurred_at"]:
            raise ApiError(
                409, "invalid_transition", "Дата оценки раньше начала этапа."
            )
        table = interview if body.stage == "interview" else assessment
        excluded = {"occurred_at", "stage"} if table is interview else {"occurred_at"}
        saved = (
            db.execute(
                insert(table)
                .values(
                    application_id=app_id,
                    occurred_at=occurred,
                    available_at=confirmed,
                    **body.model_dump(exclude=excluded),
                )
                .returning(table)
            )
            .mappings()
            .one()
        )
        return _assessment_view(saved, body.stage)

    return mutation(request, idempotency_key, body, write)
