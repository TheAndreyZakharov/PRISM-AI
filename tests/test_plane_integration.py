import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx

from services.api.db.profile import prepare_database
from services.api.integrations import plane
from services.api.integrations.http import JsonReply
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_plane_selected_task_is_private_idempotent_and_target_bound(
    tmp_path, monkeypatch, caplog
):
    app = create_app(prepare_database(tmp_path, CONFIG), "plane-session")
    now = datetime.now(UTC)
    origin = "https://api.plane.so"
    workspace = "my-team"
    project = "a1b2c3d4-e5f6-4789-9abc-def012345678"
    target = f"{origin}/{workspace}/{project}"
    external = {}
    calls = []
    remote_state = {"status": 201}

    def fake_request(url, *, query=None, headers=None, method="GET", body=None, **_):
        calls.append((url, query, headers, method, body))
        if method == "GET":
            return JsonReply(200, {"id": project, "name": "Recruiting"})
        key = body["external_id"]
        status = remote_state["status"]
        identifier = external.setdefault(key, f"REC-{len(external) + 1}")
        return JsonReply(
            status,
            {
                "id": f"00000000-0000-4000-8000-{len(external):012d}",
                "external_source": "prism-ai",
                "external_id": key,
                "identifier": identifier,
                "state": {"name": "Todo"},
            },
            retry_after="11" if status == 429 else None,
        )

    monkeypatch.setattr(plane, "request_json", fake_request)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer plane-session"},
        ) as api:

            async def send(method, path, data=None, status=200, native=True):
                headers = {"Idempotency-Key": str(uuid4())}
                if native:
                    headers |= {
                        "X-PRISM-Integration-Authorization": "Bearer synthetic-plane-token",
                        "X-PRISM-Integration-Target": target,
                    }
                response = await api.request(
                    method, "/v1/" + path, json=data, headers=headers
                )
                assert response.status_code == status, response.text
                return response

            await send(
                "PATCH",
                "settings",
                {
                    "plane_base_url": origin,
                    "plane_workspace_slug": workspace,
                    "plane_project_id": project,
                },
            )
            checked = await send("POST", "integrations/plane/check")
            assert checked.json() == {"provider": "plane", "status": "connected"}

            person = (
                await send(
                    "POST",
                    "candidates",
                    {
                        "display_name": "Private Synthetic Candidate",
                        "source": "fixture",
                    },
                    201,
                    native=False,
                )
            ).json()
            role = (
                await send(
                    "POST",
                    "vacancies",
                    {
                        "title": "Private Synthetic Vacancy",
                        "role_family": "plumbing_engineering",
                        "requirements": {
                            "criteria": [],
                            "applicable_stages": [],
                            "reason": "fixture",
                        },
                    },
                    201,
                    native=False,
                )
            ).json()
            applied = now - timedelta(days=2)
            await send(
                "PATCH",
                f"vacancies/{role['id']}",
                {"status": "open", "status_occurred_at": applied.isoformat()},
                native=False,
            )
            registration = await send(
                "POST",
                "applications",
                {
                    "candidate_id": person["id"],
                    "vacancy_id": role["id"],
                    "source": "fixture",
                    "applied_at": applied.isoformat(),
                },
                201,
                native=False,
            )
            application_id = registration.json()["id"]
            body = {
                "application_id": application_id,
                "task_kind": "interview_feedback",
                "target_date": now.date().isoformat(),
            }
            created = await send("POST", "integrations/plane/work-items", body, 201)
            remote_state["status"] = 200
            updated = await send("POST", "integrations/plane/work-items", body, 200)
            assert created.json()["identifier"] == updated.json()["identifier"]
            assert created.json()["state"] == "Todo"
            assert created.json()["url"].startswith(
                "https://app.plane.so/my-team/browse/"
            )
            payload = calls[-1][-1]
            assert payload["external_source"] == "prism-ai"
            assert payload["external_id"] == f"{application_id}:interview_feedback"
            assert payload["target_date"] == now.date().isoformat()
            assert "Private Synthetic Candidate" not in json.dumps(payload)
            assert "Private Synthetic Vacancy" not in json.dumps(payload)
            assert not {"email", "phone", "resume", "notes", "forecast"}.intersection(
                payload
            )

            links = await send(
                "GET",
                f"integrations/plane/work-items/{application_id}",
                native=False,
            )
            assert len(links.json()["items"]) == 1
            assert (
                links.json()["items"][0]["identifier"] == created.json()["identifier"]
            )

            mismatch = await api.post(
                "/v1/integrations/plane/work-items",
                json=body,
                headers={
                    "Authorization": "Bearer plane-session",
                    "X-PRISM-Integration-Authorization": "Bearer synthetic-plane-token",
                    "X-PRISM-Integration-Target": "https://wrong.example/team/project",
                },
            )
            assert mismatch.status_code == 409

            remote_state["status"] = 403
            denied = await send("POST", "integrations/plane/work-items", body, 403)
            assert denied.json()["code"] == "integration_access_denied"
            assert "synthetic-plane-token" not in denied.text

            remote_state["status"] = 429
            limited = await send("POST", "integrations/plane/work-items", body, 429)
            assert limited.json()["retry_after"] == "11"

            remote_state["status"] = 0
            unavailable = await send("POST", "integrations/plane/work-items", body, 502)
            assert unavailable.json()["code"] == "integration_unavailable"

    asyncio.run(run())
    assert "Private Synthetic Candidate" not in caplog.text
    assert "Private Synthetic Vacancy" not in caplog.text
    assert "synthetic-plane-token" not in caplog.text
