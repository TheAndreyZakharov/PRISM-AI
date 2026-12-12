"""Publish reviewed rows using the same transactions as the local workspace."""

import re
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import Field, StrictInt, ValidationError, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from services.api.applications import ApplicationInput, insert_application
from services.api.candidates import CandidateInput
from services.api.db.schema import (
    candidate,
    import_job,
    import_review,
    resume_document,
    vacancy,
    vacancy_import_reference,
    vacancy_requirements,
)
from services.api.importing.parsers import MEDIA_TYPES, PARSER_VERSION
from services.api.importing.review import (
    MAX_PREVIEW_ITEMS,
    candidate_matches,
    get_review,
    import_key,
)
from services.api.importing.suggestions import (
    TABLE_COLUMNS,
    canonical,
    map_row,
    vacancy_content_hash,
)
from services.api.local_store import LocalModel, row_by_id
from services.api.operations import ApiError, instant, now_micros
from services.api.vacancies import (
    VacancyCreate,
    VacancyFields,
    _check_fields,
    _insert_requirements,
    insert_vacancy,
    latest_requirements,
)

Scalar = str | int | float | bool | None
CANDIDATE_SOURCE = "Импорт резюме"
RESUME_FIELDS = {
    "display_name",
    "email",
    "phone",
    "processing_basis",
    "source",
    "role",
    "experience",
    "dates",
    "education",
    "skills",
    "certifications",
    "languages",
    "projects",
}


class Selection(LocalModel):
    item_id: UUID
    existing_id: UUID | None = None
    corrected_fields: dict[str, Scalar] = Field(default_factory=dict, max_length=25)
    allow_shared_contact: bool = False


class Confirmation(LocalModel):
    expected_revision: StrictInt = Field(ge=1)
    selected_items: list[Selection] = Field(min_length=1, max_length=MAX_PREVIEW_ITEMS)
    column_mapping: dict[str, str] | None = Field(default=None, max_length=60)
    file_column_mappings: dict[int, dict[str, str]] = Field(
        default_factory=dict, max_length=20
    )

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.item_id for item in self.selected_items}) != len(
            self.selected_items
        ):
            raise ValueError("Select each import row once.")
        if any(
            not 0 <= index < 20 or set(mapping).difference(TABLE_COLUMNS)
            for index, mapping in self.file_column_mappings.items()
        ):
            raise ValueError("Correspondence must refer to known fields and files.")
        return self


def _vacancy_body(fields):
    data = {
        key: value for key, value in fields.items() if key in VacancyFields.model_fields
    }
    for key in ("salary_min_minor", "salary_max_minor"):
        if isinstance(data.get(key), str) and re.fullmatch(r"[0-9]{1,16}", data[key]):
            data[key] = int(data[key])
    criteria = {}
    for name, mandatory in (("mandatory_skills", True), ("desired_skills", False)):
        for label in re.split(r"[;\n]+", fields.get(name) or ""):
            label = label.strip(" •-\t")
            if label:
                key = canonical(label)
                criteria.setdefault(
                    key,
                    {
                        "key": key,
                        "label": label,
                        "kind": "skill",
                        "mandatory": mandatory,
                        "weight": 1.0,
                        "source": "Подтверждённый импорт",
                    },
                )
    return VacancyCreate.model_validate(
        data
        | {
            "requirements": {
                "criteria": list(criteria.values()),
                "applicable_stages": ["screening", "assessment", "interview"],
                "reason": "Подтверждённый импорт",
            },
        }
    )


def _publish_vacancy(db, fields, choice, kind, now):
    if set(fields).difference(TABLE_COLUMNS):
        raise ApiError(422, "invalid_fields", "Таблица содержит неизвестное поле.")
    body = _vacancy_body(fields)
    data = body.model_dump(exclude={"requirements"}, exclude_unset=True)
    _check_fields(data)
    key = import_key(fields, kind)
    checksum = vacancy_content_hash(fields)
    ref = (
        db.execute(
            select(vacancy_import_reference).where(
                vacancy_import_reference.c.external_key == key
            )
        )
        .mappings()
        .one_or_none()
    )
    selected_id = str(choice.existing_id) if choice.existing_id else None
    if ref and selected_id and ref["vacancy_id"] != selected_id:
        raise ApiError(
            409,
            "vacancy_identity_conflict",
            "У строки уже есть другая связанная вакансия.",
        )
    record_id = ref["vacancy_id"] if ref else selected_id
    if record_id is None:
        record_id = insert_vacancy(db, body)["id"]
        action = "create"
    else:
        current = row_by_id(db, vacancy, record_id)
        if current["archived_at"] is not None:
            raise ApiError(409, "vacancy_unavailable", "Вакансия архивирована.")
        if ref and ref["content_hash"] == checksum:
            return {"record_id": record_id, "action": "skip"}
        _check_fields(dict(current) | data)
        db.execute(update(vacancy).where(vacancy.c.id == record_id).values(**data))
        if {"mandatory_skills", "desired_skills"} & fields.keys():
            version = db.execute(select(latest_requirements(record_id))).scalar_one()
            stages = db.execute(
                select(vacancy_requirements.c.applicable_stages).where(
                    vacancy_requirements.c.vacancy_id == record_id,
                    vacancy_requirements.c.version == version,
                )
            ).scalar_one()
            # A vacancy's existing applications keep their pinned requirements.
            _insert_requirements(
                db,
                record_id,
                version + 1,
                body.requirements.model_copy(update={"applicable_stages": stages}),
                now,
            )
        action = "update"
    db.execute(
        sqlite_insert(vacancy_import_reference)
        .values(external_key=key, content_hash=checksum, vacancy_id=record_id)
        .on_conflict_do_update(
            index_elements=[vacancy_import_reference.c.external_key],
            set_={"content_hash": checksum},
        )
    )
    return {"record_id": record_id, "action": action}


def _publish_resume(
    db, storage, created, preview_id, item, fields, file, choice, vacancy_id, now
):
    if set(fields).difference(RESUME_FIELDS):
        raise ApiError(422, "invalid_fields", "Резюме содержит неизвестное поле.")
    existing_id = str(choice.existing_id) if choice.existing_id else None
    matches = candidate_matches(db, fields, file["sha256"])
    if existing_id is None and any(
        match["reason"] == "sha256" or not choice.allow_shared_contact
        for match in matches
    ):
        raise ApiError(
            409, "candidate_match_required", "Выберите кандидата по совпадению."
        )
    if existing_id is None:
        data = CandidateInput.model_validate(
            {key: fields[key] for key in CandidateInput.model_fields if key in fields}
            | {"source": fields.get("source") or CANDIDATE_SOURCE}
        ).model_dump(exclude={"archived"})
        person_id = db.execute(
            insert(candidate).values(**data, created_at=now).returning(candidate.c.id)
        ).scalar_one()
        action = "create"
    else:
        if row_by_id(db, candidate, existing_id)["archived_at"] is not None:
            raise ApiError(409, "candidate_unavailable", "Кандидат архивирован.")
        if any(
            match["reason"] == "sha256" and match["id"] != existing_id
            for match in matches
        ):
            raise ApiError(
                409,
                "candidate_match_required",
                "Этот документ уже связан с другим кандидатом.",
            )
        person_id = existing_id
        action = "update"
    document_id = db.execute(
        select(resume_document.c.id).where(
            resume_document.c.candidate_id == person_id,
            resume_document.c.sha256 == file["sha256"],
        )
    ).scalar_one_or_none()
    if document_id is None:
        data = storage.read(preview_id, item["file_index"])
        if sha256(data).hexdigest() != file["sha256"]:
            raise ApiError(409, "file_changed", "Содержимое черновика изменилось.")
        storage_id = str(uuid4())
        created.append(storage.promote(preview_id, item["file_index"], storage_id))
        extension = "." + file["name"].rsplit(".", 1)[-1].lower()
        document_id = db.execute(
            insert(resume_document)
            .values(
                candidate_id=person_id,
                storage_key=storage_id,
                sha256=file["sha256"],
                media_type=MEDIA_TYPES[extension],
                byte_size=file["size"],
                original_name=file["name"],
                parser_version=PARSER_VERSION,
                extracted_text=item["text"],
                extracted_fields=fields,
                ocr_pages=item["pages"],
                review_state="confirmed",
                imported_at=now,
                confirmed_at=now,
            )
            .returning(resume_document.c.id)
        ).scalar_one()
    else:
        action = "skip"
    result = {"record_id": person_id, "document_id": document_id, "action": action}
    if vacancy_id:
        registration = insert_application(
            db,
            ApplicationInput(
                candidate_id=person_id,
                vacancy_id=vacancy_id,
                source=CANDIDATE_SOURCE,
                applied_at=instant(now),
            ),
        )
        result["application_id"] = registration["item"]["id"]
        if registration["status"] == 201 and action == "skip":
            result["action"] = "update"
    return result


def publish_review(execution, inputs, storage):
    preview_id = inputs["preview_id"]
    command = Confirmation.model_validate(inputs["command"])
    created = []
    cleanup = set()

    def save(db):
        row = get_review(db, preview_id)
        if (
            row["confirmed_at"] is not None
            or row["revision"] != command.expected_revision
        ):
            raise ApiError(409, "stale_preview", "Откройте текущий предпросмотр.")
        source = db.execute(
            select(import_job.c.input_data).where(import_job.c.id == preview_id)
        ).scalar_one()
        now = now_micros()
        payload = row["payload"]
        items = {item["item_id"]: item for item in payload["items"]}
        outcomes = []
        for choice in command.selected_items:
            item_id = str(choice.item_id)
            item = items.get(item_id)
            if not item or item["action"] == "error" or item.get("confirmed"):
                outcomes.append(
                    {
                        "item_id": item_id,
                        "action": "error",
                        "error": {
                            "code": "item_unavailable",
                            "message": "Строка недоступна.",
                        },
                    }
                )
                continue
            fields = item["fields"]
            mapping = command.file_column_mappings.get(
                item["file_index"], command.column_mapping
            )
            if mapping is not None and item.get("columns"):
                fields = map_row(item["columns"], item["cells"], mapping)
            fields = fields | choice.corrected_fields
            fields = {
                key: value for key, value in fields.items() if value not in ("", None)
            }
            before = len(created)
            try:
                with db.begin_nested():
                    if payload["kind"] == "resume":
                        outcome = _publish_resume(
                            db,
                            storage,
                            created,
                            preview_id,
                            item,
                            fields,
                            source["files"][item["file_index"]],
                            choice,
                            payload["vacancy_id"],
                            now,
                        )
                    else:
                        outcome = _publish_vacancy(
                            db, fields, choice, payload["kind"], now
                        )
            except (ApiError, ValidationError, OSError, TypeError) as error:
                for path in created[before:]:
                    path.unlink(missing_ok=True)
                del created[before:]
                issue = (
                    {"code": error.code, "message": error.message}
                    if isinstance(error, ApiError)
                    else {
                        "code": "invalid_fields",
                        "message": "Проверьте поля или исходный файл.",
                    }
                )
                outcomes.append({"item_id": item_id, "action": "error", "error": issue})
            else:
                outcomes.append({"item_id": item_id} | outcome)
                item["confirmed"] = True
                item["existing_id"] = outcome["record_id"]
                item["action"] = "skip"
                for key in ("text", "matches", "fields", "cells"):
                    item.pop(key, None)
                item["fields"] = {}
                cleanup.add(item["file_index"])
        pending = {
            item["file_index"]
            for item in items.values()
            if not item.get("confirmed") and item["action"] != "error"
        }
        cleanup.difference_update(pending)
        db.execute(
            update(import_review)
            .where(import_review.c.job_id == preview_id)
            .values(
                payload=payload,
                revision=row["revision"] + 1,
                confirmed_at=now if not pending else None,
            )
        )
        return {
            "items": outcomes,
            "preview_id": preview_id,
            "revision": row["revision"] + 1,
        }

    try:
        completed = execution.finish({}, save)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    if completed:
        for index in cleanup:
            storage.staging(preview_id, index).unlink(missing_ok=True)
    return {}
