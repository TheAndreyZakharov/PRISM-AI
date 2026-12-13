"""Explicit personal-data erasure and private profile cache maintenance."""

import json
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field, StrictInt
from sqlalchemy import delete, exists, func, insert, or_, select, update

from services.api.db.schema import (
    application,
    application_criterion_evidence,
    assessment,
    audit_event,
    candidate,
    candidate_interaction,
    candidate_note,
    import_job,
    import_review,
    interview,
    market_snapshot,
    metric_snapshot,
    operation_receipt,
    outcome,
    recruiter_task,
    resume_document,
    stage_event,
    vacancy_timing,
)
from services.api.importing.storage import DocumentStorage
from services.api.jobs import JobExecution, _queue
from services.api.local_store import LocalModel, Text, engine_for, mutation, row_by_id
from services.api.operations import ApiError, IdempotencyKey, now_micros
from services.api.storage.exports import export_path

router = APIRouter(prefix="/v1")


class DeleteCandidateInput(LocalModel):
    confirmation_name: Text


class CleanupInput(LocalModel):
    older_than_days: StrictInt = Field(ge=1, le=3650)


def _id_matches(column, identities):
    document = func.json_tree(column).table_valued("value")
    identifiers = func.json_each(json.dumps(sorted(identities))).table_valued("value")
    return exists(
        select(1).select_from(
            document.join(identifiers, document.c.value == identifiers.c.value)
        )
    )


def _linked_children(db, table, candidate_id):
    return set(
        db.execute(
            select(table.c.id).where(table.c.candidate_id == candidate_id)
        ).scalars()
    )


def _prune_drafts(db, candidate_id, hashes, affected):
    drafts = []
    records = db.execute(
        select(import_review, import_job.c.input_data).join(
            import_job, import_job.c.id == import_review.c.job_id
        )
    ).mappings()
    for row in records:
        payload, inputs = row["payload"], row["input_data"] or {}
        files = {item["index"]: item for item in inputs.get("files", [])}
        if payload.get("kind") != "resume":
            continue
        remaining = []
        removed = set()
        changed = False
        for item in payload["items"]:
            index = item["file_index"]
            file = files.get(index, {})
            exact = file.get("sha256") in hashes
            linked = item.get("confirmed") and item.get("existing_id") == candidate_id
            matches = [
                match
                for match in item.get("matches", [])
                if match["id"] != candidate_id
            ]
            if (
                exact
                or linked
                or (item.get("existing_id") == candidate_id and not matches)
            ):
                removed.add(index)
                affected.add(item["item_id"])
            else:
                if "matches" in item:
                    changed |= len(matches) != len(item["matches"])
                    item["matches"] = matches
                if item.get("existing_id") == candidate_id:
                    changed = True
                    item.pop("existing_id", None)
                remaining.append(item)
        if not removed and not changed:
            continue
        for index in removed:
            drafts.append((row["job_id"], index))
            if index in files:
                files[index] = {
                    "index": index,
                    "name": "Удалённый документ",
                    "size": 0,
                    "problem": {
                        "code": "removed_record",
                        "message": "Запись удалена владельцем профиля.",
                    },
                }
        inputs["files"] = [files[index] for index in sorted(files)]
        db.execute(
            update(import_job)
            .where(import_job.c.id == row["job_id"])
            .values(input_data=inputs)
        )
        db.execute(
            update(import_review)
            .where(import_review.c.job_id == row["job_id"])
            .values(
                revision=row["revision"] + 1,
                payload=payload | {"items": remaining},
            )
        )
    return drafts


def _record_artifacts(profile, pending):
    documents = DocumentStorage(profile)
    files = [documents.original(identity) for identity in pending.get("documents", [])]
    files.extend(
        documents.staging(job_id, index) for job_id, index in pending.get("drafts", [])
    )
    files.extend(
        export_path(profile, identity) for identity in pending.get("exports", [])
    )
    errors = []
    for item in files:
        try:
            item.unlink(missing_ok=True)
        except OSError:
            errors.append(item)
    return len(errors)


def delete_candidate_job(execution: JobExecution, inputs: dict, profile: Path):
    candidate_id = inputs["candidate_id"]
    pending = {}

    def save(db):
        person = row_by_id(db, candidate, candidate_id)
        if person["archived_at"] != inputs["archived_at"]:
            raise ApiError(
                409,
                "revision_conflict",
                "Состояние карточки изменилось. Подтвердите удаление заново.",
            )
        applications = _linked_children(db, application, candidate_id)
        linked = (
            applications
            | {candidate_id}
            | _linked_children(db, candidate_interaction, candidate_id)
            | _linked_children(db, candidate_note, candidate_id)
        )
        linked |= _linked_children(db, recruiter_task, candidate_id)
        for table in (
            stage_event,
            assessment,
            interview,
            outcome,
            application_criterion_evidence,
        ):
            linked.update(
                db.execute(
                    select(table.c.id).where(table.c.application_id.in_(applications))
                ).scalars()
            )
        files = (
            db.execute(
                select(resume_document).where(
                    resume_document.c.candidate_id == candidate_id
                )
            )
            .mappings()
            .all()
        )
        linked.update(row["id"] for row in files)
        pending["documents"] = [row["storage_key"] for row in files]
        pending["drafts"] = _prune_drafts(
            db, candidate_id, {row["sha256"] for row in files}, linked
        )
        affected_jobs = (
            db.execute(
                select(import_job).where(
                    import_job.c.id != execution.job_id,
                    or_(
                        _id_matches(import_job.c.input_data, linked),
                        _id_matches(import_job.c.result_data, linked),
                    ),
                )
            )
            .mappings()
            .all()
        )
        pending["exports"] = []
        for job in affected_jobs:
            result = job["result_data"] or {}
            if job["kind"] == "export" and result.get("artifact_id"):
                pending["exports"].append(result["artifact_id"])
            if job["kind"] == "import_preview":
                continue
            values = {"input_data": None, "result_data": None}
            if job["state"] in {"queued", "running"}:
                values |= {"state": "cancelled", "finished_at": now_micros()}
            db.execute(
                update(import_job).where(import_job.c.id == job["id"]).values(**values)
            )
        db.execute(
            delete(operation_receipt).where(
                _id_matches(operation_receipt.c.response, linked)
            )
        )
        db.execute(
            delete(metric_snapshot).where(
                or_(
                    _id_matches(metric_snapshot.c.aggregate, linked),
                    _id_matches(metric_snapshot.c.filters, linked),
                )
            )
        )
        db.execute(
            delete(vacancy_timing).where(
                vacancy_timing.c.source_event_id.in_(
                    select(stage_event.c.id).where(
                        stage_event.c.application_id.in_(applications)
                    )
                )
            )
        )
        db.execute(delete(candidate).where(candidate.c.id == candidate_id))
        db.execute(
            update(import_job)
            .where(import_job.c.id == execution.job_id)
            .values(input_data=None)
        )
        db.execute(
            insert(audit_event).values(
                action="delete",
                resource_kind="candidate",
                result_code="ok",
                operator="local",
                occurred_at=now_micros(),
            )
        )
        return {"removed": True, "pending_artifacts": pending}

    if execution.finish({}, save):
        _finish_cleanup(execution.engine, profile, execution.job_id, pending)
    return {}


def _finish_cleanup(engine, profile, job_id, pending, *, kind="candidate_deletion"):
    if _record_artifacts(profile, pending):
        return False
    result = (
        {"download_available": False}
        if kind == "export"
        else {"removed": True, "file_cleanup_complete": True}
    )
    with engine.begin() as db:
        db.execute(
            update(import_job)
            .where(import_job.c.id == job_id)
            .values(result_data=result)
        )
    return True


def resume_cleanup(engine, profile: Path):
    with engine.connect() as db:
        records = db.execute(
            select(import_job.c.id, import_job.c.kind, import_job.c.result_data).where(
                import_job.c.kind.in_(("candidate_deletion", "export")),
                import_job.c.state == "completed",
                import_job.c.result_data["pending_artifacts"].as_string().is_not(None),
            )
        ).all()
    waiting = set()
    for job_id, kind, result in records:
        pending = result["pending_artifacts"]
        if not _finish_cleanup(engine, profile, job_id, pending, kind=kind):
            waiting.update(pending.get("exports", []))
    return waiting


@router.delete("/candidates/{candidate_id}", status_code=202)
def request_candidate_deletion(
    request: Request,
    candidate_id: UUID,
    body: DeleteCandidateInput,
    idempotency_key: IdempotencyKey,
):
    with engine_for(request).connect() as db:
        person = row_by_id(db, candidate, str(candidate_id))
        if person["archived_at"] is None:
            raise ApiError(
                409, "archive_required", "Сначала архивируйте карточку кандидата."
            )
        if body.confirmation_name != person["display_name"]:
            raise ApiError(
                422,
                "confirmation_required",
                "Введите имя из карточки для подтверждения удаления.",
            )
    return _queue(request).enqueue(
        "candidate_deletion",
        idempotency_key,
        {
            "candidate_id": str(candidate_id),
            "archived_at": person["archived_at"],
        },
    )


@router.post("/storage/cleanup")
def cleanup_cache(
    request: Request, body: CleanupInput, idempotency_key: IdempotencyKey
):
    profile = request.app.state.maintenance.profile
    cutoff = now_micros() - int(
        timedelta(days=body.older_than_days).total_seconds() * 1_000_000
    )

    def save(db):
        jobs = db.execute(
            select(import_job).where(
                import_job.c.kind == "export",
                import_job.c.state == "completed",
                import_job.c.finished_at < cutoff,
            )
        ).mappings()
        exports = []
        for job in jobs:
            result = job["result_data"] or {}
            if artifact_id := result.get("artifact_id"):
                exports.append(artifact_id)
                db.execute(
                    update(import_job)
                    .where(import_job.c.id == job["id"])
                    .values(
                        result_data={
                            "download_available": False,
                            "pending_artifacts": {"exports": [artifact_id]},
                        },
                    )
                )
        markets = db.execute(
            delete(market_snapshot).where(market_snapshot.c.captured_at < cutoff)
        ).rowcount
        db.execute(
            insert(audit_event).values(
                action="cleanup",
                resource_kind="cache",
                result_code="accepted",
                operator="local",
                occurred_at=now_micros(),
            )
        )
        return {"exports": exports, "removed_market_snapshots": markets}

    result = mutation(request, idempotency_key, body, save)
    waiting = resume_cleanup(engine_for(request), profile)
    errors = len(waiting.intersection(result["exports"]))
    if "removed_market_snapshots" not in result:
        errors = _record_artifacts(profile, result)
    return {
        "removed_exports": len(result["exports"]) - errors,
        "removed_market_snapshots": result.get("removed_market_snapshots", 0),
        "pending_files": errors,
    }
