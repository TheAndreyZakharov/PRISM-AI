import asyncio
from pathlib import Path
from stat import S_IMODE
from uuid import uuid4

import httpx

from services.api.db.profile import prepare_database
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_local_import_preview_and_confirmation_are_reviewed_private_and_repeatable(
    tmp_path,
):
    database = prepare_database(tmp_path, CONFIG)
    app = create_app(database, "import-session")

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer import-session"},
        ) as api:

            async def upload(files, kind="resume", key=None, **form):
                result = await api.post(
                    "/v1/imports",
                    data={"kind": kind} | form,
                    files=files,
                    headers={"Idempotency-Key": key or str(uuid4())},
                )
                assert result.status_code == 202, result.text
                return result.json()["id"]

            async def get(path):
                result = await api.get("/v1/" + path)
                assert result.status_code == 200, result.text
                return result.json()

            async def preview(job):
                assert app.state.jobs.process_one()
                return await get(f"imports/{job}/preview")

            async def confirm(job, revision, items, key=None):
                result = await api.post(
                    f"/v1/imports/{job}/confirm",
                    json={"expected_revision": revision, "selected_items": items},
                    headers={"Idempotency-Key": key or str(uuid4())},
                )
                assert result.status_code == 202, result.text
                return result.json()["id"]

            resume = (
                "Имя: Иван Тестов\n"
                "ivan@example.test\n+7 (921) 555-01-12\n"
                "Навыки: AutoCAD\nВозраст: 42\n"
            ).encode()
            uploaded = [
                ("files", ("../../../candidate.txt", resume, "text/plain")),
                ("files", ("broken.pdf", b"invalid pdf", "application/pdf")),
            ]
            key = str(uuid4())
            job = await upload(uploaded, key=key)
            assert await upload(uploaded, key=key) == job
            before = await get("candidates")
            assert before["items"] == []
            draft = await preview(job)
            good, bad = draft["items"]
            assert good["source_name"] == "candidate.txt"
            assert good["fields"]["display_name"] == "Иван Тестов"
            assert good["fields"]["skills"] == "AutoCAD"
            assert "42" not in str(good["fields"])
            assert bad["issues"][0]["code"] == "invalid_pdf"
            assert not (tmp_path / "import-drafts" / job / "1").exists()
            assert not (tmp_path / "documents").exists()
            listing = await get(f"jobs/{job}")
            assert listing["result"] == {"item_count": 2, "error_count": 1}

            choice = {
                "item_id": good["item_id"],
                "corrected_fields": {"display_name": "Иван Примеров"},
            }
            confirm_key = str(uuid4())
            save = await confirm(job, draft["revision"], [choice], confirm_key)
            assert app.state.jobs.process_one()
            receipt = await get(f"jobs/{save}")
            assert receipt["state"] == "completed", receipt
            saved = receipt["result"]["items"][0]
            assert saved["action"] == "create", saved
            assert await confirm(job, draft["revision"], [choice], confirm_key) == save
            assert (await get(f"candidates/{saved['record_id']}"))[
                "display_name"
            ] == "Иван Примеров"
            assert not (tmp_path / "import-drafts" / job / "0").exists()
            (original,) = (tmp_path / "documents").iterdir()
            assert original.read_bytes() == resume
            assert original.name != "candidate.txt"
            assert S_IMODE(original.stat().st_mode) == 0o600
            stored = await api.get(f"/v1/documents/{saved['document_id']}/content")
            assert stored.status_code == 200 and stored.content == resume
            checked = await get(
                f"candidates/{saved['record_id']}/documents/{saved['document_id']}"
            )
            assert checked["fields"]["display_name"] == "Иван Примеров"

            repeated = await upload(uploaded[:1])
            (duplicate,) = (await preview(repeated))["items"]
            assert duplicate["matches"][0]["reason"] == "sha256"
            selected = {
                "item_id": duplicate["item_id"],
                "existing_id": saved["record_id"],
            }
            repeat_save = await confirm(repeated, 1, [selected])
            assert app.state.jobs.process_one()
            assert (await get(f"jobs/{repeat_save}"))["result"]["items"][0][
                "action"
            ] == "skip"
            assert len((await get("candidates"))["items"]) == 1
            assert len(list((tmp_path / "documents").iterdir())) == 1

            data = "Код;Название;Профиль;Требования\nrole-a;Инженер;ВК;AutoCAD\n"
            for iteration, expected in enumerate(("create", "skip", "update")):
                if iteration == 2:
                    data = data.replace("AutoCAD", "Revit")
                table = await upload(
                    [("files", ("roles.csv", data.encode(), "text/csv"))],
                    "vacancy_table",
                )
                (table_row,) = (await preview(table))["items"]
                assert table_row["fields"]["external_id"] == "role-a"
                assert table_row["action"] == expected
                commit = await confirm(table, 1, [{"item_id": table_row["item_id"]}])
                assert app.state.jobs.process_one()
                vacancy = (await get(f"jobs/{commit}"))["result"]["items"][0]
                assert vacancy["action"] == expected, vacancy
            roles = (await get("vacancies"))["items"]
            assert len(roles) == 1 and roles[0]["requirements_version"] == 2
            role_id = roles[0]["id"]
            opened = await api.patch(
                f"/v1/vacancies/{role_id}",
                json={"status": "open"},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert opened.status_code == 200, opened.text

            attached = await upload(uploaded[:1], vacancy_id=role_id)
            (attach_row,) = (await preview(attached))["items"]
            wrong_choice = await confirm(
                attached, 1, [{"item_id": attach_row["item_id"]}]
            )
            assert app.state.jobs.process_one()
            failed = (await get(f"jobs/{wrong_choice}"))["result"]["items"][0]
            assert failed["error"]["code"] == "candidate_match_required"
            assert (await get("applications"))["items"] == []
            fixed = await confirm(
                attached,
                2,
                [
                    {
                        "item_id": attach_row["item_id"],
                        "existing_id": saved["record_id"],
                    }
                ],
            )
            assert app.state.jobs.process_one()
            linked = (await get(f"jobs/{fixed}"))["result"]["items"][0]
            assert linked["action"] == "update", linked
            applications = (await get("applications"))["items"]
            assert applications[0]["id"] == linked["application_id"]
            assert applications[0]["requirements_version"] == 2
            assert len(applications) == 1

            retained = await upload(uploaded[:1])
            retained_draft = await preview(retained)
            discarded = await api.request(
                "DELETE",
                f"/v1/imports/{retained}/preview",
                json={"expected_revision": retained_draft["revision"]},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert discarded.status_code == 200, discarded.text
            assert (await get(f"imports/{retained}/preview"))["items"] == []
            assert not (tmp_path / "import-drafts" / retained / "0").exists()

    asyncio.run(run())
