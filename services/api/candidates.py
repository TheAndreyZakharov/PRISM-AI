"""Candidate profiles, document metadata and confirmed contact history."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AwareDatetime, Field
from sqlalchemy import func, insert, select, update

from services.api.db.schema import (
    application,
    candidate,
    candidate_interaction,
    resume_document,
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

router = APIRouter(prefix="/v1/candidates")


class CandidatePatch(LocalModel):
    display_name: Text | None = None
    source: Text | None = None
    email: (
        Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
        | None
    ) = None
    phone: Annotated[str, Field(max_length=80)] | None = None
    processing_basis: Text | None = None
    archived: bool | None = None


class CandidateInput(CandidatePatch):
    display_name: Text
    source: Text


class ContactInput(LocalModel):
    application_id: UUID | None = None
    channel: Text
    kind: Text
    summary: str = Field(default="", max_length=10000)
    occurred_at: AwareDatetime


def candidate_view(row, *, details: bool = True):
    result = {name: row[name] for name in ("id", "display_name", "source")}
    if details:
        result.update(
            {name: row[name] for name in ("email", "phone", "processing_basis")}
        )
    return result | {
        "created_at": instant(row["created_at"]),
        "archived_at": instant(row["archived_at"]),
    }


def contact_view(row):
    return {
        name: row[name]
        for name in (
            "id",
            "candidate_id",
            "application_id",
            "channel",
            "kind",
            "summary",
            "operator",
        )
    } | {
        "occurred_at": instant(row["occurred_at"]),
        "available_at": instant(row["available_at"]),
    }


@router.get("")
def list_candidates(
    request: Request,
    limit: Limit = 25,
    cursor: Cursor = None,
    archived: Archive = "exclude",
    q: Search = None,
    source: str | None = None,
    sort: Literal["created_desc", "name_asc"] = "created_desc",
):
    query = archive_filter(select(candidate), candidate, archived)
    if q is not None:
        query = query.where(
            func.prism_fold(candidate.c.display_name).contains(
                q.casefold(), autoescape=True
            )
        )
    if source is not None:
        query = query.where(candidate.c.source == source)
    order = (
        func.prism_fold(candidate.c.display_name)
        if sort == "name_asc"
        else candidate.c.created_at
    )
    with engine_for(request).connect() as db:
        return page(
            db,
            query,
            order,
            candidate.c.id,
            descending=sort == "created_desc",
            limit=limit,
            cursor=cursor,
            scope=("candidates", archived, q, source, sort),
            present=lambda row: candidate_view(row, details=False),
        )


@router.post("", status_code=201)
def create_candidate(
    request: Request, body: CandidateInput, idempotency_key: IdempotencyKey
):
    def write(db):
        confirmed = now_micros()
        row = (
            db.execute(
                insert(candidate)
                .values(
                    **body.model_dump(exclude={"archived"}),
                    created_at=confirmed,
                    archived_at=confirmed if body.archived else None,
                )
                .returning(candidate)
            )
            .mappings()
            .one()
        )
        return candidate_view(row)

    return mutation(request, idempotency_key, body, write)


@router.get("/{candidate_id}")
def get_candidate(request: Request, candidate_id: UUID):
    with engine_for(request).connect() as db:
        return candidate_view(row_by_id(db, candidate, str(candidate_id)))


@router.patch("/{candidate_id}")
def update_candidate(
    request: Request,
    candidate_id: UUID,
    body: CandidatePatch,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        current = row_by_id(db, candidate, str(candidate_id))
        values = body.model_dump(exclude_unset=True, exclude={"archived"})
        if body.archived is not None:
            values["archived_at"] = now_micros() if body.archived else None
        if not values or any(
            name in values and values[name] is None
            for name in ("display_name", "source")
        ):
            raise ApiError(
                422, "validation_failed", "Укажите корректное изменение карточки."
            )
        if current["archived_at"] is not None and body.archived is not False:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите карточку из архива перед редактированием.",
            )
        row = (
            db.execute(
                update(candidate)
                .where(candidate.c.id == str(candidate_id))
                .values(**values)
                .returning(candidate)
            )
            .mappings()
            .one()
        )
        return candidate_view(row)

    return mutation(request, idempotency_key, body, write)


@router.get("/{candidate_id}/documents")
def list_documents(request: Request, candidate_id: UUID):
    with engine_for(request).connect() as db:
        row_by_id(db, candidate, str(candidate_id))
        records = db.execute(
            select(resume_document)
            .where(resume_document.c.candidate_id == str(candidate_id))
            .order_by(
                resume_document.c.imported_at.desc(),
                resume_document.c.id.desc(),
            )
        ).mappings()
        return [
            {
                name: row[name]
                for name in (
                    "id",
                    "candidate_id",
                    "media_type",
                    "byte_size",
                    "language",
                    "parser_version",
                    "review_state",
                )
            }
            | {
                "imported_at": instant(row["imported_at"]),
                "confirmed_at": instant(row["confirmed_at"]),
            }
            for row in records
        ]


@router.get("/{candidate_id}/contacts")
def list_contacts(
    request: Request, candidate_id: UUID, limit: Limit = 25, cursor: Cursor = None
):
    record = str(candidate_id)
    with engine_for(request).connect() as db:
        row_by_id(db, candidate, record)
        return page(
            db,
            select(candidate_interaction).where(
                candidate_interaction.c.candidate_id == record
            ),
            candidate_interaction.c.occurred_at,
            candidate_interaction.c.id,
            descending=True,
            limit=limit,
            cursor=cursor,
            scope=("contacts", record),
            present=contact_view,
        )


@router.post("/{candidate_id}/contacts", status_code=201)
def create_contact(
    request: Request,
    candidate_id: UUID,
    body: ContactInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        record = str(candidate_id)
        owner = row_by_id(db, candidate, record)
        if owner["archived_at"] is not None:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите карточку из архива перед добавлением контакта.",
            )
        app_id = str(body.application_id) if body.application_id is not None else None
        if app_id is not None:
            link = row_by_id(db, application, app_id)
            if link["candidate_id"] != record or link["archived_at"] is not None:
                raise ApiError(
                    409,
                    "invalid_transition",
                    "Выберите активную заявку этого кандидата.",
                )
        confirmed = now_micros()
        row = (
            db.execute(
                insert(candidate_interaction)
                .values(
                    candidate_id=record,
                    application_id=app_id,
                    channel=body.channel,
                    kind=body.kind,
                    summary=body.summary,
                    operator=OPERATOR,
                    occurred_at=event_time(body.occurred_at, confirmed),
                    available_at=confirmed,
                )
                .returning(candidate_interaction)
            )
            .mappings()
            .one()
        )
        return contact_view(row)

    return mutation(request, idempotency_key, body, write)
