"""Prepare a durable, private preview from an import job."""

from hashlib import sha256
from unicodedata import category
from uuid import uuid4

from sqlalchemy import insert, or_, select

from services.api.db.schema import (
    candidate,
    import_review,
    resume_document,
    vacancy_import_reference,
)
from services.api.importing.parsers import (
    ImportProblem,
    TableDocument,
    parse_file,
)
from services.api.importing.storage import DocumentStorage
from services.api.importing.suggestions import (
    canonical,
    default_column_mapping,
    map_row,
    normalized_email,
    normalized_phone,
    resume_fields,
    vacancy_content_hash,
    vacancy_fields,
)
from services.api.jobs import JobExecution
from services.api.operations import ApiError

MAX_PREVIEW_ITEMS = 1_000


def safe_filename(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    return (
        "".join(char for char in name if not category(char).startswith("C"))[-180:]
        or "Файл"
    )


def get_review(db, job_id: str):
    row = (
        db.execute(select(import_review).where(import_review.c.job_id == job_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "preview_unavailable", "Предпросмотр ещё не готов.")
    return row


def import_key(fields: dict, namespace: str) -> str | None:
    if fields.get("external_id"):
        identity = "external:" + canonical(fields["external_id"])
    elif fields.get("title") and fields.get("role_family"):
        identity = "role:" + "\x1f".join(
            canonical(fields.get(name) or "")
            for name in ("title", "role_family", "department", "location")
        )
    else:
        return None
    return sha256(f"{namespace}\x1e{identity}".encode()).hexdigest()


def candidate_matches(db, fields, checksum: str) -> list[dict[str, str]]:
    email, phone = (
        normalized_email(fields.get("email")),
        normalized_phone(fields.get("phone")),
    )
    same_document = select(resume_document.c.candidate_id).where(
        resume_document.c.sha256 == checksum
    )
    match = candidate.c.id.in_(same_document)
    if email or phone:
        match = or_(
            match,
            candidate.c.email.is_not(None) if email else False,
            candidate.c.phone.is_not(None) if phone else False,
        )
    rows = db.execute(
        select(candidate).where(match).order_by(candidate.c.id)
    ).mappings()
    documents = set(db.execute(same_document).scalars())
    results = []
    for row in rows:
        if row["id"] in documents:
            reason = "sha256"
        elif email and normalized_email(row["email"]) == email:
            reason = "email"
        elif phone and normalized_phone(row["phone"]) == phone:
            reason = "phone"
        else:
            continue
        results.append(
            {
                "id": row["id"],
                "name": row["display_name"],
                "reason": reason,
                "archived": row["archived_at"] is not None,
            }
        )
    return results


def _base_item(file, *, row_number=None):
    return {
        "item_id": str(uuid4()),
        "source_name": file["name"],
        "file_index": file["index"],
        "row_number": row_number,
        "action": "create",
        "fields": {},
        "issues": [],
    }


def _preview_file(db, storage, job_id, kind, file, remaining):
    item = _base_item(file)
    if file.get("problem"):
        return [item | {"action": "error", "issues": [file["problem"]]}]
    try:
        data = storage.read(job_id, file["index"])
        if sha256(data).hexdigest() != file["sha256"]:
            raise ImportProblem("file_changed", "Содержимое черновика изменилось.")
        parsed = parse_file(kind, file["name"], file["media_type"], data)
        if isinstance(parsed, TableDocument):
            if len(parsed.rows) > remaining:
                raise ImportProblem(
                    "batch_row_limit",
                    f"Допускается до {MAX_PREVIEW_ITEMS} строк на пачку.",
                )
            columns = list(parsed.columns)
            mapping = default_column_mapping(columns)
            items = []
            for number, cells in parsed.rows:
                fields = map_row(columns, list(cells), mapping)
                item = _base_item(file, row_number=number) | {
                    "columns": columns,
                    "cells": list(cells),
                    "column_mapping": mapping,
                    "fields": fields,
                }
                _vacancy_action(db, item, kind)
                items.append(item)
            return items
        pages = [
            {
                "number": page.number,
                "method": page.method,
                "confidence": page.confidence,
            }
            for page in parsed.pages
        ]
        item |= {"pages": pages, "text": parsed.text, "issues": list(parsed.issues)}
        if kind == "resume":
            item["fields"] = resume_fields(parsed.text)
            item["matches"] = candidate_matches(db, item["fields"], file["sha256"])
            if item["matches"]:
                item["action"] = "update"
                if len(item["matches"]) == 1:
                    item["existing_id"] = item["matches"][0]["id"]
                item["issues"].append(
                    {
                        "code": "possible_duplicate",
                        "message": "Проверьте совпадения по документу или контакту.",
                    }
                )
        else:
            item["fields"] = vacancy_fields(parsed.text)
            _vacancy_action(db, item, kind)
        return [item]
    except OSError:
        issue = {
            "code": "file_unavailable",
            "message": "Не удалось открыть черновик файла.",
        }
    except ImportProblem as error:
        issue = error.view()
    return [item | {"action": "error", "issues": [issue]}]


def _vacancy_action(db, item, namespace):
    fields = item["fields"]
    key = import_key(fields, namespace)
    if not fields.get("title") or not fields.get("role_family"):
        item["issues"].append(
            {
                "code": "missing_fields",
                "message": "Укажите название и семейство должности.",
            }
        )
    if key is None:
        return
    row = (
        db.execute(
            select(vacancy_import_reference).where(
                vacancy_import_reference.c.external_key == key
            )
        )
        .mappings()
        .one_or_none()
    )
    if row:
        item["existing_id"] = row["vacancy_id"]
        item["action"] = (
            "skip" if row["content_hash"] == vacancy_content_hash(fields) else "update"
        )


def build_review(
    execution: JobExecution, inputs: dict, storage: DocumentStorage
) -> dict:
    items = []
    files = inputs["files"]
    remaining = MAX_PREVIEW_ITEMS
    for index, file in enumerate(files):
        if not execution.progress(index, len(files)):
            return {}
        with execution.engine.connect() as db:
            parsed = _preview_file(
                db, storage, execution.job_id, inputs["kind"], file, remaining
            )
        items.extend(parsed)
        remaining -= sum(item["action"] != "error" for item in parsed)
    if not execution.progress(len(files), len(files)):
        return {}
    outcome = {
        "item_count": len(items),
        "error_count": sum(item["action"] == "error" for item in items),
    }
    payload = {
        "kind": inputs["kind"],
        "vacancy_id": inputs.get("vacancy_id"),
        "items": items,
    }

    def save(db):
        db.execute(
            insert(import_review).values(job_id=execution.job_id, payload=payload)
        )

    if execution.finish(outcome, save):
        used = {item["file_index"] for item in items if item["action"] != "error"}
        for file in files:
            if not file.get("problem") and file["index"] not in used:
                storage.staging(execution.job_id, file["index"]).unlink(missing_ok=True)
    return outcome
