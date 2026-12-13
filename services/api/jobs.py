"""Durable SQLite queue shared by local background operations."""

import json
import logging
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable
from threading import Event
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.exc import SQLAlchemyError

from services.api.db.schema import import_job
from services.api.operations import (
    ApiError,
    IdempotencyKey,
    instant,
    now_micros,
    replay_action,
)

JobState = Literal["queued", "running", "completed", "failed", "cancelled"]
JobKind = Literal[
    "import_preview",
    "import_commit",
    "export",
    "prediction",
    "explanation",
    "market_capture",
    "analytics_report",
    "horilla_export",
    "candidate_deletion",
    "backup",
    "restore_validate",
    "restore_activate",
]
JobHandler = Callable[["JobExecution", dict[str, Any]], dict[str, Any]]
JOB_ERRORS = {
    "process_interrupted": "Задание прервано. Его можно повторить.",
    "job_failed": "Не удалось завершить задание.",
    "checkpoint_changed": "Данные этапа изменились. Обновите заявку и повторите прогноз.",
    "model_incompatible": "Комплект модели повреждён или несовместим.",
    "unsupported_role_family": "Для этой группы вакансий прогноз не проверен.",
    "missing_professional_evidence": "Недостаточно подтверждённых профессиональных данных.",
    "stale_preview": "Предпросмотр изменился. Откройте его снова.",
    "preview_unavailable": "Предпросмотр ещё не готов.",
    "backup_password_expired": "Введите пароль заново на странице хранилища.",
    "backup_authentication": "Пароль неверен или данные копии повреждены.",
    "backup_truncated": "Файл резервной копии обрывается.",
    "backup_format": "Формат резервной копии не поддерживается.",
    "backup_manifest": "Оглавление резервной копии повреждено.",
    "backup_database_integrity": "База копии не прошла проверку целостности.",
    "backup_integrity": "Контрольная сумма вложения в копии отличается.",
    "backup_file_reference": "Вложение в копии не соответствует базе.",
    "invalid_backup_path": "В резервной копии найден недопустимый путь.",
    "invalid_backup_password": "Введите пароль длиной от 12 символов.",
    "backup_size": "Копия превышает допустимый объём.",
    "restore_validation": "Копия повреждена или база не прошла пробную миграцию.",
    "restore_source_missing": "Выберите файл резервной копии заново.",
    "restore_not_ready": "Сначала проверьте резервную копию.",
    "profile_file_changed": "Вложение профиля отличается от записи в базе.",
    "unsupported_database": "Версия базы или копии не поддерживается.",
    "market_captcha": "hh.ru потребовал CAPTCHA. Запрос остановлен.",
    "market_forbidden": "Источник отказал в доступе к публичному запросу.",
    "market_rate_limit": "Источник ограничил частоту запросов.",
    "market_invalid_filters": "Источник отклонил параметры поиска.",
    "market_unavailable": "Источник рынка сейчас недоступен. Сохранённые снимки доступны.",
    "market_invalid_response": "Источник вернул неизвестный формат.",
    "market_contact_required": "Укажите контакт для hh.ru в настройках.",
    "market_vacancy_missing": "Вакансия больше недоступна.",
    "horilla_token_expired": "Подтвердите экспорт заново для доступа к токену Horilla.",
    "horilla_preview_changed": "Данные или настройки изменились. Откройте предпросмотр заново.",
}


def job_view(row: RowMapping, *, include_report: bool = True) -> dict[str, Any]:
    code = row["result_code"] if row["state"] == "failed" else None
    return {
        "id": row["id"],
        "kind": row["kind"],
        "state": row["state"],
        "progress_count": row["progress_count"],
        "total_count": row["total_count"],
        "created_at": instant(row["created_at"]),
        "finished_at": instant(row["finished_at"]),
        "result": row["result_data"]
        if include_report or row["kind"] != "analytics_report"
        else None,
        "error": {
            "code": code,
            "message": JOB_ERRORS.get(code, JOB_ERRORS["job_failed"]),
        }
        if code
        else None,
    }


class JobExecution:
    def __init__(self, engine: Engine, job_id: str, attempt: int) -> None:
        self.engine = engine
        self.job_id = job_id
        self.active = and_(
            import_job.c.id == job_id,
            import_job.c.attempt == attempt,
            import_job.c.state == "running",
        )

    def progress(self, count: int, total: int | None) -> bool:
        with self.engine.begin() as db:
            return (
                db.execute(
                    update(import_job)
                    .where(self.active)
                    .values(progress_count=count, total_count=total)
                ).rowcount
                == 1
            )

    def is_active(self) -> bool:
        with self.engine.connect() as db:
            return (
                db.execute(
                    select(import_job.c.id).where(self.active)
                ).scalar_one_or_none()
                is not None
            )

    def finish(
        self,
        result: dict[str, Any],
        save: Callable[[Connection], dict[str, Any] | None] | None = None,
    ) -> bool:
        """Commit the real local result and its job state in the same transaction."""
        with self.engine.begin() as db:
            changed = (
                db.execute(
                    update(import_job)
                    .where(self.active)
                    .values(
                        state="completed",
                        finished_at=now_micros(),
                        result_data=result,
                    )
                ).rowcount
                == 1
            )
            if changed and save is not None:
                saved_result = save(db)
                if saved_result is not None:
                    db.execute(
                        update(import_job)
                        .where(import_job.c.id == self.job_id)
                        .values(result_data=saved_result)
                    )
            return changed

    def fail(self, code: str) -> None:
        with self.engine.begin() as db:
            db.execute(
                update(import_job)
                .where(self.active)
                .values(
                    state="failed",
                    finished_at=now_micros(),
                    result_code=code,
                )
            )


class JobQueue:
    def __init__(
        self, engine: Engine, handlers: dict[str, JobHandler] | None = None
    ) -> None:
        self.engine = engine
        self.handlers = handlers or {}
        self.wake = Event()

    def recover(self) -> None:
        with self.engine.begin() as db:
            db.execute(
                update(import_job)
                .where(import_job.c.state == "running")
                .values(
                    state="failed",
                    result_code="process_interrupted",
                    finished_at=now_micros(),
                )
            )

    def enqueue(
        self,
        kind: JobKind,
        key: str,
        inputs: dict[str, Any],
        *,
        prepare: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        with self.engine.begin() as db:
            row = (
                db.execute(
                    insert(import_job)
                    .values(
                        kind=kind,
                        idempotency_key=key,
                        input_data=inputs,
                        created_at=now_micros(),
                    )
                    .on_conflict_do_nothing(
                        index_elements=[import_job.c.kind, import_job.c.idempotency_key]
                    )
                    .returning(import_job)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                row = (
                    db.execute(
                        select(import_job).where(
                            import_job.c.kind == kind,
                            import_job.c.idempotency_key == key,
                        )
                    )
                    .mappings()
                    .one()
                )
                if (row["input_data"] or {}) != inputs:
                    raise ApiError(
                        409,
                        "idempotency_conflict",
                        "Этот ключ уже использован для другого задания.",
                    )
            elif prepare is not None:
                prepare(row["id"])
        self.wake.set()
        return job_view(row)

    def process_one(self) -> bool:
        if not self.handlers:
            return False
        with self.engine.connect() as db:
            first = db.execute(
                select(import_job.c.id)
                .where(
                    import_job.c.state == "queued",
                    import_job.c.kind.in_(tuple(self.handlers)),
                )
                .order_by(import_job.c.created_at, import_job.c.id)
                .limit(1)
            ).scalar_one_or_none()
        if first is None:
            return False
        with self.engine.begin() as db:
            row = (
                db.execute(
                    update(import_job)
                    .where(import_job.c.id == first, import_job.c.state == "queued")
                    .values(
                        state="running",
                        attempt=import_job.c.attempt + 1,
                    )
                    .returning(import_job)
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return False
        execution = JobExecution(self.engine, row["id"], row["attempt"])
        try:
            result = self.handlers[row["kind"]](execution, row["input_data"] or {})
            execution.finish(result)
        except ApiError as error:
            execution.fail(error.code)
        except Exception:
            execution.fail("job_failed")
        return True

    def serve(self, stopped: Event, tick: Callable[[], None] | None = None) -> None:
        while not stopped.is_set():
            try:
                if tick:
                    tick()
                if self.process_one():
                    continue
            except SQLAlchemyError:
                logging.getLogger(__name__).warning("background_queue_storage_error")
            self.wake.wait(0.5)
            self.wake.clear()

    def change(
        self, job_id: str, action: Literal["cancel", "retry"], key: str
    ) -> dict[str, Any]:
        def apply() -> dict[str, Any]:
            if action == "cancel":
                allowed = ("queued", "running")
                changes = {"state": "cancelled", "finished_at": now_micros()}
            else:
                if _get(db, job_id)["kind"] == "horilla_export":
                    raise ApiError(
                        409,
                        "horilla_token_expired",
                        "Подтвердите экспорт заново для доступа к токену Horilla.",
                    )
                allowed = ("failed", "cancelled")
                changes = {
                    "state": "queued",
                    "finished_at": None,
                    "progress_count": 0,
                    "total_count": None,
                    "result_code": None,
                    "result_data": None,
                }
            changed = (
                db.execute(
                    update(import_job)
                    .where(
                        import_job.c.id == job_id,
                        import_job.c.state.in_(allowed),
                    )
                    .values(**changes)
                    .returning(import_job)
                )
                .mappings()
                .one_or_none()
            )
            if changed is None:
                _get(db, job_id)
                raise ApiError(
                    409,
                    "invalid_transition",
                    "Действие недоступно для текущего состояния задания.",
                )
            return job_view(changed)

        with self.engine.begin() as db:
            result = replay_action(db, key, ("job", job_id, action), apply)
        self.wake.set()
        return result


def _get(db: Connection, job_id: str) -> RowMapping:
    row = (
        db.execute(select(import_job).where(import_job.c.id == job_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApiError(404, "not_found", "Задание не найдено.")
    return row


def _queue(request: Request) -> JobQueue:
    queue = request.app.state.jobs
    if queue is None:
        raise ApiError(503, "profile_unavailable", "Локальное хранилище недоступно.")
    return queue


def _decode_cursor(cursor: str, state: str | None, kind: str | None) -> tuple[int, str]:
    try:
        saved_state, saved_kind, created, job_id = json.loads(urlsafe_b64decode(cursor))
        if (
            (saved_state, saved_kind) != (state, kind)
            or type(created) is not int
            or not 0 <= created < 2**63
        ):
            raise ValueError
        return created, str(UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ApiError(
            400, "invalid_filter", "Курсор не соответствует выбранным фильтрам."
        ) from None


router = APIRouter(prefix="/v1/jobs")


@router.get("")
def list_jobs(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    state: JobState | None = None,
    kind: JobKind | None = None,
):
    query = (
        select(import_job)
        .order_by(import_job.c.created_at.desc(), import_job.c.id.desc())
        .limit(limit + 1)
    )
    if state is not None:
        query = query.where(import_job.c.state == state)
    if kind is not None:
        query = query.where(import_job.c.kind == kind)
    if cursor:
        created, job_id = _decode_cursor(cursor, state, kind)
        query = query.where(
            or_(
                import_job.c.created_at < created,
                and_(
                    import_job.c.created_at == created,
                    import_job.c.id < job_id,
                ),
            )
        )
    with _queue(request).engine.connect() as db:
        rows = db.execute(query).mappings().all()
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = urlsafe_b64encode(
            json.dumps([state, kind, last["created_at"], last["id"]]).encode()
        ).decode()
    return {
        "items": [job_view(row, include_report=False) for row in rows[:limit]],
        "next_cursor": next_cursor,
    }


@router.get("/{job_id}")
def get_job(request: Request, job_id: UUID):
    with _queue(request).engine.connect() as db:
        return job_view(_get(db, str(job_id)))


@router.post("/{job_id}/cancel", status_code=202)
def cancel_job(request: Request, job_id: UUID, idempotency_key: IdempotencyKey):
    return _queue(request).change(str(job_id), "cancel", idempotency_key)


@router.post("/{job_id}/retry", status_code=202)
def retry_job(request: Request, job_id: UUID, idempotency_key: IdempotencyKey):
    return _queue(request).change(str(job_id), "retry", idempotency_key)
