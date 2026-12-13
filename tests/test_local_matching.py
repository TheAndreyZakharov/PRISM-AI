import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from services.api.db.profile import prepare_database
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_matching_is_scoped_to_current_requirements_and_preserves_saved_results(
    tmp_path,
):
    app = create_app(prepare_database(tmp_path, CONFIG), "matching-session")

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer matching-session"},
        ) as api:

            async def send(method, path, body=None, status=200):
                result = await api.request(
                    method,
                    "/v1/" + path,
                    json=body,
                    headers={"Idempotency-Key": str(uuid4())},
                )
                assert result.status_code == status, result.text
                return result.json()

            requirements = {
                "criteria": [
                    {
                        "key": "design",
                        "label": "Проектирование ВК",
                        "kind": "skill",
                        "mandatory": True,
                        "weight": 1,
                    },
                    {
                        "key": "experience",
                        "label": "Профильный стаж",
                        "kind": "experience",
                        "mandatory": False,
                        "weight": 1,
                        "minimum_months": 6,
                    },
                    {
                        "key": "permit",
                        "label": "Допуск",
                        "kind": "certification",
                        "mandatory": True,
                        "weight": 0,
                    },
                ],
                "applicable_stages": ["screening", "interview"],
                "reason": "Проверенные требования",
            }

            async def vacancy(title):
                record = await send(
                    "POST",
                    "vacancies",
                    {
                        "title": title,
                        "role_family": "water_design",
                        "requirements": requirements,
                    },
                    201,
                )
                await send("PATCH", f"vacancies/{record['id']}", {"status": "open"})
                return record["id"]

            first_role, second_role = (
                await vacancy("Инженер ВК"),
                await vacancy("Инженер участка"),
            )
            people = [
                (
                    await send(
                        "POST",
                        "candidates",
                        {"display_name": f"Кандидат {index}", "source": "fixture"},
                        201,
                    )
                )["id"]
                for index in range(2)
            ]

            async def register(person, role):
                record = await send(
                    "POST",
                    "applications",
                    {
                        "candidate_id": person,
                        "vacancy_id": role,
                        "source": "fixture",
                        "applied_at": datetime.now(UTC).isoformat(),
                    },
                    201,
                )
                return record["id"]

            main, other, peer = (
                await register(people[0], first_role),
                await register(people[0], second_role),
                await register(people[1], first_role),
            )
            route = f"applications/{main}/match"
            found = await send("GET", "applications?q=ИНЖЕНЕР%20ВК")
            assert {row["id"] for row in found["items"]} == {main, peer}

            async def evidence(
                key, status, *, periods=None, previous=None, response=201
            ):
                return await send(
                    "POST",
                    f"{route}/evidence",
                    {
                        "expected_revision": 1,
                        "expected_evidence_id": previous,
                        "criterion_key": key,
                        "status": status,
                        "author": "Локальный эксперт",
                        "source": "Практическая проверка",
                        "basis": "Проверено на примере",
                        "periods": periods or [],
                    },
                    response,
                )

            assert (await send("GET", route))[
                "missing_reason"
            ] == "missing_weighted_component"
            skill = await evidence("design", "confirmed")
            assert not (await send("GET", f"applications/{other}/match"))["criteria"][
                0
            ]["evidence_ids"]
            await evidence(
                "experience",
                "confirmed",
                periods=[
                    {"start": "2025-01-01", "end": "2025-03-01"},
                    {"start": "2025-02-01", "end": "2025-04-01"},
                ],
            )
            match = await send("GET", route)
            assert match["components"]["skill"] == 1
            assert match["components"]["experience"] == 0.5
            assert match["score"] == pytest.approx((0.50 + 0.20 * 0.5) / 0.70)
            assert match["criteria"][1]["confirmed_months"] == 3
            assert match["criteria"][1]["status"] == "partial"
            assert (
                match["criteria"][2]["status"] == "unknown"
                and match["criteria"][2]["mandatory"]
            )
            snapshot = await send(
                "POST", route, {"expected_revision": 1, "reason": "Перед интервью"}, 201
            )
            assert snapshot["match"]["score"] == match["score"]
            search = await send("GET", "applications?skill=Проектирование")
            assert [item["id"] for item in search["items"]] == [main]
            search = await send(
                "GET", f"candidates?skill=Проектирование&vacancy_id={second_role}"
            )
            assert not search["items"]
            assert (await evidence("design", "unmet", response=409))[
                "code"
            ] == "revision_conflict"

            compared = await send(
                "GET", f"vacancies/{first_role}/compare?ids={main},{peer}"
            )
            assert [row["match"]["application_id"] for row in compared] == [main, peer]
            pay_path = f"applications/{main}/pay-expectation"
            assert (await send("GET", pay_path))["expectation"] is None
            pay = {"amount_minor": 12_000_000, "currency": "RUB"}
            assert (
                await send(
                    "PATCH", pay_path, {"expected_revision": 0, "expectation": pay}
                )
            )["expectation"] == pay
            await send(
                "PATCH",
                pay_path,
                {"expected_revision": 0, "expectation": None},
                status=409,
            )
            with_pay = await send(
                "GET", f"vacancies/{first_role}/compare?ids={main},{peer}"
            )
            assert [row["pay_expectation"] for row in with_pay] == [pay, None]
            assert [row["match"] for row in with_pay] == [
                row["match"] for row in compared
            ]
            assert (
                await send(
                    "PATCH", pay_path, {"expected_revision": 1, "expectation": None}
                )
            )["expectation"] is None
            await send(
                "GET", f"vacancies/{first_role}/compare?ids={main},{other}", status=409
            )

            weights = await send("GET", f"vacancies/{first_role}/match-weights")
            await send(
                "PATCH",
                f"vacancies/{first_role}/match-weights",
                {
                    "skill": 1,
                    "experience": 0,
                    "qualification": 0,
                    "text": 0,
                    "expected_version": weights["version"],
                },
            )
            assert (await send("GET", route))["score"] == 1
            await evidence("design", "unmet", previous=skill["id"])
            assert (await send("GET", route))["score"] == 0
            assert not (await send("GET", "applications?skill=Проектирование"))["items"]
            assert (await send("GET", f"{route}/history"))[0]["match"] == snapshot[
                "match"
            ]

    asyncio.run(run())
