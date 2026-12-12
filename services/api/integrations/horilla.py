"""Preview and explicitly publish a selected local export to Horilla."""

import json
from datetime import date
from hashlib import sha256
from html import escape
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from services.api.db.schema import (
    horilla_application_link,
    horilla_vacancy_link,
    resume_document,
)
from services.api.importing.storage import DocumentStorage
from services.api.importing.suggestions import normalized_email
from services.api.integrations.connections import credential, preferences
from services.api.integrations.horilla_provider import (
    STAGE_TYPES,
    ExportFailure,
    HorillaProvider,
    HrmsExportProvider,
)
from services.api.jobs import JobExecution, _queue
from services.api.local_store import LocalModel, engine_for
from services.api.operations import ApiError, IdempotencyKey
from services.api.settings import _profile, horilla_address
from services.api.storage.exports import Selection, build_selection

router = APIRouter(prefix="/v1/integrations/horilla")
RemoteId = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
MAX_RECORDS = 30
MAX_PDF = 16_000_000
FILE_ONLY_GROUPS = {
    "requirements",
    "events",
    "notes",
    "predictions",
    "contacts",
    "tasks",
}


class HorillaTransfer(LocalModel):
    selection: Selection
    company_id: RemoteId
    job_position_id: RemoteId
    start_date: date
    send_description: bool = False
    send_candidate_contacts: bool = False
    send_pdf: bool = False


class HorillaConfirmation(HorillaTransfer):
    preview_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class PendingCredentials:
    def __init__(self):
        self.lock = Lock()
        self.entries = {}

    def store(self, job_id, value):
        with self.lock:
            now = monotonic()
            self.entries = {
                key: item for key, item in self.entries.items() if item[1] > now
            }
            if len(self.entries) >= 16:
                raise ApiError(
                    409,
                    "horilla_queue_full",
                    "Дождитесь завершения других экспортов в Horilla.",
                )
            self.entries[job_id] = (value, now + 300)

    def take(self, job_id):
        with self.lock:
            item = self.entries.pop(job_id, None)
            if item and item[1] > monotonic():
                return item[0]
        raise ApiError(
            409,
            "horilla_token_expired",
            "Подтвердите экспорт заново для доступа к токену Horilla.",
        )


def _target(settings):
    try:
        return horilla_address(settings.get("horilla_base_url") or "")
    except ValueError:
        raise ApiError(
            422, "integration_config_required", "Сохраните адрес Horilla в настройках."
        ) from None


def _documents(db, candidates):
    rows = db.execute(
        select(resume_document)
        .where(
            resume_document.c.candidate_id.in_(candidates),
            resume_document.c.review_state == "confirmed",
            resume_document.c.media_type == "application/pdf",
            resume_document.c.byte_size <= MAX_PDF,
        )
        .order_by(resume_document.c.confirmed_at.desc(), resume_document.c.id)
    ).mappings()
    latest = {}
    for document in rows:
        latest.setdefault(document["candidate_id"], document)
    return latest


def _preview(db, body):
    profile = _profile(db)
    target = _target(profile["settings"] if profile else {})
    include = set(body.selection.include)
    if body.send_candidate_contacts:
        include.add("contacts")
    selection = body.selection.model_copy(update={"include": sorted(include)})
    groups, issues = build_selection(db, selection)
    if (
        sum(len(groups[key]) for key in ("vacancies", "candidates", "applications"))
        > MAX_RECORDS
    ):
        raise ApiError(
            422,
            "horilla_scope_limit",
            "Сузьте выборку до 30 вакансий, кандидатов и заявок.",
        )
    prospects = {person["external_id"]: person for person in groups["candidates"]}
    docs = (
        _documents(db, prospects)
        if body.send_candidate_contacts and body.send_pdf
        else {}
    )
    role_view = [
        {
            "external_id": role["external_id"],
            "title": role["title"][:50],
            "description": f"PRISM-AI: {role['external_id']}"
            + (f"\n\n{escape(role['description'])}" if body.send_description else ""),
            "company_id": body.company_id,
            "job_position_id": body.job_position_id,
            "start_date": body.start_date.isoformat(),
        }
        for role in groups["vacancies"]
    ]
    applications = []
    represented = set()
    for app in groups["applications"]:
        person = prospects[app["candidate_id"]]
        identity = app["external_id"]
        email = normalized_email(person.get("email"))
        if not body.send_candidate_contacts or not email:
            issues.append(
                {
                    "external_id": identity,
                    "kind": "application",
                    "code": "contacts_required",
                }
            )
            continue
        if app["stage"] not in STAGE_TYPES:
            issues.append(
                {
                    "external_id": identity,
                    "kind": "application",
                    "code": "stage_file_only",
                }
            )
            continue
        represented.add(app["candidate_id"])
        doc = docs.get(app["candidate_id"])
        applications.append(
            {
                "external_id": identity,
                "vacancy_id": app["vacancy_id"],
                "candidate_id": app["candidate_id"],
                "name": person["display_name"][:100],
                "email": email,
                "stage": app["stage"],
                "job_position_id": body.job_position_id,
                "pdf": {
                    "id": doc["id"],
                    "name": doc["original_name"],
                    "sha256": doc["sha256"],
                }
                if doc
                else None,
            }
        )
    for identity in sorted(prospects.keys() - represented):
        issues.append(
            {
                "external_id": identity,
                "kind": "candidate",
                "code": "candidate_file_only",
            }
        )
    file_only = [
        {"kind": key, "count": len(groups[key])}
        for key in sorted(FILE_ONLY_GROUPS & groups.keys())
        if groups[key]
    ]
    optional_files = groups.get("documents", [])
    if optional_files:
        file_only.append({"kind": "documents", "count": len(optional_files)})
    payload = {
        "destination": target,
        "vacancies": role_view,
        "applications": applications,
        "issues": issues,
        "file_only": file_only,
    }
    digest = sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    return payload | {"digest": digest}


def _linked(db, table, local_column, target, external_id):
    return db.execute(
        select(table.c.remote_id).where(
            table.c.destination == target,
            local_column == external_id,
        )
    ).scalar_one_or_none()


def _send(execution, provider: HrmsExportProvider, storage: DocumentStorage, preview):
    results = [{"state": "file_only", **item} for item in preview["issues"]]
    total = len(preview["vacancies"]) + len(preview["applications"])
    vacancy_remote_ids = {}
    target = preview["destination"]

    def transfer(entity, record):
        identity = record["external_id"]
        table, column = (
            (horilla_vacancy_link, horilla_vacancy_link.c.vacancy_id)
            if entity == "vacancy"
            else (horilla_application_link, horilla_application_link.c.application_id)
        )
        result = {"kind": entity, "external_id": identity}
        try:
            with execution.engine.connect() as db:
                mapped = _linked(db, table, column, target, identity)
                pdf = None
                if record.get("pdf") and not mapped:
                    doc = (
                        db.execute(
                            select(resume_document).where(
                                resume_document.c.id == record["pdf"]["id"],
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if doc is None:
                        raise ExportFailure("source_changed")
                    try:
                        pdf = storage.read_original(doc["storage_key"])
                    except OSError:
                        raise ExportFailure("source_changed") from None
                    if sha256(pdf).hexdigest() != record["pdf"]["sha256"]:
                        raise ExportFailure("source_changed")
            if entity == "vacancy":
                remote = provider.upsert_vacancy(record, mapped)
                vacancy_remote_ids[identity] = remote
            else:
                remote_role = vacancy_remote_ids.get(record["vacancy_id"])
                if remote_role is None:
                    raise ExportFailure("vacancy_not_exported")
                remote = provider.upsert_application(record, remote_role, mapped, pdf)
            with execution.engine.begin() as db:
                db.execute(
                    insert(table)
                    .values(
                        {
                            "destination": target,
                            column.name: identity,
                            "remote_id": remote,
                        },
                    )
                    .on_conflict_do_update(
                        index_elements=[table.c.destination, column],
                        set_={"remote_id": remote},
                    )
                )
            return result | {"state": "exported", "remote_id": remote}
        except ExportFailure as error:
            state = "file_only" if error.code == "pdf_consent_required" else "failed"
            return result | {"state": state, "code": error.code}

    count = 0
    for entity, group in (("vacancy", "vacancies"), ("application", "applications")):
        for record in preview[group]:
            if not execution.progress(count, total):
                return {}
            results.append(transfer(entity, record))
            count += 1
    if not execution.progress(count, total):
        return {}
    return {
        "records": results,
        "file_only": preview["file_only"],
        "succeeded": sum(row["state"] == "exported" for row in results),
        "failed": sum(row["state"] == "failed" for row in results),
    }


class HorillaExport:
    def __init__(self, profile: Path):
        self.credentials = PendingCredentials()
        self.storage = DocumentStorage(profile)

    def run(self, execution: JobExecution, inputs):
        authorization = self.credentials.take(execution.job_id)
        body = HorillaConfirmation.model_validate(inputs)
        with execution.engine.connect() as db:
            preview = _preview(db, body)
        if preview["digest"] != body.preview_digest:
            raise ApiError(
                409,
                "horilla_preview_changed",
                "Данные или настройки изменились. Откройте предпросмотр заново.",
            )
        provider = HorillaProvider(preview["destination"], authorization)
        return _send(execution, provider, self.storage, preview)


@router.post("/directory")
def horilla_directory(request: Request):
    target = _target(preferences(request))
    token = credential(request, target)
    try:
        return HorillaProvider(target, token).directory()
    except ExportFailure as error:
        raise ApiError(
            502, error.code, "Не удалось загрузить справочники Horilla."
        ) from None


@router.post("/preview")
def preview_horilla(request: Request, body: HorillaTransfer):
    with engine_for(request).connect() as db:
        return _preview(db, body)


@router.post("/exports", status_code=202)
def export_horilla(
    request: Request, body: HorillaConfirmation, idempotency_key: IdempotencyKey
):
    with engine_for(request).connect() as db:
        preview = _preview(db, body)
    if preview["digest"] != body.preview_digest:
        raise ApiError(
            409,
            "horilla_preview_changed",
            "Данные или настройки изменились. Откройте предпросмотр заново.",
        )
    token = credential(request, preview["destination"])
    stored = request.app.state.horilla.credentials
    return _queue(request).enqueue(
        "horilla_export",
        idempotency_key,
        body.model_dump(mode="json"),
        prepare=lambda job_id: stored.store(job_id, token),
    )
