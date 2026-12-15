import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ml.features.stages import stage_contract

API_VERSION = "1.0.0"
DATABASE_REVISION = "0010"
FEATURE_SCHEMA_VERSION = "features-v1"

ReadinessProblem = Literal[
    "profile_missing",
    "database_missing",
    "database_unreadable",
    "database_revision_mismatch",
]


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    api_version: Literal["1.0.0"] = API_VERSION
    expected_database_revision: str = DATABASE_REVISION
    database_revision: str | None = None
    feature_schema_version: str = FEATURE_SCHEMA_VERSION
    model_status: Literal[
        "not_installed", "unverified", "compatible", "incompatible"
    ] = "not_installed"
    model_feature_schema_version: str | None = None
    problem: ReadinessProblem | None = None


def inspect_profile(database: Path | None) -> Readiness:
    if database is None:
        return Readiness(status="unavailable", problem="profile_missing")
    if not database.is_file():
        return Readiness(status="unavailable", problem="database_missing")

    revision: str | None = None
    try:
        with closing(
            sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
        ) as db:
            version_table = db.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'alembic_version'"
            ).fetchone()
            revisions = (
                db.execute("SELECT version_num FROM alembic_version").fetchall()
                if version_table
                else []
            )
            if len(revisions) == 1:
                revision = revisions[0][0]
            if revision != DATABASE_REVISION:
                return Readiness(
                    status="unavailable",
                    database_revision=revision,
                    problem="database_revision_mismatch",
                )
            artifact = db.execute(
                "SELECT feature_schema_version FROM model_artifact ORDER BY registered_at DESC, id DESC LIMIT 1"
            ).fetchone()
    except sqlite3.Error:
        return Readiness(
            status="unavailable",
            database_revision=revision,
            problem="database_unreadable",
        )

    if artifact is None:
        return Readiness(status="ready", database_revision=revision)
    model_version = artifact[0]
    model_status = (
        "unverified"
        if model_version in {FEATURE_SCHEMA_VERSION, stage_contract()["version"]}
        else "incompatible"
    )
    return Readiness(
        status="ready",
        database_revision=revision,
        model_status=model_status,
        model_feature_schema_version=model_version,
    )
