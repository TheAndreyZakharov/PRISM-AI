"""Operational counts and near-term recruiter activity for the local overview."""

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from services.api.db.schema import (
    application,
    candidate,
    candidate_interaction,
    recruiter_task,
    vacancy,
)
from services.api.local_store import engine_for
from services.api.operations import instant, now_micros

router = APIRouter(prefix="/v1/overview")
WEEK_MICROS = 7 * 24 * 60 * 60 * 1_000_000


@router.get("")
def get_overview(request: Request):
    now = now_micros()
    end = now + WEEK_MICROS
    start = now - WEEK_MICROS
    with engine_for(request).connect() as db:
        open_vacancies = db.execute(
            select(func.count())
            .select_from(vacancy)
            .where(
                vacancy.c.status == "open",
                vacancy.c.archived_at.is_(None),
            )
        ).scalar_one()
        active_candidates = db.execute(
            select(func.count(func.distinct(candidate.c.id))).where(
                candidate.c.archived_at.is_(None)
            )
        ).scalar_one()
        pipeline = (
            db.execute(
                select(application.c.stage, func.count().label("count"))
                .where(
                    application.c.archived_at.is_(None),
                )
                .group_by(application.c.stage)
            )
            .mappings()
            .all()
        )
        tasks = (
            db.execute(
                select(
                    recruiter_task.c.id, recruiter_task.c.title, recruiter_task.c.due_at
                )
                .where(
                    recruiter_task.c.status.in_(["open", "in_progress"]),
                    recruiter_task.c.due_at <= end,
                )
                .order_by(recruiter_task.c.due_at.asc(), recruiter_task.c.id.asc())
                .limit(8)
            )
            .mappings()
            .all()
        )
        contacts = (
            db.execute(
                select(
                    candidate_interaction.c.id,
                    candidate_interaction.c.kind,
                    candidate_interaction.c.channel,
                    candidate_interaction.c.occurred_at,
                    candidate.c.display_name,
                )
                .join(candidate, candidate.c.id == candidate_interaction.c.candidate_id)
                .where(
                    candidate.c.archived_at.is_(None),
                    candidate_interaction.c.occurred_at.between(start, now),
                )
                .order_by(
                    candidate_interaction.c.occurred_at.desc(),
                    candidate_interaction.c.id.desc(),
                )
                .limit(8)
            )
            .mappings()
            .all()
        )
    return {
        "generated_at": instant(now),
        "tasks_through": instant(end),
        "contacts_from": instant(start),
        "open_vacancies": open_vacancies,
        "unique_candidates": active_candidates,
        "applications_by_stage": [dict(row) for row in pipeline],
        "tasks": [dict(row) | {"due_at": instant(row["due_at"])} for row in tasks],
        "contacts": [
            dict(row) | {"occurred_at": instant(row["occurred_at"])} for row in contacts
        ],
    }
