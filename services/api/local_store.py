"""Shared operations for the local recruitment domain."""

import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import and_, or_, select
from sqlalchemy.engine import Connection, Engine, RowMapping

from services.api.operations import ApiError, replay_action

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(min_length=1, max_length=2048)]
Search = Annotated[str | None, Query(min_length=1, max_length=200)]
Archive = Literal["exclude", "include", "only"]
OPERATOR = "local"
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class LocalModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def engine_for(request: Request) -> Engine:
    queue = request.app.state.jobs
    if queue is None:
        raise ApiError(503, "profile_unavailable", "Локальное хранилище недоступно.")
    return queue.engine


def row_by_id(db: Connection, table, record_id: str) -> RowMapping:
    row = (
        db.execute(select(table).where(table.c.id == record_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "not_found", "Запись не найдена.")
    return row


def micros(value: datetime) -> int:
    delta = value - EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def event_time(value: datetime | None, confirmed: int) -> int:
    occurred = micros(value) if value is not None else confirmed
    if occurred > confirmed:
        raise ApiError(
            422,
            "validation_failed",
            "Подтвердить можно только уже наступившее событие.",
        )
    return occurred


def mutation(request: Request, key: str, command: LocalModel, write):
    with engine_for(request).begin() as db:
        return replay_action(
            db,
            key,
            (
                request.method,
                request.url.path,
                command.model_dump(mode="json", exclude_unset=True),
            ),
            lambda: write(db),
        )


def archive_filter(query, table, archived: Archive):
    if archived == "exclude":
        return query.where(table.c.archived_at.is_(None))
    if archived == "only":
        return query.where(table.c.archived_at.is_not(None))
    return query


def page(
    db: Connection,
    query,
    order,
    id_column,
    *,
    descending: bool,
    limit: int,
    cursor: str | None,
    scope: object,
    present,
):
    fingerprint = sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    query = query.add_columns(order.label("_sort"))
    if cursor is not None:
        try:
            bound, value, key = json.loads(urlsafe_b64decode(cursor))
            if (
                bound != fingerprint
                or type(value) not in {str, int}
                or not isinstance(key, str)
            ):
                raise ValueError
        except (ValueError, TypeError):
            raise ApiError(
                400, "invalid_filter", "Курсор не соответствует выбранным фильтрам."
            ) from None
        before = order < value if descending else order > value
        tie = id_column < key if descending else id_column > key
        query = query.where(or_(before, and_(order == value, tie)))
    ordering = (
        (order.desc(), id_column.desc())
        if descending
        else (order.asc(), id_column.asc())
    )
    rows = db.execute(query.order_by(*ordering).limit(limit + 1)).mappings().all()
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = urlsafe_b64encode(
            json.dumps([fingerprint, last["_sort"], last["id"]]).encode()
        ).decode()
    return {"items": [present(row) for row in rows[:limit]], "next_cursor": next_cursor}
