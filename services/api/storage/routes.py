"""Authenticated storage controls and native file transfer endpoints."""

import os
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import Field, SecretStr, StrictBool
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from services.api.access import RESTORE_REQUEST_LIMIT
from services.api.db.schema import import_job
from services.api.jobs import _queue
from services.api.local_store import LocalModel, engine_for, mutation
from services.api.operations import ApiError, IdempotencyKey, replay_action
from services.api.storage.encryption import HEADER, MAGIC, TAG_BYTES
from services.api.storage.maintenance import job_record

router = APIRouter(prefix="/v1/storage")


class SessionPassword(LocalModel):
    password: SecretStr = Field(min_length=12, max_length=512)


class BackupInput(LocalModel):
    destination_handle: UUID
    encryption_handle: UUID


class RestoreInput(LocalModel):
    source_handle: UUID
    encryption_handle: UUID


class RemoveBackup(LocalModel):
    confirmation: StrictBool


def _maintenance(request):
    _queue(request)
    return request.app.state.maintenance


@router.get("/status")
def storage_status(request: Request):
    service = _maintenance(request)
    total = 0
    items = {}
    for entry in service.profile.iterdir():
        if entry.is_symlink():
            continue
        size = 0
        if entry.is_file():
            size = entry.stat().st_size
        elif entry.is_dir():
            for directory, _, files in os.walk(entry, followlinks=False):
                for name in files:
                    path = Path(directory) / name
                    if not path.is_symlink():
                        try:
                            size += path.stat().st_size
                        except FileNotFoundError:
                            continue
        total += size
        if entry.name in {
            "documents",
            "import-drafts",
            "maintenance",
            "recovery",
            "recruitment.sqlite3",
        }:
            items[entry.name] = size
    return {
        "profile_path": str(service.profile),
        "profile_bytes": total,
        "free_bytes": disk_usage(service.profile).free,
        "components": items,
    }


@router.post("/password-handles", status_code=201)
def register_password(
    request: Request, body: SessionPassword, idempotency_key: IdempotencyKey
):
    return {
        "handle": _maintenance(request).passwords.register(
            idempotency_key, body.password.get_secret_value()
        )
    }


@router.post("/backups", status_code=202)
def request_backup(
    request: Request, body: BackupInput, idempotency_key: IdempotencyKey
):
    return _queue(request).enqueue(
        "backup", idempotency_key, body.model_dump(mode="json")
    )


@router.get("/backups/{job_id}/download")
def download_backup(request: Request, job_id: UUID):
    service = _maintenance(request)
    with engine_for(request).connect() as db:
        record = job_record(db, str(job_id), "backup")
        result = record["result_data"] or {}
        if record["state"] != "completed" or not result.get("download_available"):
            raise ApiError(409, "backup_unavailable", "Резервная копия ещё недоступна.")
    artifact = service.artifact("backups", result["artifact_id"])
    if artifact.is_symlink() or not artifact.is_file():
        raise ApiError(404, "backup_unavailable", "Файл резервной копии недоступен.")
    return FileResponse(
        artifact,
        filename=f"PRISM-AI-{job_id}.prism-backup",
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/backups/{job_id}")
def remove_backup(
    request: Request, job_id: UUID, body: RemoveBackup, idempotency_key: IdempotencyKey
):
    service = _maintenance(request)
    if body.confirmation is not True:
        raise ApiError(
            422, "confirmation_required", "Подтвердите удаление локальной копии."
        )

    def remove(db):
        row = job_record(db, str(job_id), "backup")
        result = row["result_data"] or {}
        if row["state"] != "completed":
            raise ApiError(
                409, "backup_unavailable", "Удалить можно завершённую копию."
            )
        if identity := result.get("artifact_id"):
            try:
                service.artifact("backups", identity).unlink(missing_ok=True)
            except OSError:
                raise ApiError(
                    409,
                    "backup_file_locked",
                    "Не удалось удалить файл копии. Повторите действие.",
                ) from None
            db.execute(
                update(import_job)
                .where(import_job.c.id == str(job_id))
                .values(
                    result_data={"download_available": False, "removed": True},
                )
            )
        return {"removed": True}

    return mutation(request, idempotency_key, body, remove)


def _save_restore_receipt(engine, key, identity, size, digest):
    with engine.begin() as db:
        return replay_action(
            db,
            key,
            ("restore_file", size, digest),
            lambda: {"source_handle": identity, "byte_size": size},
        )


@router.post("/restore-files", status_code=201)
async def upload_restore(request: Request, idempotency_key: IdempotencyKey):
    service = _maintenance(request)
    if (
        request.headers.get("content-type", "").split(";", 1)[0]
        != "application/octet-stream"
    ):
        raise ApiError(415, "restore_file_required", "Выберите файл резервной копии.")
    identity = str(uuid4())
    destination = service.artifact("restore-files", identity)
    fd = os.open(
        destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
    )
    size, digest = 0, sha256()
    start = bytearray()
    retained = False
    try:
        with os.fdopen(fd, "wb") as target:
            async for chunk in request.stream():
                size += len(chunk)
                if size > RESTORE_REQUEST_LIMIT:
                    raise ApiError(413, "backup_size", "Размер копии слишком большой.")
                if len(start) < HEADER.size:
                    start.extend(chunk[: HEADER.size - len(start)])
                    if len(start) >= len(MAGIC) and not start.startswith(MAGIC):
                        raise ApiError(
                            422,
                            "backup_format",
                            "Формат файла копии не поддерживается.",
                        )
                digest.update(chunk)
                await run_in_threadpool(target.write, chunk)
            if len(start) != HEADER.size or size < HEADER.size + TAG_BYTES + 1:
                raise ApiError(
                    422, "backup_truncated", "Файл резервной копии обрывается."
                )
            await run_in_threadpool(target.flush)
            await run_in_threadpool(os.fsync, target.fileno())
        result = await run_in_threadpool(
            _save_restore_receipt,
            engine_for(request),
            idempotency_key,
            identity,
            size,
            digest.hexdigest(),
        )
        retained = result["source_handle"] == identity
        if (
            not retained
            and not service.artifact("restore-files", result["source_handle"]).is_file()
        ):
            raise ApiError(
                409,
                "restore_source_missing",
                "Файл уже использован. Загрузите новую копию.",
            )
        return result
    except ClientDisconnect:
        raise ApiError(
            400, "upload_interrupted", "Передача резервной копии прервана."
        ) from None
    finally:
        if not retained:
            destination.unlink(missing_ok=True)


@router.post("/restores", status_code=202)
def request_restore(
    request: Request, body: RestoreInput, idempotency_key: IdempotencyKey
):
    return _queue(request).enqueue(
        "restore_validate", idempotency_key, body.model_dump(mode="json")
    )


@router.post("/restores/{job_id}/activate", status_code=202)
def request_activation(request: Request, job_id: UUID, idempotency_key: IdempotencyKey):
    with engine_for(request).connect() as db:
        row = job_record(db, str(job_id), "restore_validate")
        if row["state"] != "completed" or not (row["result_data"] or {}).get(
            "restore_ready"
        ):
            raise ApiError(
                409, "restore_not_ready", "Сначала проверьте резервную копию."
            )
    return _queue(request).enqueue(
        "restore_activate", idempotency_key, {"restore_id": str(job_id)}
    )
