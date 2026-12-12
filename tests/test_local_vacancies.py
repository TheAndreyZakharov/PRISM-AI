import asyncio
from pathlib import Path

import httpx
from sqlalchemy import select

from services.api.db.profile import prepare_database, profile_lock
from services.api.db.schema import vacancy_timing
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_vacancy_versions_status_and_restart(tmp_path):
    with profile_lock(tmp_path):
        database = prepare_database(tmp_path, CONFIG)
    app = create_app(database, "vacancy-session")

    def key(name):
        return {"Idempotency-Key": f"vacancy-test-{name}"}

    def client(server):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer vacancy-session"},
        )

    async def run():
        requirements = {
            "criteria": [],
            "applicable_stages": ["screening", "interview"],
            "reason": "Initial requirements",
        }
        payload = {
            "title": "Инженер по системам",
            "role_family": "design",
            "requirements": requirements,
        }
        async with client(app) as api:
            created = await api.post(
                "/v1/vacancies", json=payload, headers=key("create")
            )
            assert created.status_code == 201, created.text
            vacancy = created.json()
            url = f"/v1/vacancies/{vacancy['id']}"
            assert vacancy["status"] == "draft" and vacancy["requirements_version"] == 1
            assert (
                await api.post("/v1/vacancies", json=payload, headers=key("create"))
            ).json() == vacancy
            changed = await api.post(
                "/v1/vacancies",
                json={**payload, "title": "Другой"},
                headers=key("create"),
            )
            assert changed.status_code == 409
            assert (await api.get("/v1/vacancies", params={"q": "ИНЖЕНЕР"})).json()[
                "items"
            ] == [vacancy]
            assert (await api.get("/v1/vacancies", params={"q": "%"})).json()[
                "items"
            ] == []

            opened = await api.patch(url, json={"status": "open"}, headers=key("open"))
            assert opened.json()["status"] == "open"
            assert (
                await api.patch(
                    url, json={"archived": True}, headers=key("open-archive")
                )
            ).status_code == 409
            next_version = {
                **requirements,
                "expected_version": 1,
                "reason": "Revised evaluation",
                "applicable_stages": ["screening"],
            }
            version = await api.post(
                f"{url}/requirements", json=next_version, headers=key("requirements")
            )
            assert version.status_code == 201 and version.json()["version"] == 2
            stale = await api.post(
                f"{url}/requirements", json=next_version, headers=key("stale-reqs")
            )
            assert stale.status_code == 409 and stale.json()["current_revision"] == 2
            history = (await api.get(f"{url}/requirements")).json()
            assert [row["version"] for row in history] == [2, 1]
            assert history[1]["applicable_stages"] == ["screening", "interview"]
            assert (
                await api.patch(
                    url,
                    json={"status": "closed", "archived": True},
                    headers=key("close-archive"),
                )
            ).status_code == 200
            assert (await api.get("/v1/vacancies")).json()["items"] == []
            assert (await api.get("/v1/vacancies", params={"archived": "only"})).json()[
                "items"
            ][0]["id"] == vacancy["id"]

        async with client(create_app(database, "vacancy-session")) as reopened:
            item = (await reopened.get(url)).json()
            assert item["archived_at"] is not None and item["requirements_version"] == 2
            assert item["status"] == "closed"

    asyncio.run(run())
    with app.state.jobs.engine.connect() as db:
        assert db.execute(
            select(vacancy_timing.c.kind).order_by(vacancy_timing.c.occurred_at)
        ).scalars().all() == ["opened", "closed"]
