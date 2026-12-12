import asyncio
import json
import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from secrets import randbelow, token_urlsafe
from uuid import uuid4

import httpx
import pymupdf

from services.api.db.profile import prepare_database
from services.api.integrations import horilla_provider
from services.api.integrations.http import JsonReply, request_json
from services.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:18580"


class SyntheticHorilla:
    def __init__(self):
        self.roles = {}
        self.people = {}
        self.stages = {}
        self.candidate_writes = 0

    def __call__(self, url, *, method, query, body, headers):
        assert url.startswith(ORIGIN + "/api/v1")
        assert headers["Authorization"].startswith("Bearer ")
        path = url.removeprefix(ORIGIN + "/api/v1")
        number = re.search(r"/([0-9]+)/", path)
        identity = int(number[1]) if number else None
        if path == "/base/companies/":
            return JsonReply(200, {"results": [{"id": 1, "company": "Fixture"}]})
        if path == "/base/job-positions/":
            return JsonReply(200, {"results": [{"id": 1, "job_position": "Fixture"}]})
        if path == "/recruitment/recruitment/" and method == "GET":
            return JsonReply(200, {"results": list(self.roles.values())})
        if path == "/recruitment/recruitment/" and method == "POST":
            assert body["is_published"] is False and body["start_date"]
            self.roles[1] = body | {
                "id": 1,
                "company_id": {"id": 1},
                "job_position_id": {"id": 1},
            }
            self.stages[1] = [{"id": 2, "stage_type": "applied"}]
            return JsonReply(500, None)
        if path.endswith("/stage/") and method == "GET":
            return JsonReply(200, {"results": self.stages[identity]})
        if path == "/recruitment/stage/" and method == "POST":
            stage = {"id": 7, "stage_type": body["stage_type"]}
            self.stages[body["recruitment_id_write"]].append(stage)
            return JsonReply(201, stage)
        if path.endswith("/candidate/") and method == "GET":
            return JsonReply(200, {"results": list(self.people.values())})
        if path == "/recruitment/candidate/" and method == "POST":
            assert "multipart/form-data" in headers["Content-Type"]
            assert b"\r\n%PDF-" in body
            assert b'form-data; name="gender"\r\n\r\n\r\n' in body
            filename = re.search(rb'filename="(prism-[a-f0-9-]+)\.pdf"', body)[
                1
            ].decode()
            email = re.search(rb'name="email"\r\n\r\n([^\r]+)', body)[1].decode()
            self.people[2] = {
                "id": 2,
                "name": "Synthetic Applicant",
                "email": email,
                "resume": f"/media/recruitment/candidate/{filename}-01234567.pdf",
                "recruitment_id": {"id": 1},
                "stage_id": {"id": 2},
            }
            self.candidate_writes += 1
            return JsonReply(500, None)
        if path.startswith("/recruitment/recruitment/"):
            return JsonReply(200, self.roles[identity])
        if path.startswith("/recruitment/candidate/"):
            row = self.people[identity]
            if method == "PUT":
                row["stage_id"] = {"id": body["stage_id_write"]}
            return JsonReply(200, row)
        raise AssertionError(path)


def test_horilla_preview_file_fallback_retry_and_remote_mapping(tmp_path, monkeypatch):
    live = os.environ.get("PRISM_HORILLA_LIVE") == "1"
    synthetic = None
    if live:
        login = json.loads(
            (ROOT / ".local/integrations/horilla/synthetic-login.json").read_text()
        )
        reply = request_json(ORIGIN + "/api/v1/auth/login/", method="POST", body=login)
        assert reply.status == 200, reply.status
        token = reply.data["access"]
    else:
        token = token_urlsafe(24)
        synthetic = SyntheticHorilla()
        monkeypatch.setattr(horilla_provider, "request_json", synthetic)

    application = create_app(
        prepare_database(tmp_path, ROOT / "alembic.ini"), "horilla-local-session"
    )
    stamp = uuid4().hex[:12]
    start_date = (date(2030, 1, 1) + timedelta(days=randbelow(4_000))).isoformat()
    now = datetime.now(UTC)
    with pymupdf.open() as resume:
        resume.new_page().insert_text(
            (72, 72), f"Name: Synthetic Applicant\nfixture-{stamp}@example.test"
        )
        original = resume.tobytes()

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer horilla-local-session"},
        ) as api:
            native = {
                "X-PRISM-Integration-Authorization": f"Bearer {token}",
                "X-PRISM-Integration-Target": ORIGIN,
            }

            async def send(
                method, path, body=None, status=200, native_headers=None, key=None
            ):
                response = await api.request(
                    method,
                    f"/v1/{path}",
                    json=body,
                    headers={
                        "Idempotency-Key": key or str(uuid4()),
                        **(native_headers or {}),
                    },
                )
                assert response.status_code == status, response.text
                return response.json()

            async def finished(job):
                assert application.state.jobs.process_one()
                result = await send("GET", f"jobs/{job['id']}")
                assert result["state"] == "completed", result
                return result["result"]

            await send("PATCH", "settings", {"horilla_base_url": ORIGIN})
            if live:
                assert (
                    await send(
                        "POST", "integrations/horilla/check", native_headers=native
                    )
                )["status"] == "connected"
            directory = await send(
                "POST", "integrations/horilla/directory", native_headers=native
            )
            company_id = directory["companies"][0]["id"]
            job_position_id = directory["positions"][0]["id"]
            role = await send(
                "POST",
                "vacancies",
                {
                    "title": f"Water systems {stamp}",
                    "role_family": "fixture",
                    "description": "Synthetic procurement description",
                    "requirements": {
                        "criteria": [],
                        "applicable_stages": ["interview"],
                        "reason": "fixture",
                    },
                },
                201,
            )
            await send(
                "PATCH",
                f"vacancies/{role['id']}",
                {
                    "status": "open",
                    "status_occurred_at": (now - timedelta(days=2)).isoformat(),
                },
            )
            person = await send(
                "POST",
                "candidates",
                {
                    "display_name": "Synthetic Applicant",
                    "source": "fixture",
                    "email": f"fixture-{stamp}@example.test",
                },
                201,
            )
            uploaded = await api.post(
                "/v1/imports",
                data={"kind": "resume"},
                files={
                    "files": ("synthetic.pdf", original, "application/pdf"),
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert uploaded.status_code == 202, uploaded.text
            review_id = uploaded.json()["id"]
            await finished(uploaded.json())
            review = await send("GET", f"imports/{review_id}/preview")
            document = await finished(
                await send(
                    "POST",
                    f"imports/{review_id}/confirm",
                    {
                        "expected_revision": review["revision"],
                        "selected_items": [
                            {
                                "item_id": review["items"][0]["item_id"],
                                "existing_id": person["id"],
                            }
                        ],
                    },
                    202,
                )
            )
            assert document["items"][0]["document_id"]
            app = await send(
                "POST",
                "applications",
                {
                    "candidate_id": person["id"],
                    "vacancy_id": role["id"],
                    "source": "fixture",
                    "applied_at": (now - timedelta(days=1)).isoformat(),
                },
                201,
            )
            selection = {"application_ids": [app["id"]], "include": ["notes", "events"]}
            payload = {
                "selection": selection,
                "company_id": company_id,
                "job_position_id": job_position_id,
                "start_date": start_date,
                "send_candidate_contacts": True,
                "send_pdf": False,
            }
            base = "integrations/horilla"
            preview = await send("POST", f"{base}/preview", payload)
            assert preview["applications"][0]["email"] == person["email"]
            assert preview["applications"][0]["pdf"] is None
            assert "procurement" not in preview["vacancies"][0]["description"]
            assert preview["vacancies"][0]["external_id"] == role["id"]
            await send(
                "POST",
                f"{base}/exports",
                payload | {"preview_digest": preview["digest"]},
                401,
            )
            no_pdf = await finished(
                await send(
                    "POST",
                    f"{base}/exports",
                    payload | {"preview_digest": preview["digest"]},
                    202,
                    native,
                )
            )
            assert no_pdf["succeeded"] == 1, no_pdf
            assert no_pdf["records"][1]["code"] == "pdf_consent_required"

            payload["send_pdf"] = True
            preview = await send("POST", f"{base}/preview", payload)
            assert preview["applications"][0]["pdf"]["name"] == "synthetic.pdf"
            confirm = payload | {"preview_digest": preview["digest"]}
            key = str(uuid4())
            first_job = await send("POST", f"{base}/exports", confirm, 202, native, key)
            assert (await send("POST", f"{base}/exports", confirm, 202, native, key))[
                "id"
            ] == first_job["id"]
            first = await finished(first_job)
            assert first["succeeded"] == 2 and first["failed"] == 0, first
            first_remote = first["records"][1]["remote_id"]
            if live:
                remote = request_json(
                    f"{ORIGIN}/api/v1/recruitment/candidate/{first_remote}/",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert remote.status == 200
                assert remote.data["gender"] is None
            await send(
                "POST",
                f"applications/{app['id']}/events",
                {
                    "expected_revision": 1,
                    "action": "transition",
                    "to_stage": "interview",
                    "occurred_at": now.isoformat(),
                    "reason": "fixture",
                },
                201,
            )
            await send("POST", f"{base}/exports", confirm, 409, native)
            preview = await send("POST", f"{base}/preview", payload)
            retried = await finished(
                await send(
                    "POST",
                    f"{base}/exports",
                    payload | {"preview_digest": preview["digest"]},
                    202,
                    native,
                )
            )
            assert retried["records"][1]["remote_id"] == first_remote, retried
            if synthetic:
                assert synthetic.candidate_writes == 1
                assert synthetic.people[2]["stage_id"] == {"id": 7}
            else:
                remote = request_json(
                    f"{ORIGIN}/api/v1/recruitment/candidate/{first_remote}/",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert remote.data["stage_id"]["stage_type"] == "interview"
            await send("PATCH", "settings", {"horilla_base_url": None})
            fallback = await finished(
                await send(
                    "POST",
                    "exports",
                    {
                        "destination": "local",
                        "format": "csv",
                        "selection": selection,
                    },
                    202,
                )
            )
            assert fallback["download_available"]

    asyncio.run(run())
    assert not any(
        token.encode() in entry.read_bytes() for entry in tmp_path.glob("*.sqlite3*")
    )
