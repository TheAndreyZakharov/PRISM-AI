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
GEMMA = "@cf/google/gemma-4-26b-a4b-it"
LLAMA = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


def test_service_diagnostics_are_explicit_bound_and_do_not_persist_credentials(
    tmp_path, monkeypatch
):
    database = prepare_database(tmp_path, ROOT / "alembic.ini")
    app = create_app(database, "integration-test-session")
    fake_token = token_urlsafe(24)
    calls = []
    probe_content = '{"status":"ok"}'
    cache_status = "MISS"
    cloud_status = 200

    def request(url, **kwargs):
        calls.append((url, kwargs))
        assert kwargs["headers"]["Authorization"] == f"Bearer {fake_token}"
        if "cloudflare" in url:
            return JsonReply(
                cloud_status,
                {"choices": [{"message": {"content": probe_content}}]},
                cache_status=cache_status,
            )
        return JsonReply(200, {"results": []})

    monkeypatch.setattr(connections, "request_json", request)

    async def run():
        nonlocal probe_content, cache_status, cloud_status
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer integration-test-session"},
        ) as api:
            assert (await api.get("/v1/settings")).json()["cloudflare_model"] == GEMMA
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
                    "cloudflare_enabled": False,
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert saved.status_code == 200
            assert saved.json()["horilla_base_url"] == "http://127.0.0.1:18580"
            assert saved.json()["cloudflare_model"] == GEMMA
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
            cloud_headers = native | {
                "X-PRISM-Integration-Target": "fixture_account/fixture_gateway"
            }
            result = await api.post(cloud, headers=cloud_headers)
            assert result.json() == {
                "provider": "cloudflare",
                "status": "connected",
                "model": GEMMA,
            }
            assert (await api.get("/v1/settings")).json()["cloudflare_enabled"] is False
            url, sent = calls.pop()
            assert (
                url
                == "https://api.cloudflare.com/client/v4/accounts/fixture_account/ai/v1/chat/completions"
            )
            assert sent["headers"]["cf-aig-collect-log"] == "false"
            assert sent["headers"]["cf-aig-collect-log-payload"] == "false"
            assert sent["headers"]["cf-aig-skip-cache"] == "true"
            assert sent["body"]["response_format"] == {"type": "json_object"}
            assert sent["body"]["stream"] is False
            assert sent["body"]["model"] == GEMMA
            assert sent["body"]["chat_template_kwargs"] == {"enable_thinking": False}
            assert sent["body"]["max_completion_tokens"] == 64
            assert sent["body"]["messages"] == [
                {
                    "role": "user",
                    "content": 'Return exactly {"status":"ok"} for this synthetic connection test.',
                }
            ]
            invalid_model = await api.patch(
                "/v1/settings",
                json={"cloudflare_model": "@cf/example/unknown"},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert invalid_model.status_code == 422
            assert not calls

            selected = await api.patch(
                "/v1/settings",
                json={"cloudflare_model": LLAMA},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert selected.json()["cloudflare_model"] == LLAMA
            assert (await api.get("/v1/settings")).json()["cloudflare_model"] == LLAMA
            result = await api.post(cloud, headers=cloud_headers)
            assert result.json()["model"] == LLAMA
            alternative_request = calls.pop()[1]["body"]
            assert alternative_request["model"] == LLAMA
            assert "chat_template_kwargs" not in alternative_request

            reset = await api.patch(
                "/v1/settings",
                json={"cloudflare_model": None},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert reset.json()["cloudflare_model"] == GEMMA
            for invalid_content in ("OK", '{"status":"ok","unexpected":true}'):
                probe_content = invalid_content
                refused = await api.post(cloud, headers=cloud_headers)
                assert refused.status_code == 502
                assert refused.json()["code"] == "integration_invalid_response"
            probe_content = '{"status":"ok"}'
            cache_status = "HIT"
            cached = await api.post(cloud, headers=cloud_headers)
            assert (
                cached.status_code == 502
                and cached.json()["code"] == "integration_cache_hit"
            )
            cloud_status = 429
            throttled = await api.post(cloud, headers=cloud_headers)
            assert (
                throttled.status_code == 429
                and throttled.json()["code"] == "integration_rate_limit"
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
