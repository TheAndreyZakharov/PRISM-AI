"""Build a local, reproducible package from an explicit record selection."""

import csv
import json
from collections.abc import Iterable
from datetime import UTC, date, datetime
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import Field, model_validator
from sqlalchemy import or_, select

from services.api.analytics import AnalyticsQuery, aggregate
from services.api.chart_export import _csv_cell, csv_report, image_report
from services.api.db.schema import (
    application,
    candidate,
    candidate_interaction,
    candidate_note,
    prediction,
    recruiter_task,
    resume_document,
    stage_event,
    vacancy,
    vacancy_requirements,
)
from services.api.importing.storage import DocumentStorage
from services.api.jobs import JobExecution, _queue
from services.api.local_store import LocalModel, engine_for
from services.api.operations import ApiError, IdempotencyKey
from services.api.readiness import DATABASE_REVISION
from services.api.storage.bundle import private_directory
from services.api.storage.maintenance import job_record

router = APIRouter(prefix="/v1/exports")
Included = Literal["events", "contacts", "tasks", "predictions", "notes", "documents"]
Format = Literal["csv", "json", "pdf", "png"]


class Selection(LocalModel):
    vacancy_ids: list[UUID] = Field(default_factory=list, max_length=10_000)
    candidate_ids: list[UUID] = Field(default_factory=list, max_length=10_000)
    application_ids: list[UUID] = Field(default_factory=list, max_length=10_000)
    task_ids: list[UUID] = Field(default_factory=list, max_length=10_000)
    include: list[Included] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def personal_scope(self):
        if not (
            self.vacancy_ids
            or self.candidate_ids
            or self.application_ids
            or self.task_ids
        ):
            raise ValueError("At least one record must be selected.")
        return self


class ExportInput(LocalModel):
    destination: Literal["local", "horilla"]
    format: Format
    selection: Selection | None = None
    analytics_query: AnalyticsQuery | None = None
    field_mapping: dict[str, str] = Field(default_factory=dict, max_length=200)

    @model_validator(mode="after")
    def one_export(self):
        if (self.selection is None) == (self.analytics_query is None):
            raise ValueError("Export either records or an analytics result.")
        if self.selection and self.format not in {"csv", "json"}:
            raise ValueError("Record packages use CSV or JSON.")
        return self


def _serialize(value):
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError("Unsupported export value.")


def _json(value):
    return json.dumps(
        value, ensure_ascii=False, indent=2, sort_keys=True, default=_serialize
    ).encode()


def _rows(db, table, predicate, *, exclude=()):
    return [
        {"external_id": row["id"]}
        | {key: value for key, value in row.items() if key not in {"id", *exclude}}
        for row in db.execute(
            select(table).where(predicate).order_by(table.c.id)
        ).mappings()
    ]


def build_selection(
    db, selection: Selection
) -> tuple[dict[str, list[dict]], list[dict]]:
    wanted = {
        name: {str(value) for value in getattr(selection, f"{name}_ids")}
        for name in ("vacancy", "candidate", "application", "task")
    }
    selected = {
        name: set(
            db.execute(select(table.c.id).where(table.c.id.in_(wanted[name]))).scalars()
        )
        for name, table in (
            ("vacancy", vacancy),
            ("candidate", candidate),
            ("application", application),
            ("task", recruiter_task),
        )
    }
    issues = [
        {"kind": name, "external_id": value, "code": "not_found"}
        for name in selected
        for value in sorted(wanted[name] - selected[name])
    ]
    apps = _rows(
        db,
        application,
        or_(
            application.c.id.in_(selected["application"]),
            application.c.vacancy_id.in_(selected["vacancy"]),
            application.c.candidate_id.in_(selected["candidate"]),
        ),
    )
    if len(apps) > 20_000:
        raise ApiError(
            422, "export_limit", "Сузьте выборку до 20 000 связанных заявок."
        )
    vacancy_ids = selected["vacancy"] | {row["vacancy_id"] for row in apps}
    candidate_ids = selected["candidate"] | {row["candidate_id"] for row in apps}
    app_ids = {row["external_id"] for row in apps}
    groups = {
        "vacancies": _rows(db, vacancy, vacancy.c.id.in_(vacancy_ids)),
        "candidates": _rows(
            db,
            candidate,
            candidate.c.id.in_(candidate_ids),
            exclude=()
            if "contacts" in selection.include
            else ("email", "phone", "processing_basis"),
        ),
        "applications": apps,
        "requirements": [
            dict(row) | {"external_id": f"{row['vacancy_id']}:{row['version']}"}
            for row in db.execute(
                select(vacancy_requirements)
                .where(vacancy_requirements.c.vacancy_id.in_(vacancy_ids))
                .order_by(
                    vacancy_requirements.c.vacancy_id, vacancy_requirements.c.version
                )
            ).mappings()
        ],
    }
    if selected["task"]:
        groups["tasks"] = _rows(
            db, recruiter_task, recruiter_task.c.id.in_(selected["task"])
        )
    extras = {
        "events": (stage_event, stage_event.c.application_id.in_(app_ids), ()),
        "contacts": (
            candidate_interaction,
            candidate_interaction.c.candidate_id.in_(candidate_ids),
            (),
        ),
        "tasks": (
            recruiter_task,
            or_(
                recruiter_task.c.candidate_id.in_(candidate_ids),
                recruiter_task.c.vacancy_id.in_(vacancy_ids),
                recruiter_task.c.id.in_(selected["task"]),
            ),
            (),
        ),
        "predictions": (prediction, prediction.c.application_id.in_(app_ids), ()),
        "notes": (candidate_note, candidate_note.c.candidate_id.in_(candidate_ids), ()),
        "documents": (
            resume_document,
            resume_document.c.candidate_id.in_(candidate_ids),
            ("storage_key",),
        ),
    }
    for name in selection.include:
        table, predicate, exclude = extras[name]
        groups[name] = _rows(db, table, predicate, exclude=exclude)
    return groups, issues


def _mapped(rows: Iterable[dict], group: str, mapping: dict[str, str]):
    result = []
    for row in rows:
        keys = {key: mapping.get(f"{group}.{key}", key) for key in row}
        if any(not key.strip() or len(key) > 120 for key in keys.values()) or len(
            set(keys.values())
        ) != len(keys):
            raise ApiError(
                422,
                "invalid_field_mapping",
                "Проверьте уникальные имена полей экспорта.",
            )
        if keys["external_id"] != "external_id":
            raise ApiError(
                422, "invalid_field_mapping", "Сохраните стабильное поле external_id."
            )
        result.append({keys[key]: value for key, value in row.items()})
    return result


def _encode_table(rows, kind):
    if kind == "json":
        return _json(rows)
    buffer = StringIO(newline="")
    keys = list(dict.fromkeys(key for row in rows for key in row))
    if not keys:
        keys = ["external_id"]
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([_csv_cell(key) for key in keys])
    for row in rows:
        writing = []
        for key in keys:
            value = row.get(key)
            if isinstance(value, (list, dict)):
                value = _json(value).decode()
            writing.append(_csv_cell(value))
        writer.writerow(writing)
    return buffer.getvalue().encode("utf-8-sig")


def _analytics_file(db, command):
    result = aggregate(db, command.analytics_query)
    if command.format == "json":
        return _json(result)
    if command.format == "csv":
        return csv_report(result)
    return image_report(result, "Аналитика подбора", command.format, 0)


def export_path(profile: Path, identifier: str) -> Path:
    return (
        private_directory(private_directory(profile / "maintenance") / "exports")
        / f"{UUID(identifier)}.zip"
    )


def build_export(execution: JobExecution, inputs: dict, profile: Path):
    command = ExportInput.model_validate(inputs)
    artifact_id = str(uuid4())
    destination = export_path(profile, artifact_id)
    issues = []
    checksums = {}
    counts = {}
    subject_ids = []
    try:
        with NamedTemporaryFile(
            dir=destination.parent, prefix=".export-", delete=False
        ) as handle:
            temporary = Path(handle.name)
            try:
                with ZipFile(
                    handle, "w", compression=ZIP_DEFLATED, compresslevel=3
                ) as archive:
                    if command.selection:
                        with execution.engine.connect() as db:
                            groups, issues = build_selection(db, command.selection)
                            subject_ids = [
                                row["external_id"] for row in groups["candidates"]
                            ]
                            documents = {
                                row["id"]: row["storage_key"]
                                for row in db.execute(
                                    select(resume_document).where(
                                        resume_document.c.id.in_(
                                            [
                                                row["external_id"]
                                                for row in groups.get("documents", [])
                                            ]
                                        ),
                                    )
                                ).mappings()
                            }
                        for name, rows in groups.items():
                            if not execution.is_active():
                                return {}
                            content = _encode_table(
                                _mapped(rows, name, command.field_mapping),
                                command.format,
                            )
                            filename = f"{name}.{command.format}"
                            counts[name] = len(rows)
                            checksums[filename] = sha256(content).hexdigest()
                            archive.writestr(filename, content)
                        storage = DocumentStorage(profile)
                        for row in groups.get("documents", []):
                            if not execution.is_active():
                                return {}
                            identity = row["external_id"]
                            try:
                                content = storage.read_original(documents[identity])
                                if (
                                    len(content) != row["byte_size"]
                                    or sha256(content).hexdigest() != row["sha256"]
                                ):
                                    raise OSError
                            except OSError:
                                issues.append(
                                    {
                                        "kind": "documents",
                                        "external_id": identity,
                                        "code": "file_unavailable",
                                    }
                                )
                                continue
                            extension = {
                                "application/pdf": "pdf",
                                "text/plain": "txt",
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
                            }.get(row["media_type"], "bin")
                            filename = f"documents/{identity}.{extension}"
                            checksums[filename] = sha256(content).hexdigest()
                            archive.writestr(filename, content)
                    else:
                        with execution.engine.connect() as db:
                            content = _analytics_file(db, command)
                        filename = f"analytics.{command.format}"
                        counts["analytics"] = 1
                        checksums[filename] = sha256(content).hexdigest()
                        archive.writestr(filename, content)
                    archive.writestr("issues.json", _json(issues))
                    checksums["issues.json"] = sha256(_json(issues)).hexdigest()
                    archive.writestr(
                        "manifest.json",
                        _json(
                            {
                                "export_version": 1,
                                "database_revision": DATABASE_REVISION,
                                "created_at": datetime.now(UTC),
                                "counts": counts,
                                "checksums": checksums,
                                "mapping": command.field_mapping,
                                "issue_count": len(issues),
                            }
                        ),
                    )
                handle.flush()
                temporary.rename(destination)
            finally:
                temporary.unlink(missing_ok=True)
        if not execution.finish(
            {
                "artifact_id": artifact_id,
                "download_available": True,
                "succeeded": sum(counts.values()),
                "failed": len(issues),
                "subject_ids": subject_ids,
            }
        ):
            destination.unlink(missing_ok=True)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return {}


@router.post("", status_code=202)
def create_export(request: Request, body: ExportInput, idempotency_key: IdempotencyKey):
    if body.destination != "local":
        raise ApiError(
            409,
            "destination_unavailable",
            "Для Horilla используйте экран экспорта с предпросмотром.",
        )
    return _queue(request).enqueue(
        "export", idempotency_key, body.model_dump(by_alias=True, mode="json")
    )


@router.get("/{job_id}/download")
def download_export(request: Request, job_id: UUID):
    with engine_for(request).connect() as db:
        job = job_record(db, str(job_id), "export")
    result = job["result_data"] or {}
    if job["state"] != "completed" or not result.get("download_available"):
        raise ApiError(409, "export_unavailable", "Экспорт ещё недоступен.")
    artifact = export_path(request.app.state.maintenance.profile, result["artifact_id"])
    if artifact.is_symlink() or not artifact.is_file():
        raise ApiError(404, "export_unavailable", "Файл экспорта недоступен.")
    return FileResponse(
        artifact,
        filename=f"PRISM-AI-{job_id}.zip",
        media_type="application/zip",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
