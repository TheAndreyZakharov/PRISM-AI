import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config

from services.api.access import JSON_LIMIT
from services.api.db.profile import prepare_database, profile_lock
from services.api.main import create_app
from services.api.readiness import inspect_profile

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_new_profile_can_be_reopened_and_keeps_records(tmp_path):
    profile = tmp_path / "profile"
    with profile_lock(profile):
        database = prepare_database(profile, CONFIG)
        assert inspect_profile(database).status == "ready"
        with pytest.raises(RuntimeError, match="already open"):
            with profile_lock(profile):
                pytest.fail("Profile was acquired twice")
        with closing(sqlite3.connect(database)) as db, db:
            db.execute(
                "INSERT INTO audit_event (id, action, resource_kind, result_code, operator, occurred_at) "
                "VALUES ('entry', 'startup', 'profile', 'ok', 'local', 0)"
            )

    with profile_lock(profile):
        assert prepare_database(profile, CONFIG) == database
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT id FROM audit_event").fetchall() == [("entry",)]


def test_failed_migration_preserves_existing_profile_and_recovery_copy(tmp_path):
    with profile_lock(tmp_path):
        database = prepare_database(tmp_path, CONFIG)
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE alembic_version SET version_num = 'future'")
        with pytest.raises(RuntimeError, match="migration failed"):
            prepare_database(tmp_path, CONFIG)
        (backup,) = (tmp_path / "recovery").glob("*.sqlite3")
        for copy in (database, backup):
            with closing(sqlite3.connect(copy)) as db:
                assert db.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchall() == [("future",)]


def test_interrupted_upgrade_keeps_original_and_can_be_repeated(tmp_path, monkeypatch):
    database = tmp_path / "recruitment.sqlite3"
    config = Config(CONFIG)
    config.attributes["profile_database"] = str(database)
    upgrade = command.upgrade
    upgrade(config, "0007")
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(
            "INSERT INTO candidate (id, display_name, source, created_at) "
            "VALUES ('fixture', 'Synthetic original', 'fixture', 1)"
        )
    original = database.read_bytes()

    def interrupted(migration, target):
        upgrade(migration, target)
        staged = migration.attributes["profile_database"]
        assert staged != str(database)
        with closing(sqlite3.connect(staged)) as db, db:
            db.execute("DELETE FROM candidate")
        raise RuntimeError(
            "Injected interruption after a temporary database was changed."
        )

    with profile_lock(tmp_path):
        with monkeypatch.context() as patch:
            patch.setattr(command, "upgrade", interrupted)
            with pytest.raises(RuntimeError, match="migration failed"):
                prepare_database(tmp_path, CONFIG)
        assert database.read_bytes() == original
        assert len(list((tmp_path / "recovery").glob("*.sqlite3"))) == 1
        assert prepare_database(tmp_path, CONFIG) == database
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT display_name FROM candidate").fetchall() == [
            ("Synthetic original",)
        ]
    assert inspect_profile(database).status == "ready"


def test_local_session_origin_and_body_limits():
    app = create_app(None, "session-fixture")

    @app.post("/v1/test")
    async def echo(body: dict):
        return body

    async def verify():
        credentials = {"Authorization": "Bearer session-fixture"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            assert (await client.get("/ready")).status_code == 503
            assert (await client.post("/v1/test", json={})).json()[
                "code"
            ] == "session_required"
            assert (
                await client.post("/v1/test", headers=credentials, json={"ok": True})
            ).json() == {"ok": True}
            assert (
                await client.post(
                    "/v1/test",
                    headers={**credentials, "Origin": "https://example.test"},
                    json={},
                )
            ).status_code == 403

            async def large_body():
                yield b"x" * JSON_LIMIT
                yield b"x"

            response = await client.post(
                "/v1/test", headers=credentials, content=large_body()
            )
            assert response.status_code == 413
            assert response.json()["code"] == "upload_too_large"

    asyncio.run(verify())
