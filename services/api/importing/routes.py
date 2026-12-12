"""Authenticated multipart uploads and private import review endpoints."""

from hashlib import file_digest, sha256
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import Field, StrictInt
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from services.api.access import UPLOAD_REQUEST_LIMIT
from services.api.db.schema import import_review, resume_document, vacancy
from services.api.importing.confirmation import Confirmation
from services.api.importing.parsers import (
    FORMATS,
    MAX_BATCH_BYTES,
    MAX_FILE_BYTES,
    MAX_FILES,
)
from services.api.importing.review import get_review, safe_filename
from services.api.jobs import _queue
from services.api.local_store import LocalModel, engine_for, mutation, row_by_id
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros

router = APIRouter(prefix="/v1/imports")
document_router = APIRouter(prefix="/v1/documents")


class UploadLimit(MultiPartException):
    pass


class DiscardPreview(LocalModel):
    expected_revision: StrictInt = Field(ge=1)


async def _chunks(request: Request):
    size = 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > UPLOAD_REQUEST_LIMIT:
                raise UploadLimit("Batch limit.")
            yield chunk
    except ClientDisconnect as error:
        raise MultiPartException("Upload interrupted.") from error


def _upload(request, form, key):
    entries = form.multi_items()
    files = form.getlist("files")
    if (
        any(name not in {"kind", "files", "vacancy_id"} for name, _ in entries)
        or len(form.getlist("kind")) != 1
        or len(form.getlist("vacancy_id")) > 1
        or not 1 <= len(files) <= MAX_FILES
        or any(not isinstance(file, UploadFile) for file in files)
    ):
        raise ApiError(
            422, "invalid_upload", "Выберите от одного до 20 файлов и вид импорта."
        )
    kind, vacancy_id = form.get("kind"), form.get("vacancy_id")
    if not isinstance(kind, str) or kind not in FORMATS:
        raise ApiError(422, "invalid_upload", "Выберите вид импорта.")
    if vacancy_id:
        try:
            if kind != "resume":
                raise ValueError
            vacancy_id = str(UUID(vacancy_id))
        except (AttributeError, TypeError, ValueError):
            raise ApiError(
                422, "invalid_upload", "Выберите открытую вакансию для резюме."
            ) from None
        with engine_for(request).connect() as db:
            role = row_by_id(db, vacancy, vacancy_id)
            if role["status"] != "open" or role["archived_at"] is not None:
                raise ApiError(
                    409, "vacancy_unavailable", "Вакансия закрыта или архивирована."
                )
    if sum(file.size or 0 for file in files) > MAX_BATCH_BYTES:
        raise ApiError(413, "upload_too_large", "Размер пачки превышает 100 МБ.")

    metadata = []
    for index, file in enumerate(files):
        size = file.size or 0
        checksum = file_digest(file.file, "sha256").hexdigest()
        entry = {
            "index": index,
            "name": safe_filename(file.filename or ""),
            "media_type": (file.content_type or "")[:128],
            "size": size,
            "sha256": checksum,
        }
        if not size:
            entry["problem"] = {"code": "empty_file", "message": "Файл пуст."}
        elif size > MAX_FILE_BYTES:
            entry["problem"] = {
                "code": "file_too_large",
                "message": "Размер файла превышает 20 МБ.",
            }
        metadata.append(entry)
    storage = request.app.state.documents
    created = []

    def prepare(job_id):
        for file, entry in zip(files, metadata, strict=True):
            if not entry.get("problem"):
                created.append(storage.stage(job_id, entry["index"], file.file))

    try:
        return _queue(request).enqueue(
            "import_preview",
            key,
            {"kind": kind, "vacancy_id": vacancy_id or None, "files": metadata},
            prepare=prepare,
        )
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


@router.post("", status_code=202)
async def create_import(request: Request, idempotency_key: IdempotencyKey):
    _queue(request)
    if (
        request.headers.get("content-type", "").split(";", 1)[0].lower().strip()
        != "multipart/form-data"
    ):
        raise ApiError(415, "multipart_required", "Выберите файлы для импорта.")
    try:
        form = await MultiPartParser(
            request.headers,
            _chunks(request),
            max_files=MAX_FILES,
            max_fields=2,
            max_part_size=1024,
        ).parse()
    except UploadLimit:
        raise ApiError(
            413, "upload_too_large", "Размер пачки превышает 100 МБ."
        ) from None
    except MultiPartException:
        raise ApiError(
            422, "invalid_upload", "Проверьте пачку файлов для импорта."
        ) from None
    try:
        return await run_in_threadpool(_upload, request, form, idempotency_key)
    finally:
        await form.close()


@router.get("/{job_id}/preview")
def get_import_preview(request: Request, job_id: UUID):
    with engine_for(request).connect() as db:
        row = get_review(db, str(job_id))
        return row["payload"] | {
            "revision": row["revision"],
            "confirmed_at": instant(row["confirmed_at"]),
        }


@router.post("/{job_id}/confirm", status_code=202)
def confirm_import(
    request: Request, job_id: UUID, body: Confirmation, idempotency_key: IdempotencyKey
):
    with engine_for(request).connect() as db:
        get_review(db, str(job_id))
    return _queue(request).enqueue(
        "import_commit",
        idempotency_key,
        {"preview_id": str(job_id), "command": body.model_dump(mode="json")},
    )


@router.delete("/{job_id}/preview")
def discard_import(
    request: Request,
    job_id: UUID,
    body: DiscardPreview,
    idempotency_key: IdempotencyKey,
):
    def discard(db):
        row = get_review(db, str(job_id))
        if row["confirmed_at"] is not None or row["revision"] != body.expected_revision:
            raise ApiError(409, "stale_preview", "Откройте текущий предпросмотр.")
        payload = row["payload"]
        indices = sorted({item["file_index"] for item in payload["items"]})
        db.execute(
            update(import_review)
            .where(import_review.c.job_id == str(job_id))
            .values(
                revision=row["revision"] + 1,
                confirmed_at=now_micros(),
                payload={"kind": payload["kind"], "items": [], "discarded": True},
            )
        )
        return {"discarded": True, "file_indices": indices}

    result = mutation(request, idempotency_key, body, discard)
    for index in result["file_indices"]:
        request.app.state.documents.staging(str(job_id), index).unlink(missing_ok=True)
    return {"discarded": True}


@document_router.get("/{document_id}/content")
def document_content(request: Request, document_id: UUID):
    with engine_for(request).connect() as db:
        document = row_by_id(db, resume_document, str(document_id))
    try:
        data = request.app.state.documents.read_original(document["storage_key"])
        if (
            len(data) != document["byte_size"]
            or sha256(data).hexdigest() != document["sha256"]
        ):
            raise OSError("Stored original differs from its receipt.")
    except OSError:
        raise ApiError(
            404, "file_unavailable", "Оригинал документа недоступен."
        ) from None
    name = quote(safe_filename(document["original_name"] or "Документ"), safe="")
    return Response(
        data,
        media_type=document["media_type"],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{name}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
