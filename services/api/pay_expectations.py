"""Recruiter-entered monthly pay expectations for local comparison."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from services.api.db.schema import application, application_pay_expectation
from services.api.local_store import LocalModel, engine_for, mutation, row_by_id
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.vacancies import Currency, Money

router = APIRouter(prefix="/v1/applications")


class PayExpectation(LocalModel):
    amount_minor: Money
    currency: Currency


class PayExpectationUpdate(LocalModel):
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    expectation: PayExpectation | None


def pay_view(db, application_id):
    row = (
        db.execute(
            select(application_pay_expectation).where(
                application_pay_expectation.c.application_id == application_id
            )
        )
        .mappings()
        .one_or_none()
    )
    return {
        "revision": row["revision"] if row else 0,
        "updated_at": instant(row["updated_at"]) if row else None,
        "expectation": {
            "amount_minor": row["amount_minor"],
            "currency": row["currency"],
        }
        if row and row["amount_minor"] is not None
        else None,
    }


@router.get("/{application_id}/pay-expectation")
def get_pay_expectation(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        row_by_id(db, application, str(application_id))
        return pay_view(db, str(application_id))


@router.patch("/{application_id}/pay-expectation")
def update_pay_expectation(
    request: Request,
    application_id: UUID,
    body: PayExpectationUpdate,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        key = str(application_id)
        if row_by_id(db, application, key)["archived_at"] is not None:
            raise ApiError(
                409,
                "invalid_transition",
                "Восстановите заявку перед изменением зарплатных ожиданий.",
            )
        current = pay_view(db, key)
        if current["revision"] != body.expected_revision:
            raise ApiError(
                409,
                "revision_conflict",
                "Зарплатные ожидания уже изменились. Обновите карточку.",
            )
        fields = (
            body.expectation.model_dump()
            if body.expectation
            else {"amount_minor": None, "currency": None}
        )
        fields.update(revision=body.expected_revision + 1, updated_at=now_micros())
        db.execute(
            insert(application_pay_expectation)
            .values(application_id=key, **fields)
            .on_conflict_do_update(index_elements=["application_id"], set_=fields)
        )
        return pay_view(db, key)

    return mutation(request, idempotency_key, body, write)
