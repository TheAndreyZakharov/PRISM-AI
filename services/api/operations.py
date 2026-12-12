"""Shared API errors, timestamps and transactional replay of a local action."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import time_ns
from typing import Annotated, Any

from fastapi import Header
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Connection

from services.api.db.schema import operation_receipt

IdempotencyKey = Annotated[
    str, Header(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: object):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def now_micros() -> int:
    return time_ns() // 1000


def instant(micros: int | None) -> str | None:
    if micros is None:
        return None
    return (
        datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=micros)
    ).isoformat()


def replay_action(
    db: Connection,
    key: str,
    identity: object,
    perform: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    fingerprint = sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    inserted = db.execute(
        insert(operation_receipt)
        .values(idempotency_key=key, fingerprint=fingerprint, created_at=now_micros())
        .on_conflict_do_nothing(index_elements=[operation_receipt.c.idempotency_key])
        .returning(operation_receipt.c.idempotency_key)
    ).scalar_one_or_none()
    if inserted is None:
        previous = (
            db.execute(
                select(operation_receipt).where(
                    operation_receipt.c.idempotency_key == key
                )
            )
            .mappings()
            .one()
        )
        if previous["fingerprint"] != fingerprint:
            raise ApiError(
                409,
                "idempotency_conflict",
                "Этот ключ уже использован для другого запроса.",
            )
        return previous["response"]
    result = perform()
    db.execute(
        update(operation_receipt)
        .where(operation_receipt.c.idempotency_key == key)
        .values(response=result)
    )
    return result
