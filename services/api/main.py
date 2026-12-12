import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel

from services.api.readiness import API_VERSION, Readiness, inspect_profile


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def create_app(database: Path | None) -> FastAPI:
    app = FastAPI(
        title="PRISM-AI",
        version=API_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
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
app = create_app(Path(profile) / "recruitment.sqlite3" if profile else None)
