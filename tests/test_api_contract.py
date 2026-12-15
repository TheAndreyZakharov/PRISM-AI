import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest
import yaml
from alembic import command
from alembic.config import Config
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from services.api.db.engine import sqlite_engine
from services.api.main import create_app
from services.api.readiness import DATABASE_REVISION, FEATURE_SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "packages/contracts"
CONTRACT = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text())
EXAMPLES = yaml.safe_load((CONTRACTS / "examples.yaml").read_text())
CONTRACT_URI = "urn:prism-ai:local-api"
REGISTRY = Registry().with_resource(
    CONTRACT_URI, Resource.from_contents(CONTRACT, default_specification=DRAFT202012)
)
METHODS = {"get", "post", "patch", "delete"}


def operation_path(path: str, method: str) -> str:
    return f"paths/{path.replace('~', '~0').replace('/', '~1')}/{method}"


def validate(instance: object, pointer: str) -> None:
    validator = Draft202012Validator(
        {"$ref": f"{CONTRACT_URI}#/{pointer}"},
        registry=REGISTRY,
        format_checker=FormatChecker(),
    )
    validator.validate(instance)


@pytest.mark.parametrize(
    "example",
    EXAMPLES,
    ids=[f"{x['method']}-{x['path']}-{x['status']}" for x in EXAMPLES],
)
def test_contract_example(example) -> None:
    lookup = operation_path(example["path"], example["method"])
    if "request" in example:
        media = example.get("media", "application/json").replace("/", "~1")
        validate(example["request"], f"{lookup}/requestBody/content/{media}/schema")
    # JSON Schema follows schema references. Resolve OpenAPI response objects separately.
    operation = CONTRACT["paths"][example["path"]][example["method"]]
    reply = operation["responses"][example["status"]]
    response_pointer = reply.get("$ref", f"#/{lookup}/responses/{example['status']}")[
        2:
    ]
    validate(
        example["response"], f"{response_pointer}/content/application~1json/schema"
    )


def test_mutations_and_security_are_declared() -> None:
    ids = set()
    posts_without_idempotency_header = {
        "/v1/analytics",
        "/v1/integrations/cloudflare/check",
        "/v1/integrations/horilla/check",
        "/v1/integrations/horilla/directory",
        "/v1/integrations/horilla/preview",
        "/v1/integrations/plane/check",
        # Plane's upstream upsert key and local (application, task kind) unique
        # constraint make this create-or-update operation idempotent by design.
        "/v1/integrations/plane/work-items",
    }
    assert CONTRACT["security"] == [{"LocalSession": []}]
    for path, item in CONTRACT["paths"].items():
        for verb in item.keys() & METHODS:
            operation = item[verb]
            assert operation["operationId"] not in ids
            ids.add(operation["operationId"])
            if path in {"/health", "/ready"}:
                assert operation["security"] == []
            else:
                assert "security" not in operation
                assert "default" in operation["responses"]
            if (
                verb in {"post", "patch", "delete"}
                and path not in posts_without_idempotency_header
            ):
                assert {"$ref": "#/components/parameters/IdempotencyKey"} in operation[
                    "parameters"
                ]


def test_native_commands_have_main_window_permissions() -> None:
    desktop = ROOT / "apps/desktop/src-tauri"
    invoke_handler = re.search(
        r"generate_handler!\[([^]]+)\]", (desktop / "src/desktop.rs").read_text()
    )
    manifest = re.search(
        r"\.commands\(&\[([^]]+)\]", (desktop / "build.rs").read_text()
    )
    assert invoke_handler and manifest
    commands = {
        command.strip().rsplit("::", 1)[-1]
        for command in invoke_handler[1].split(",")
        if command.strip()
    }
    assert commands == set(re.findall(r'"(\w+)"', manifest[1]))
    capability = json.loads((desktop / "capabilities/default.json").read_text())
    assert capability["windows"] == ["main"]
    assert "remote" not in capability
    assert {f"allow-{command.replace('_', '-')}" for command in commands} <= set(
        capability["permissions"]
    )


def fetch(database: Path | None, path: str) -> httpx.Response:
    async def request() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(database)),
            base_url="http://127.0.0.1",
        ) as client:
            return await client.get(path)

    result = asyncio.run(request())
    validate(
        result.json(),
        f"{operation_path(path, 'get')}/responses/{result.status_code}/content/application~1json/schema",
    )
    return result


def test_readiness_before_migration_and_incompatible_database(tmp_path) -> None:
    absent = tmp_path / "absent.sqlite3"
    assert fetch(None, "/ready").json()["problem"] == "profile_missing"
    assert fetch(absent, "/ready").json()["problem"] == "database_missing"
    assert not absent.exists()
    absent.write_bytes(b"invalid sqlite")
    response = fetch(absent, "/ready")
    assert response.status_code == 503
    assert response.json()["problem"] == "database_unreadable"

    database = tmp_path / "old.sqlite3"
    engine = sqlite_engine(database)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32))"
            )
            connection.exec_driver_sql("INSERT INTO alembic_version VALUES ('old')")
    finally:
        engine.dispose()
    response = fetch(database, "/ready")
    assert response.status_code == 503
    assert response.json()["database_revision"] == "old"
    assert response.json()["problem"] == "database_revision_mismatch"


def test_readiness_with_migrated_profile_and_model_metadata(
    tmp_path, monkeypatch
) -> None:
    database = tmp_path / "current.sqlite3"
    monkeypatch.setenv("PRISM_MIGRATION_DB", str(database))
    command.upgrade(Config(ROOT / "alembic.ini"), "head")
    assert fetch(database, "/health").json() == {"status": "ok"}
    reply = fetch(database, "/ready")
    assert reply.status_code == 200
    assert reply.headers["cache-control"] == "no-store"
    assert reply.json() == {
        "status": "ready",
        "api_version": CONTRACT["info"]["version"],
        "expected_database_revision": DATABASE_REVISION,
        "database_revision": DATABASE_REVISION,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "model_status": "not_installed",
        "model_feature_schema_version": None,
        "problem": None,
    }

    engine = sqlite_engine(database)
    try:
        for index, version in enumerate(("old", FEATURE_SCHEMA_VERSION), start=1):
            with engine.begin() as connection:
                connection.exec_driver_sql(
                    "INSERT INTO model_artifact "
                    "(id, name, version, feature_schema_version, data_version, manifest_sha256, manifest_key, registered_at) "
                    "VALUES (?, 'test', ?, ?, 'synthetic-v1', ?, 'manifest.json', ?)",
                    (str(index), str(index), version, "a" * 64, index),
                )
            readiness = fetch(database, "/ready")
            assert readiness.status_code == 200
            assert readiness.json()["model_feature_schema_version"] == version
            assert readiness.json()["model_status"] == (
                "unverified" if version == FEATURE_SCHEMA_VERSION else "incompatible"
            )
    finally:
        engine.dispose()
