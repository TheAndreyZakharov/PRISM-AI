import os
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from threading import Event, Thread
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from services.api.access import LocalAccess, error_response
from services.api.analytics import router as analytics_router
from services.api.analytics import run_analytics_report
from services.api.applications import router as applications_router
from services.api.candidates import router as candidates_router
from services.api.costs import router as costs_router
from services.api.db.engine import sqlite_engine
from services.api.forecasts import router as forecasts_router
from services.api.forecasts import run_forecast
from services.api.importing.confirmation import publish_review
from services.api.importing.review import build_review
from services.api.importing.routes import document_router
from services.api.importing.routes import router as importing_router
from services.api.importing.storage import DocumentStorage
from services.api.integrations.connections import router as connections_router
from services.api.integrations.horilla import HorillaExport
from services.api.integrations.horilla import router as horilla_router
from services.api.integrations.market import capture_market, market_schedule
from services.api.integrations.market import router as market_router
from services.api.integrations.plane import router as plane_router
from services.api.jobs import JobHandler, JobQueue
from services.api.jobs import router as jobs_router
from services.api.matching import router as matching_router
from services.api.operations import ApiError
from services.api.outcomes import router as outcomes_router
from services.api.overview import router as overview_router
from services.api.pay_expectations import router as pay_router
from services.api.readiness import API_VERSION, Readiness, inspect_profile
from services.api.settings import router as settings_router
from services.api.storage.exports import build_export
from services.api.storage.exports import router as exports_router
from services.api.storage.maintenance import ProfileMaintenance
from services.api.storage.retention import delete_candidate_job, resume_cleanup
from services.api.storage.retention import router as retention_router
from services.api.storage.routes import router as storage_router
from services.api.tasks import router as tasks_router
from services.api.vacancies import router as vacancies_router


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def create_app(
    database: Path | None,
    session_token: str | None = None,
    *,
    job_handlers: dict[str, JobHandler] | None = None,
) -> FastAPI:
    engine = (
        sqlite_engine(database)
        if database and inspect_profile(database).status == "ready"
        else None
    )
    documents = DocumentStorage(database.parent) if database and engine else None
    maintenance = ProfileMaintenance(database.parent) if database and engine else None
    horilla = HorillaExport(database.parent) if database and engine else None
    handlers = (
        {
            "import_preview": partial(build_review, storage=documents),
            "import_commit": partial(publish_review, storage=documents),
            "market_capture": capture_market,
            "prediction": run_forecast,
            "analytics_report": run_analytics_report,
        }
        if documents
        else {}
    )
    if maintenance:
        handlers |= {
            "backup": maintenance.backup,
            "restore_validate": maintenance.restore,
            "restore_activate": maintenance.activate,
            "export": partial(build_export, profile=maintenance.profile),
            "candidate_deletion": partial(
                delete_candidate_job, profile=maintenance.profile
            ),
        }
    if horilla:
        handlers["horilla_export"] = horilla.run
    queue = JobQueue(engine, handlers | (job_handlers or {})) if engine else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if queue is None:
            yield
            return
        queue.recover()
        if maintenance:
            resume_cleanup(queue.engine, maintenance.profile)
        stopped = Event()
        worker = Thread(
            target=queue.serve,
            args=(stopped, market_schedule(queue)),
            daemon=True,
            name="prism-local-jobs",
        )
        worker.start()
        try:
            yield
        finally:
            stopped.set()
            queue.wake.set()
            worker.join(timeout=3)
            if not worker.is_alive():
                queue.engine.dispose()

    app = FastAPI(
        title="PRISM-AI",
        version=API_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.jobs = queue
    app.state.documents = documents
    app.state.maintenance = maintenance
    app.state.horilla = horilla
    app.add_middleware(LocalAccess, session_token=session_token)
    app.include_router(jobs_router)
    app.include_router(vacancies_router)
    app.include_router(candidates_router)
    app.include_router(tasks_router)
    app.include_router(applications_router)
    app.include_router(pay_router)
    app.include_router(overview_router)
    app.include_router(importing_router)
    app.include_router(document_router)
    app.include_router(matching_router)
    app.include_router(forecasts_router)
    app.include_router(costs_router)
    app.include_router(outcomes_router)
    app.include_router(analytics_router)
    app.include_router(storage_router)
    app.include_router(exports_router)
    app.include_router(settings_router)
    app.include_router(retention_router)
    app.include_router(market_router)
    app.include_router(connections_router)
    app.include_router(horilla_router)
    app.include_router(plane_router)

    @app.exception_handler(ApiError)
    async def local_error(_request: Request, error: ApiError):
        return error_response(error.status, error.code, error.message, **error.details)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_request: Request, _error: SQLAlchemyError):
        return error_response(
            503, "database_unavailable", "Хранилище недоступно. Повторите действие."
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _error: RequestValidationError):
        return error_response(422, "validation_failed", "Проверьте значения полей.")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        if error.status_code == 404:
            return error_response(404, "not_found", "Запись или операция не найдена.")
        return error_response(
            error.status_code, "request_failed", "Не удалось выполнить запрос."
        )

    @app.get("/health", response_model=Health)
    def health() -> Health:
        return Health()

    @app.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
    def ready(response: Response) -> Readiness:
        result = inspect_profile(database)
        response.headers["Cache-Control"] = "no-store"
        if result.status == "unavailable":
            response.status_code = 503
        return result

    return app


profile = os.environ.get("PRISM_PROFILE_DIR")
app = create_app(
    Path(profile) / "recruitment.sqlite3" if profile else None,
    os.environ.get("PRISM_API_SESSION"),
)
