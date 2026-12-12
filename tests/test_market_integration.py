import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx

from services.api.db.profile import prepare_database
from services.api.integrations import market
from services.api.integrations.http import JsonReply
from services.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_market_pagination_cached_failure_comparison_and_review(tmp_path, monkeypatch):
    fixture = json.loads(
        (ROOT / "tests/fixtures/integrations/hh_public.json").read_text()
    )
    app = create_app(prepare_database(tmp_path, ROOT / "alembic.ini"), "market-session")
    calls = []
    failure = None

    def public_get(url, *, query, headers):
        assert "Authorization" not in headers
        assert headers["HH-User-Agent"].endswith("(fixture@example.test)")
        assert url.startswith("https://api.hh.ru/vacancies")
        calls.append((url, query))
        if failure:
            return JsonReply(403, fixture[failure])
        if query is not None:
            data = fixture["search"]
            return JsonReply(200, data | {"pages": 2, "found": 2})
        return JsonReply(
            200,
            fixture["detail"]
            | {"description": "<p>Водоснабжение</p><script>Discarded</script>"},
        )

    monkeypatch.setattr(market, "request_json", public_get)
    monkeypatch.setattr(market, "sleep", lambda _delay: None)

    async def run():
        nonlocal failure
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer market-session"},
        ) as api:

            async def send(method, path, body=None, status=200):
                response = await api.request(
                    method,
                    f"/v1/{path}",
                    json=body,
                    headers={"Idempotency-Key": str(uuid4())},
                )
                assert response.status_code == status, response.text
                return response.json()

            filters = {
                "query": "инженер",
                "synonyms": ["проектировщик"],
                "area": "2",
                "professional_role": "40",
                "salary_minor": 12_000_000,
                "currency": "RUB",
                "employment": "full",
                "schedule": "fullDay",
                "work_format": "ON_SITE",
            }
            await send("POST", "market/snapshots", filters, 422)
            await send("PATCH", "settings", {"market_contact": "fixture@example.test"})
            assert await send("GET", "market/schedules") == {}
            await send(
                "POST",
                "market/schedules",
                {"filters": filters, "interval_minutes": 15},
                422,
            )
            await send(
                "POST",
                "market/links",
                {"url": "https://hh.ru.example.test/vacancy/123"},
                422,
            )
            job = await send("POST", "market/snapshots", filters, 202)
            assert not calls
            assert app.state.jobs.process_one()
            job = await send("GET", f"jobs/{job['id']}")
            assert job["state"] == "completed", job
            assert [query["page"] for _, query in calls if query is not None] == [0, 1]
            assert calls[0][1] == {
                "text": "(инженер) OR (проектировщик)",
                "area": "2",
                "professional_role": "40",
                "salary": 120000,
                "currency": "RUR",
                "employment": "full",
                "schedule": "fullDay",
                "work_format": "ON_SITE",
                "page": 0,
                "per_page": 20,
                "only_with_salary": "true",
            }
            assert len(calls) == 3
            snapshot = await send(
                "GET", f"market/snapshots/{job['result']['resource_id']}"
            )
            assert not snapshot["stale"]
            assert snapshot["listings"][0]["description"] == "Водоснабжение"
            market_url = snapshot["listings"][0]["url"]
            assert market_url.startswith("https://spb.hh.ru/vacancy/")

            active = await send(
                "POST",
                "market/schedules",
                {"filters": snapshot["query"], "interval_minutes": 15},
            )
            assert active[snapshot["query_key"]]["interval_minutes"] == 15
            await send("PATCH", "settings", {"market_contact": None})
            assert (
                await send(
                    "POST",
                    "market/schedules",
                    {"filters": snapshot["query"], "interval_minutes": None},
                )
                == {}
            )
            await send("PATCH", "settings", {"market_contact": "fixture@example.test"})
            role = await send(
                "POST",
                "vacancies",
                {
                    "title": "Инженер ВК",
                    "role_family": "water_systems",
                    "requirements": {
                        "criteria": [
                            {
                                "key": "cad",
                                "label": "САПР",
                                "kind": "skill",
                                "weight": 0.5,
                                "mandatory": False,
                                "synonyms": ["AutoCAD"],
                            }
                        ],
                        "applicable_stages": [],
                        "reason": "fixture",
                    },
                },
                201,
            )
            comparison = await send(
                "GET", f"market/snapshots/{snapshot['id']}/compare/{role['id']}"
            )
            assert comparison["salary"] is None and comparison["salary_n"] == 1
            assert comparison["local_skills"] == [["САПР", 1]]
            assert comparison["leading_skills"][0][1] == 1

            failure = "forbidden"
            failed = await send("POST", "market/snapshots", filters, 202)
            assert app.state.jobs.process_one()
            failed = await send("GET", f"jobs/{failed['id']}")
            assert failed["error"]["code"] == "market_forbidden"
            failure = "captcha"
            blocked = await send("POST", "market/links", {"url": market_url}, 202)
            assert app.state.jobs.process_one()
            blocked = await send("GET", f"jobs/{blocked['id']}")
            assert blocked["error"]["code"] == "market_captcha"
            assert (await send("GET", "market/snapshots"))["items"] == [snapshot]

            preview = await send(
                "POST",
                "market/import",
                {"snapshot_id": snapshot["id"], "provider_id": "9000000001"},
                202,
            )
            assert app.state.jobs.process_one()
            preview = await send("GET", f"imports/{preview['id']}/preview")
            assert preview["items"][0]["fields"]["title"] == "Инженер по водоснабжению"
            assert market_url in preview["items"][0]["fields"]["description"]
            assert len((await send("GET", "vacancies"))["items"]) == 1

    asyncio.run(run())
