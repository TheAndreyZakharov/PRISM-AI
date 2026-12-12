import asyncio
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import httpx

from services.api.db.profile import prepare_database
from services.api.integrations import connections
from services.api.integrations.http import JsonReply
from services.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_service_diagnostics_are_explicit_bound_and_do_not_persist_credentials(
    tmp_path, monkeypatch
):
    database = prepare_database(tmp_path, ROOT / "alembic.ini")
    app = create_app(database, "integration-test-session")
    fake_token = token_urlsafe(24)
    calls = []

    def request(url, **kwargs):
        calls.append((url, kwargs))
        assert kwargs["headers"]["Authorization"] == f"Bearer {fake_token}"
        if "cloudflare" in url:
            return JsonReply(200, {"choices": [{"message": {"content": "OK"}}]})
        return JsonReply(200, {"results": []})

    monkeypatch.setattr(connections, "request_json", request)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer integration-test-session"},
        ) as api:
            invalid = await api.patch(
                "/v1/settings",
                json={"horilla_base_url": "http://example.test:18580"},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert invalid.status_code == 422
            saved = await api.patch(
                "/v1/settings",
                json={
                    "horilla_base_url": "http://127.0.0.1:18580/",
                    "cloudflare_account_id": "fixture_account",
                    "cloudflare_gateway_id": "fixture_gateway",
                    "cloudflare_enabled": True,
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert saved.status_code == 200
            assert saved.json()["horilla_base_url"] == "http://127.0.0.1:18580"
            assert not calls
            cloud = "/v1/integrations/cloudflare/check"
            assert (await api.post(cloud)).status_code == 401
            native = {"X-PRISM-Integration-Authorization": f"Bearer {fake_token}"}
            assert (
                await api.post(
                    cloud,
                    headers=native
                    | {
                        "X-PRISM-Integration-Target": "fixture_account/wrong",
                    },
                )
            ).status_code == 409
            assert not calls
            result = await api.post(
                cloud,
                headers=native
                | {
                    "X-PRISM-Integration-Target": "fixture_account/fixture_gateway",
                },
            )
            assert result.json() == {"provider": "cloudflare", "status": "connected"}
            url, sent = calls.pop()
            assert (
                url
                == "https://api.cloudflare.com/client/v4/accounts/fixture_account/ai/v1/chat/completions"
            )
            assert sent["headers"]["cf-aig-collect-log"] == "false"
            assert sent["headers"]["cf-aig-collect-log-payload"] == "false"
            assert sent["headers"]["cf-aig-skip-cache"] == "true"
            assert (
                sent["body"]["messages"][0]["content"]
                == "Reply with OK for this synthetic connection test."
            )
            horilla = "/v1/integrations/horilla/check"
            response = await api.post(
                horilla,
                headers=native
                | {
                    "X-PRISM-Integration-Target": "http://127.0.0.1:18580",
                },
            )
            assert response.json() == {"provider": "horilla", "status": "connected"}
            assert calls.pop()[0] == "http://127.0.0.1:18580/api/v1/base/companies/"
            assert fake_token not in response.text
            assert fake_token not in (await api.get("/v1/settings")).text

    asyncio.run(run())
    assert all(
        fake_token.encode() not in file.read_bytes()
        for file in tmp_path.glob("*.sqlite3*")
    )
