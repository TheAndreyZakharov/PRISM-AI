import asyncio
import json
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4
from zipfile import ZipFile

import httpx

from services.api.db.profile import prepare_database
from services.api.main import create_app
from services.api.storage.activation import selected_profile
from services.api.storage.bundle import private_directory

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_storage_jobs_export_restore_selection_and_candidate_erasure(tmp_path):
    home = private_directory(tmp_path / "profiles")
    active = private_directory(home / "active")
    database = prepare_database(active, CONFIG)
    app = create_app(database, "storage-session")

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer storage-session"},
        ) as api:

            async def request(method, path, body=None, *, status=200, key=None):
                result = await api.request(
                    method,
                    "/v1/" + path,
                    json=body,
                    headers={"Idempotency-Key": key or str(uuid4())},
                )
                assert result.status_code == status, result.text
                return result.json()

            async def completed(identity):
                assert app.state.jobs.process_one()
                job = await request("GET", f"jobs/{identity}")
                assert job["state"] == "completed", job
                return job["result"]

            settings = await request(
                "PATCH", "settings", {"display_name": "Синтетический Термоцентр"}
            )
            assert settings["display_name"] == "Синтетический Термоцентр"
            person = await request(
                "POST",
                "candidates",
                {
                    "display_name": "Кандидат для удаления",
                    "email": "person@example.test",
                    "source": "fixture",
                },
                status=201,
            )
            person_id = person["id"]
            other = await request(
                "POST",
                "candidates",
                {"display_name": "Сохраняемый кандидат", "source": "fixture"},
                status=201,
            )
            selected_task = await request(
                "POST",
                "tasks",
                {"title": "Проверить инженерный образец"},
                status=201,
            )
            await request("POST", "tasks", {"title": "Другая задача"}, status=201)
            task_page = await request("GET", "tasks?q=ИНЖЕНЕРНЫЙ&sort=created_desc")
            assert [task["id"] for task in task_page["items"]] == [selected_task["id"]]
            tasks_file = await request(
                "POST",
                "exports",
                {
                    "destination": "local",
                    "format": "json",
                    "selection": {
                        "task_ids": [task["id"] for task in task_page["items"]]
                    },
                },
                status=202,
            )
            await completed(tasks_file["id"])
            saved_tasks = await api.get(f"/v1/exports/{tasks_file['id']}/download")
            with ZipFile(BytesIO(saved_tasks.content)) as archive:
                tasks = json.loads(archive.read("tasks.json"))
                assert [task["external_id"] for task in tasks] == [selected_task["id"]]
            uploaded_resume = await api.post(
                "/v1/imports",
                data={"kind": "resume"},
                files={
                    "files": (
                        "fixture.txt",
                        "Имя: Кандидат для удаления\nperson@example.test".encode(),
                        "text/plain",
                    )
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert uploaded_resume.status_code == 202, uploaded_resume.text
            import_id = uploaded_resume.json()["id"]
            await completed(import_id)
            draft = await request("GET", f"imports/{import_id}/preview")
            stored = await request(
                "POST",
                f"imports/{import_id}/confirm",
                {
                    "expected_revision": draft["revision"],
                    "selected_items": [
                        {
                            "item_id": draft["items"][0]["item_id"],
                            "existing_id": person_id,
                        }
                    ],
                },
                status=202,
            )
            document = (await completed(stored["id"]))["items"][0]["document_id"]
            (original,) = (active / "documents").iterdir()
            export = await request(
                "POST",
                "exports",
                {
                    "destination": "local",
                    "format": "json",
                    "selection": {
                        "candidate_ids": [person_id],
                        "include": ["contacts", "documents"],
                    },
                    "field_mapping": {"candidates.display_name": "name"},
                },
                status=202,
            )
            assert (await completed(export["id"]))["download_available"]
            packed = await api.get(f"/v1/exports/{export['id']}/download")
            assert packed.status_code == 200
            with ZipFile(BytesIO(packed.content)) as archive:
                selected = json.loads(archive.read("candidates.json"))
                assert selected[0]["external_id"] == person_id
                assert selected[0]["name"] == person["display_name"]
                assert (
                    archive.read(f"documents/{document}.txt") == original.read_bytes()
                )
                assert (
                    "candidates.json"
                    in json.loads(archive.read("manifest.json"))["checksums"]
                )

            phrase = token_urlsafe(24)

            async def password_handle():
                return (
                    await request(
                        "POST",
                        "storage/password-handles",
                        {"password": phrase},
                        status=201,
                    )
                )["handle"]

            body = {
                "destination_handle": str(uuid4()),
                "encryption_handle": await password_handle(),
            }
            key = str(uuid4())
            backup_job = await request(
                "POST", "storage/backups", body, status=202, key=key
            )
            assert (await completed(backup_job["id"]))["download_available"]
            assert (
                await request("POST", "storage/backups", body, status=202, key=key)
            )["id"] == backup_job["id"]
            assert phrase.encode() not in database.read_bytes()
            downloaded = await api.get(
                f"/v1/storage/backups/{backup_job['id']}/download"
            )
            assert downloaded.status_code == 200
            downloaded_copy = tmp_path / "downloaded.prism-backup"
            downloaded_copy.write_bytes(downloaded.content)
            uploaded = await api.post(
                "/v1/storage/restore-files",
                content=downloaded.content,
                headers={
                    "Content-Type": "application/octet-stream",
                    "Idempotency-Key": str(uuid4()),
                },
            )
            assert uploaded.status_code == 201, uploaded.text
            restore_job = await request(
                "POST",
                "storage/restores",
                {
                    "source_handle": uploaded.json()["source_handle"],
                    "encryption_handle": await password_handle(),
                },
                status=202,
            )
            restored = await completed(restore_job["id"])
            assert restored["restore_ready"] and selected_profile(home) is None
            activate = await request(
                "POST", f"storage/restores/{restore_job['id']}/activate", status=202
            )
            activation = await completed(activate["id"])
            assert (
                activation["restart_required"]
                and selected_profile(home) == restored["profile_id"]
            )
            assert (active / database.name).is_file()
            assert (
                home / restored["profile_id"] / "documents" / original.name
            ).read_bytes() == original.read_bytes()

            await request(
                "DELETE",
                f"candidates/{person_id}",
                {"confirmation_name": person["display_name"]},
                status=409,
            )
            await request("PATCH", f"candidates/{person_id}", {"archived": True})
            await request(
                "DELETE",
                f"candidates/{person_id}",
                {"confirmation_name": "Неверное имя"},
                status=422,
            )
            deletion = await request(
                "DELETE",
                f"candidates/{person_id}",
                {"confirmation_name": person["display_name"]},
                status=202,
            )
            assert (await completed(deletion["id"]))["file_cleanup_complete"]
            assert not original.exists()
            await request("GET", f"documents/{document}/content", status=404)
            await request("GET", f"candidates/{person_id}", status=404)
            await request("GET", f"candidates/{other['id']}")
            await request("GET", f"exports/{export['id']}/download", status=409)
            assert (
                await api.get(f"/v1/storage/backups/{backup_job['id']}/download")
            ).status_code == 200
            artifact = next((active / "maintenance" / "backups").glob("*.prism-backup"))
            backup_path = f"storage/backups/{backup_job['id']}"
            await request("DELETE", backup_path, {"confirmation": False}, status=422)
            assert artifact.is_file()
            remove_key = str(uuid4())
            for _ in range(2):
                assert await request(
                    "DELETE", backup_path, {"confirmation": True}, key=remove_key
                ) == {"removed": True}
            assert not artifact.exists()
            await request("GET", f"{backup_path}/download", status=409)
            assert (home / restored["profile_id"] / database.name).is_file()
            assert downloaded_copy.read_bytes() == downloaded.content

    asyncio.run(run())
    with app.state.jobs.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA secure_delete").scalar_one() == 1
