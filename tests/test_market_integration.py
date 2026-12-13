import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid4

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
                "provider": "hh_ru",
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

            await send(
                "POST",
                "market/schedules",
                {"filters": snapshot["query"], "interval_minutes": 15},
                422,
            )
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


def test_trudvsem_market_without_credentials(tmp_path, monkeypatch):
    app = create_app(prepare_database(tmp_path, ROOT / "alembic.ini"), "market-session")
    calls = []
    failure = None
    endpoint = market.TRUDVSEM_API

    def listing(index):
        identity = str(UUID(int=index + 1))
        return {
            "vacancy": {
                "id": identity,
                "job-name": "Инженер ВК",
                "vac_url": f"http://trudvsem.ru/vacancy/card/1234567890123/{identity}?track=discard",
                "company": {"name": "Тестовая организация"},
                "region": {"name": "Санкт-Петербург"},
                "creation-date": "2026-12-13",
                "category": {"specialisation": "Строительство"},
                "currency": "«руб.»",
                "salary_min": 90000 + index * 1000,
                "salary_max": 120000 + index * 1000,
                "duty": "Монтаж и обслуживание оборудования",
                "requirement": {
                    "qualification": "<p>Опыт AutoCAD</p><script>Discarded</script>",
                    "experience": 3,
                },
                "requirements": "Допуск для работ",
                "skills": ["Ремонт", "Ремонт"],
                "contact_list": [{"value": "private-fixture@example.test"}],
            }
        }

    def public_get(url, *, query, timeout):
        assert url.startswith(f"{endpoint}/")
        assert timeout == 15
        calls.append((url, query))
        if failure is not None:
            return JsonReply(failure, None)
        if query is None:
            assert url.endswith(f"/vacancy/1234567890123/{UUID(int=1)}")
            total, items = "1", [listing(0)]
        else:
            assert url.endswith("/region/7800000000000")
            assert query["limit"] == 20
            if query["text"] == "нет результатов":
                total, items = 0, []
            else:
                assert query["text"] == "инженер"
                total, items = (
                    40,
                    [
                        listing(index)
                        for index in range(
                            20 * query["offset"], 20 * (query["offset"] + 1)
                        )
                    ],
                )
        return JsonReply(
            200,
            {
                "status": "200",
                "meta": {"total": total},
                "results": {"vacancies": items} if items else {},
            },
        )

    monkeypatch.setattr(market, "request_json", public_get)
    monkeypatch.setattr(market, "sleep", lambda _delay: None)

    async def run():
        nonlocal endpoint, failure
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

            async def capture(path, body):
                job = await send("POST", path, body, 202)
                assert app.state.jobs.process_one()
                return await send("GET", f"jobs/{job['id']}")

            async def snapshot(job):
                assert job["state"] == "completed", job
                return await send(
                    "GET", f"market/snapshots/{job['result']['resource_id']}"
                )

            filters = {"query": "инженер", "area": "7800000000000", "result_limit": 30}
            assert (await send("GET", "settings"))["trudvsem_api_url"] == endpoint
            await send("POST", "market/snapshots", filters | {"area": "2"}, 422)
            await send(
                "POST", "market/snapshots", filters | {"synonyms": ["монтажник"]}, 422
            )
            saved = await snapshot(await capture("market/snapshots", filters))
            assert [query["offset"] for _, query in calls] == [0, 1]
            assert saved["provider"] == "trudvsem" and saved["found"] == 40
            assert saved["limit_reached"] and len(saved["listings"]) == 30
            item = saved["listings"][0]
            assert (
                item["salary_min_minor"] == 9_000_000
                and item["salary_currency"] == "RUB"
            )
            assert "salary_gross" not in item and "contact_list" not in item
            assert item["experience_months"] == 36
            assert item["description"].endswith("Опыт AutoCAD\n\nДопуск для работ")
            assert item["skills"] == ["Ремонт"] and item["url"].startswith(
                "https://trudvsem.ru/"
            )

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
                "GET", f"market/snapshots/{saved['id']}/compare/{role['id']}"
            )
            assert comparison["local_skills"] == [["САПР", 30]]
            assert comparison["leading_skills"] == [["Ремонт", 30]]
            assert comparison["salary"] is None and comparison["salary_n"] == 0
            assert comparison["advertised_salary_n"] == 30
            assert comparison["advertised_salary"]["median_min_minor"] == 10_450_000
            assert comparison["advertised_salary"]["mean_min_minor"] == 10_450_000
            assert comparison["market_experience_months"] == {"records": 30, "mean": 36}
            assert comparison["market_skill_counts"] == {"records": 30, "mean": 1}
            assert comparison["local_skill_count"] == 1

            schedules = await send(
                "POST",
                "market/schedules",
                {"filters": saved["query"], "interval_minutes": 15},
            )
            assert schedules[saved["query_key"]]["filters"]["provider"] == "trudvsem"
            await send(
                "POST",
                "market/links",
                {"url": item["url"].replace("trudvsem.ru", "trudvsem.ru.example.test")},
                422,
            )
            detail = await snapshot(await capture("market/links", {"url": item["url"]}))
            assert detail["listings"] == [item]
            preview = await capture(
                "market/import",
                {"snapshot_id": saved["id"], "provider_id": item["provider_id"]},
            )
            preview = await send("GET", f"imports/{preview['id']}/preview")
            assert item["url"] in preview["items"][0]["fields"]["description"]

            endpoint = "https://api-fixture.trudvsem.ru/api/v1/vacancies"
            changed = await send(
                "PATCH", "settings", {"trudvsem_api_url": endpoint + "/"}
            )
            assert changed["trudvsem_api_url"] == endpoint
            for bad_url in (
                "http://trudvsem.ru/api/v1/vacancies",
                "https://trudvsem.ru.example.test/api/v1/vacancies",
                "https://token@trudvsem.ru/api/v1/vacancies",
                "https://trudvsem.ru/api/v1/vacancies?token=value",
                "https://trudvsem.ru:8443/api/v1/vacancies",
                "https://web-mbl-dev01.k8s.trudvsem.ru/opendata/api",
            ):
                await send("PATCH", "settings", {"trudvsem_api_url": bad_url}, 422)
            assert (await send("GET", "settings"))["trudvsem_api_url"] == endpoint
            empty = await snapshot(
                await capture(
                    "market/snapshots", filters | {"query": "нет результатов"}
                )
            )
            assert empty["listings"] == [] and empty["found"] == 0
            detail = await snapshot(await capture("market/links", {"url": item["url"]}))
            assert detail["listings"] == [item]

            endpoint = market.TRUDVSEM_API
            reset = await send("PATCH", "settings", {"trudvsem_api_url": None})
            assert reset["trudvsem_api_url"] == endpoint
            assert (await send("GET", "market/schedules")) == schedules

            failure = 429
            failed = await capture("market/snapshots", filters)
            assert failed["error"]["code"] == "market_rate_limit"
            failure = 0
            failed = await capture("market/snapshots", filters)
            assert failed["error"]["code"] == "market_unavailable"
            assert await send("GET", f"market/snapshots/{saved['id']}") == saved

    asyncio.run(run())
