"""Recruiter task records associated with local vacancies and candidates."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import AwareDatetime
from sqlalchemy import func, insert, select, update

from services.api.db.schema import candidate, recruiter_task, vacancy
from services.api.local_store import (
    Cursor,
    Limit,
    LocalModel,
    Text,
    engine_for,
    micros,
    mutation,
    page,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros

TaskStatus = Literal["open", "in_progress", "done", "cancelled"]
router = APIRouter(prefix="/v1/tasks")


class TaskPatch(LocalModel):
    title: Text | None = None
    candidate_id: UUID | None = None
    vacancy_id: UUID | None = None
    due_at: AwareDatetime | None = None
    assignee: Text | None = None
    status: TaskStatus | None = None
    priority: Literal["low", "normal", "high"] | None = None


class TaskInput(TaskPatch):
    title: Text
    status: TaskStatus = "open"
    priority: Literal["low", "normal", "high"] = "normal"


def _view(row):
    return {
        name: row[name]
        for name in (
            "id",
            "title",
            "candidate_id",
            "vacancy_id",
            "assignee",
            "status",
            "priority",
        )
    } | {
        "due_at": instant(row["due_at"]),
        "created_at": instant(row["created_at"]),
    }


def _fields(db, body):
    fields = body.model_dump(exclude_unset=True)
    if not fields or any(
        name in fields and fields[name] is None
        for name in ("title", "status", "priority")
    ):
        raise ApiError(422, "validation_failed", "Укажите корректное изменение задачи.")
    for name, table in (("candidate_id", candidate), ("vacancy_id", vacancy)):
        if value := fields.get(name):
            owner = row_by_id(db, table, str(value))
            if owner["archived_at"] is not None:
                raise ApiError(
                    409, "invalid_transition", "Выберите активную карточку для задачи."
                )
            fields[name] = str(value)
    if fields.get("due_at") is not None:
        fields["due_at"] = micros(fields["due_at"])
    return fields


@router.get("")
def list_tasks(
    request: Request,
    limit: Limit = 25,
    cursor: Cursor = None,
    candidate_id: UUID | None = None,
    vacancy_id: UUID | None = None,
    status: TaskStatus | None = None,
    q: Text | None = None,
    sort: Literal["due_asc", "created_desc"] = "due_asc",
):
    query = select(recruiter_task)
    if candidate_id is not None:
        query = query.where(recruiter_task.c.candidate_id == str(candidate_id))
    if vacancy_id is not None:
        query = query.where(recruiter_task.c.vacancy_id == str(vacancy_id))
    if status is not None:
        query = query.where(recruiter_task.c.status == status)
    if q is not None:
        query = query.where(
            func.instr(func.prism_fold(recruiter_task.c.title), q.casefold()) > 0
        )
    recent = sort == "created_desc"
    order = (
        recruiter_task.c.created_at
        if recent
        else func.coalesce(recruiter_task.c.due_at, 2**63 - 1)
    )
    with engine_for(request).connect() as db:
        return page(
            db,
            query,
            order,
            recruiter_task.c.id,
            descending=recent,
            limit=limit,
            cursor=cursor,
            scope=("tasks", str(candidate_id), str(vacancy_id), status, q, sort),
            present=_view,
        )


@router.post("", status_code=201)
def create_task(request: Request, body: TaskInput, idempotency_key: IdempotencyKey):
    def write(db):
        row = (
            db.execute(
                insert(recruiter_task)
                .values(created_at=now_micros(), **_fields(db, body))
                .returning(recruiter_task)
            )
            .mappings()
            .one()
        )
        return _view(row)

    return mutation(request, idempotency_key, body, write)


@router.patch("/{task_id}")
def update_task(
    request: Request, task_id: UUID, body: TaskPatch, idempotency_key: IdempotencyKey
):
    def write(db):
        row_by_id(db, recruiter_task, str(task_id))
        row = (
            db.execute(
                update(recruiter_task)
                .where(recruiter_task.c.id == str(task_id))
                .values(**_fields(db, body))
                .returning(recruiter_task)
            )
            .mappings()
            .one()
        )
        return _view(row)

    return mutation(request, idempotency_key, body, write)
