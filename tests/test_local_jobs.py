import asyncio
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import insert, select

from services.api.db.profile import prepare_database, profile_lock
from services.api.db.schema import audit_event, import_job
from services.api.jobs import JobQueue
from services.api.main import create_app
from services.api.operations import ApiError, now_micros

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_idle_worker_does_not_request_a_sqlite_write_lock(tmp_path):
    app = create_app(prepare_database(tmp_path, CONFIG), "idle-session")
    queue = app.state.jobs
    with queue.engine.begin() as db:
        db.exec_driver_sql("UPDATE audit_event SET result_code = 'fixture'")
        assert queue.process_one() is False


def test_upgrade_preserves_jobs_and_allows_recovery(tmp_path, monkeypatch):
    database = tmp_path / "recruitment.sqlite3"
    monkeypatch.setenv("PRISM_MIGRATION_DB", str(database))
    command.upgrade(Config(CONFIG), "0001")
    from services.api.db.engine import sqlite_engine

    engine = sqlite_engine(database)
    with engine.begin() as db:
        db.exec_driver_sql(
            "INSERT INTO import_job (id, kind, idempotency_key, state, created_at) "
            "VALUES ('76a3f90f-c8a7-4589-b8b6-61cad9e40f42', 'export', 'previous', 'running', 1)"
        )
    with profile_lock(tmp_path):
        assert prepare_database(tmp_path, CONFIG) == database
    queue = JobQueue(engine)
    queue.recover()
    with engine.connect() as db:
        job = db.execute(select(import_job)).mappings().one()
        assert (job["state"], job["result_code"], job["attempt"]) == (
            "failed",
            "process_interrupted",
            0,
        )
    assert len(list((tmp_path / "recovery").glob("*.sqlite3"))) == 1
    engine.dispose()


def test_job_actions_resume_atomically_and_keep_a_cancelled_work_item_from_committing(
    tmp_path,
):
    with profile_lock(tmp_path):
        database = prepare_database(tmp_path, CONFIG)
    app = create_app(database, "job-session")
    queue = app.state.jobs
    job = queue.enqueue("export", "one-operation", {"resource_id": "local-record"})
    assert (
        queue.enqueue("export", "one-operation", {"resource_id": "local-record"})["id"]
        == job["id"]
    )
    with pytest.raises(ApiError, match="idempotency_conflict"):
        queue.enqueue("export", "one-operation", {"resource_id": "other"})

    def commit(db):
        db.execute(
            insert(audit_event).values(
                action="export",
                resource_kind="file",
                result_code="ok",
                operator="local",
                occurred_at=now_micros(),
            )
        )

    def interrupted(execution, _inputs):
        queue.change(job["id"], "cancel", "cancel-first-attempt")
        assert not execution.finish({"download_available": True}, save=commit)
        return {"download_available": True}

    queue.handlers["export"] = interrupted
    assert queue.process_one()
    with queue.engine.connect() as db:
        assert db.execute(select(audit_event)).all() == []

    def complete(execution, inputs):
        assert inputs == {"resource_id": "local-record"}
        assert execution.progress(1, 1)
        result = {"download_available": True}
        assert execution.finish(result, save=commit)
        return result

    queue.handlers["export"] = complete

    async def verify():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer job-session"},
        ) as client:
            url = f"/v1/jobs/{job['id']}"
            response = await client.get(url)
            assert response.json()["state"] == "cancelled"
            options = {"headers": {"Idempotency-Key": "retry-first-attempt"}}
            original = await client.post(f"{url}/retry", **options)
            assert original.status_code == 202 and original.json()["state"] == "queued"
            assert queue.process_one()
            assert (await client.get(url)).json()["result"] == {
                "download_available": True
            }
            assert (
                await client.post(f"{url}/retry", **options)
            ).json() == original.json()
            conflict = await client.post(f"{url}/cancel", **options)
            assert (
                conflict.status_code == 409
                and conflict.json()["code"] == "idempotency_conflict"
            )
            queue.enqueue("export", "second-job", {"resource_id": "other"})
            first = (await client.get("/v1/jobs", params={"limit": 1})).json()
            cursor = first["next_cursor"]
            second = (
                await client.get("/v1/jobs", params={"limit": 1, "cursor": cursor})
            ).json()
            assert second["items"][0]["id"] != first["items"][0]["id"]
            assert second["next_cursor"] is None
            assert (
                await client.get(
                    "/v1/jobs", params={"cursor": cursor, "state": "completed"}
                )
            ).status_code == 400

    asyncio.run(verify())
    with queue.engine.connect() as db:
        assert len(db.execute(select(audit_event)).all()) == 1
