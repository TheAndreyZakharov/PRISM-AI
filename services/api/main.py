import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from services.api.access import LocalAccess, error_response
from services.api.readiness import API_VERSION, Readiness, inspect_profile


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def create_app(database: Path | None, session_token: str | None = None) -> FastAPI:
    app = FastAPI(
        title="PRISM-AI",
        version=API_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(LocalAccess, session_token=session_token)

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
