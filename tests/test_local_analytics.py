import asyncio
import csv
import itertools
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pymupdf
import pytest

from services.api import access, costs
from services.api.analytics import _durations
from services.api.db.profile import prepare_database
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_stage_duration_separates_open_age_and_last_available_transition():
    cutoff = datetime(2026, 12, 15, 12, tzinfo=UTC)
    origin = datetime(2026, 12, 10, 12, tzinfo=UTC)

    def event(application_id, day, stage):
        occurred = origin + timedelta(days=day)
        return {
            "event_type": "transition",
            "to_stage": stage,
            "occurred_at": int(occurred.timestamp() * 1_000_000),
        }

    data = SimpleNamespace(
        query=SimpleNamespace(cutoff_at=cutoff),
        zone=ZoneInfo("UTC"),
        cohort={"open", "closed", "terminal", "zero", "unknown"},
        active={"open", "terminal", "zero", "unknown"},
        stages={
            "open": "interview",
            "closed": "offer",
            "terminal": "hired",
            "zero": "screening",
            "unknown": "new",
        },
        events={
            "open": [event("open", 0, "new"), event("open", 3, "interview")],
            "closed": [event("closed", 0, "new"), event("closed", 2, "offer")],
            "terminal": [event("terminal", 0, "new"), event("terminal", 3, "hired")],
            "zero": [event("zero", 5, "screening")],
            "unknown": [],
        },
        day=lambda microseconds: datetime.fromtimestamp(
            microseconds / 1_000_000, UTC
        ).date(),
    )

    rows = _durations(data)
    current = [row for row in rows if row.get("group") == "Текущие заявки"]
    completed = [row for row in rows if row.get("group") == "Отдельные заявки"]

    assert [(row["application_id"], row["value"]) for row in current] == [
        ("open", pytest.approx(2)),
        ("zero", 0),
    ]
    assert current[0]["stage"] == "interview"
    assert current[0]["last_activity_at"] == "2026-12-13T12:00:00+00:00"
    assert [(row["application_id"], row["value"]) for row in completed] == [
        ("closed", 2),
        ("open", 3),
        ("terminal", 3),
    ]


def test_current_stage_age_obeys_analytics_filters_and_chart_export(
    tmp_path, monkeypatch
):
    request_clock = itertools.count(step=2)
    monkeypatch.setattr(access, "monotonic", lambda: next(request_clock))
    app = create_app(prepare_database(tmp_path, CONFIG), "analytics-session")
    now = datetime.now(UTC).replace(microsecond=0)
    applied = now - timedelta(days=10)
    last_action = now - timedelta(days=4)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer analytics-session"},
        ) as api:

            async def send(method, path, data=None, status=200):
                response = await api.request(
                    method,
                    "/v1/" + path,
                    json=data,
                    headers={"Idempotency-Key": str(uuid4())},
                )
                assert response.status_code == status, response.text
                return response.json()

            person = await send(
                "POST",
                "candidates",
                {"display_name": "Synthetic Candidate", "source": "fixture"},
                201,
            )
            role = await send(
                "POST",
                "vacancies",
                {
                    "title": "Synthetic Engineer",
                    "role_family": "engineering",
                    "requirements": {
                        "criteria": [],
                        "applicable_stages": ["screening"],
                        "reason": "fixture",
                    },
                },
                201,
            )
            await send(
                "PATCH",
                f"vacancies/{role['id']}",
                {"status": "open", "status_occurred_at": applied.isoformat()},
            )
            registration = await send(
                "POST",
                "applications",
                {
                    "candidate_id": person["id"],
                    "vacancy_id": role["id"],
                    "source": "fixture-source",
                    "applied_at": applied.isoformat(),
                },
                201,
            )
            for revision, stage, offset in ((1, "screening", 4),):
                await send(
                    "POST",
                    f"applications/{registration['id']}/events",
                    {
                        "expected_revision": revision,
                        "action": "transition",
                        "to_stage": stage,
                        "occurred_at": (now - timedelta(days=offset)).isoformat(),
                        "reason": "fixture",
                    },
                    201,
                )
            query = {
                "metric": "stage_duration",
                "from": (now - timedelta(days=20)).date().isoformat(),
                "until": (now + timedelta(days=1)).date().isoformat(),
                "cutoff_at": datetime.now(UTC).isoformat(),
                "vacancy_id": role["id"],
                "stage": "screening",
                "source": "fixture-source",
            }
            report = await send("POST", "analytics", query)
            current = [
                row for row in report["series"] if row.get("group") == "Текущие заявки"
            ]
            assert report["records"] == 1
            assert len(current) == 1
            assert current[0]["application_id"] == registration["id"]
            assert current[0]["value"] == pytest.approx(4, abs=1e-3)
            assert (
                current[0]["last_activity_at"]
                == last_action.astimezone(ZoneInfo("Europe/Moscow")).isoformat()
            )

            empty_query = query | {"stage": "offer"}
            empty = await send("POST", "analytics", empty_query)
            assert empty["records"] == 0
            assert not any(
                row.get("group") == "Текущие заявки" for row in empty["series"]
            )
            empty_export = await api.get(
                "/v1/analytics/export",
                params={
                    "format": "csv",
                    "query": json.dumps(empty_query),
                    "chart_group": "Текущие заявки",
                },
            )
            assert empty_export.status_code == 422

            for index in range(30):
                other = await send(
                    "POST",
                    "candidates",
                    {"display_name": f"Synthetic {index}", "source": "fixture"},
                    201,
                )
                other_app = await send(
                    "POST",
                    "applications",
                    {
                        "candidate_id": other["id"],
                        "vacancy_id": role["id"],
                        "source": "fixture-source",
                        "applied_at": applied.isoformat(),
                    },
                    201,
                )
                await send(
                    "POST",
                    f"applications/{other_app['id']}/events",
                    {
                        "expected_revision": 1,
                        "action": "transition",
                        "to_stage": "screening",
                        "occurred_at": last_action.isoformat(),
                        "reason": "fixture",
                    },
                    201,
                )
            large_query = query | {"cutoff_at": datetime.now(UTC).isoformat()}
            large = await send("POST", "analytics", large_query)
            large_current = [
                row for row in large["series"] if row.get("group") == "Текущие заявки"
            ]
            assert large["records"] == 31
            assert len(large_current) == 31
            assert all(row["value"] is not None for row in large_current)

            for format_name, signature in (
                ("csv", None),
                ("png", b"\x89PNG\r\n\x1a\n"),
                ("pdf", b"%PDF"),
            ):
                exported = await api.get(
                    "/v1/analytics/export",
                    params={
                        "format": format_name,
                        "query": json.dumps(query),
                        "chart_group": "Текущие заявки",
                    },
                )
                assert exported.status_code == 200, exported.text
                if signature is None:
                    assert "Текущие заявки" in exported.text
                    assert str(registration["id"]) in exported.text
                else:
                    assert exported.content.startswith(signature)

            large_export = await api.get(
                "/v1/analytics/export",
                params={
                    "format": "csv",
                    "query": json.dumps(large_query),
                    "chart_group": "Текущие заявки",
                },
            )
            assert large_export.status_code == 200, large_export.text
            assert len(list(csv.reader(large_export.text.splitlines()))) >= 32

    asyncio.run(run())


def test_closed_cost_cohort_confirmed_outcomes_and_report_exports(
    tmp_path, monkeypatch
):
    # Advance the request clock independently of the tool's execution speed.
    request_clock = itertools.count(step=0.25)
    monkeypatch.setattr(access, "monotonic", lambda: next(request_clock))
    app = create_app(prepare_database(tmp_path, CONFIG), "analytics-session")
    now = datetime.now(UTC)
    origin = now.replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(
        days=400
    )

    def day(days):
        return (origin + timedelta(days=days)).date().isoformat()

    def when(days):
        return (origin + timedelta(days=days)).isoformat()

    def fixture_rates(date):
        sample = (
            f'<ValCurs Date="{date:%d.%m.%Y}"><Valute ID="JPY">'
            "<CharCode>JPY</CharCode><Nominal>100</Nominal><Value>50,0000</Value>"
            "</Valute></ValCurs>"
        )
        return costs._cbr_rates(sample.encode(), date)

    monkeypatch.setattr(costs, "fetch_cbr_rates", fixture_rates)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer analytics-session"},
        ) as api:

            async def send(method, path, data=None, status=200):
                result = await api.request(
                    method,
                    "/v1/" + path,
                    json=data,
                    headers={"Idempotency-Key": str(uuid4())},
                )
                assert result.status_code == status, result.text
                return result.json()

            people = []
            for number in range(3):
                person = await send(
                    "POST",
                    "candidates",
                    {"display_name": f"Кандидат {number}", "source": "fixture"},
                    201,
                )
                people.append(person["id"])

            teams = []
            hired = []
            for index, (expense, count) in enumerate(
                ((12000, 2), (6000, 0), (4000, 1))
            ):
                role = await send(
                    "POST",
                    "vacancies",
                    {
                        "title": f"Вакансия {index}",
                        "role_family": "equipment_selection",
                        "salary_min_minor": 12_000_000,
                        "salary_currency": "RUB",
                        "requirements": {
                            "criteria": [
                                {
                                    "key": "experience",
                                    "label": "Профильный опыт",
                                    "kind": "experience",
                                    "mandatory": True,
                                    "weight": 1,
                                    "minimum_months": 36,
                                },
                                {
                                    "key": "commissioning",
                                    "label": "Пусконаладка",
                                    "kind": "skill",
                                    "mandatory": False,
                                    "weight": 1,
                                },
                            ],
                            "applicable_stages": [],
                            "reason": "fixture",
                        },
                    },
                    201,
                )
                role_path = f"vacancies/{role['id']}"
                teams.append(role_path)
                await send(
                    "PATCH",
                    role_path,
                    {"status": "open", "status_occurred_at": when(1)},
                )
                for person_id in people[len(hired) : len(hired) + count]:
                    registration = await send(
                        "POST",
                        "applications",
                        {
                            "candidate_id": person_id,
                            "vacancy_id": role["id"],
                            "source": "fixture",
                            "applied_at": when(2),
                        },
                        201,
                    )
                    identity = registration["id"]
                    hired.append(identity)
                    await send(
                        "POST",
                        f"candidates/{person_id}/contacts",
                        {
                            "application_id": identity,
                            "channel": "fixture",
                            "kind": "contact",
                            "summary": "",
                            "occurred_at": when(2),
                        },
                        201,
                    )
                    for revision, kind, stage, offset in (
                        (1, "transition", "offer", 3),
                        (2, "offer_accepted", None, 4),
                        (3, "transition", "hired", 5),
                    ):
                        await send(
                            "POST",
                            f"applications/{identity}/events",
                            {
                                "expected_revision": revision,
                                "action": kind,
                                "occurred_at": when(offset),
                                "reason": "fixture",
                                **({"to_stage": stage} if stage else {}),
                            },
                            201,
                        )
                await send(
                    "PATCH",
                    role_path,
                    {"status": "closed", "status_occurred_at": when(6)},
                )
                await send(
                    "POST",
                    f"{role_path}/costs",
                    {
                        "category": "Размещение",
                        "currency": "RUB",
                        "amount_minor": expense * 100,
                        "incurred_on": day(3),
                        "source": "accounting",
                        "source_ref": f"fixture-{index}",
                    },
                )
                await send(
                    "POST",
                    f"{role_path}/cost-coverage",
                    {
                        "expected_revision": 0,
                        "covered_through": day(6),
                        "author": "Рекрутер",
                    },
                )
            statement = {
                "expected_version": 0,
                "probation_passed": True,
                "performance_basis_points": 7500,
                "window_start": day(95),
                "window_end": day(185),
                "productive_on": day(70),
                "observed_through": day(370),
                "source": "Ведомость KPI",
                "author": "Руководитель",
                "occurred_at": when(380),
            }
            observation_path = f"applications/{hired[0]}/outcomes"
            await send(
                "POST", observation_path, statement | {"window_end": day(184)}, 422
            )
            measured = await send("POST", observation_path, statement, 201)
            assert measured["observed"]["retention_12m"] == 1
            assert measured["observed"]["quality"] > 0.75
            await send("POST", observation_path, statement, 409)

            query = {
                "metric": "cost_per_hire",
                "from": day(0),
                "until": day(8),
                "cutoff_at": datetime.now(UTC).isoformat(),
            }
            report = await send("POST", "analytics", query)
            assert report["records"] == 3 and report["denominator"] == 3
            assert report["series"][0]["value"] == pytest.approx(22_000 / 3)
            assert report["series"][1]["value"] == 22_000
            job = await send("POST", "analytics/jobs", query, 202)
            assert job["state"] == "queued" and job["result"] is None
            app.state.jobs.process_one()
            completed = await send("GET", f"jobs/{job['id']}")
            assert completed["state"] == "completed"
            assert completed["progress_count"] == completed["total_count"] == 1
            assert completed["result"]["report"] == report
            listing = await send("GET", "jobs?kind=analytics_report")
            assert listing["items"][0]["id"] == job["id"]
            assert listing["items"][0]["result"] is None
            cancelled = await send("POST", "analytics/jobs", query, 202)
            await send("POST", f"jobs/{cancelled['id']}/cancel", status=202)
            app.state.jobs.process_one()
            cancelled = await send("GET", f"jobs/{cancelled['id']}")
            assert cancelled["state"] == "cancelled" and cancelled["result"] is None
            compare = await send(
                "POST", "analytics", query | {"metric": "vacancy_comparison"}
            )
            responses = [
                row for row in compare["series"] if row["key"] == "vacancy_responses"
            ]
            assert [row["value"] for row in responses] == [2, 1, 0]
            assert [row["vacancy_title"] for row in responses] == [
                "Вакансия 0",
                "Вакансия 2",
                "Вакансия 1",
            ]
            observed_apps = [
                row for row in compare["series"] if row.get("application_id")
            ]
            assert {row["application_id"] for row in observed_apps} == set(hired)
            for row in responses:
                assert row["value"] == sum(
                    item["vacancy_id"] == row["vacancy_id"] for item in observed_apps
                )
            detail_export = await api.get(
                "/v1/analytics/export",
                params={
                    "format": "csv",
                    "query": json.dumps(query | {"metric": "vacancy_comparison"}),
                    "chart_group": "Заявки по вакансиям",
                },
            )
            assert detail_export.status_code == 200
            details = csv.DictReader(
                detail_export.content.decode("utf-8-sig").splitlines()[2:]
            )
            assert {row["application_id"] for row in details} == set(hired)
            values = {
                row["key"]: row["value"]
                for row in compare["series"]
                if row["vacancy_id"] == responses[0]["vacancy_id"]
            }
            assert values["vacancy_experience"] == 3 and values["vacancy_required"] == 1
            assert (
                values["vacancy_salary_min"] == 120_000
                and values["vacancy_salary_max"] is None
            )
            assert values["vacancy_duration"] == 3 and values["vacancy_cost"] == 12_000
            assert values["hired"] == 2 and values["vacancy_match"] is None
            durations = await send(
                "POST", "analytics", query | {"metric": "stage_duration"}
            )
            intervals = [
                row for row in durations["series"] if row.get("application_id")
            ]
            assert intervals and durations["records"] == 3
            assert all(row["records"] == 1 and row["value"] >= 0 for row in intervals)
            for stage in {row["stage"] for row in intervals}:
                count = sum(row["stage"] == stage for row in intervals)
                assert any(
                    row["key"] == "median"
                    and row["group"] == stage
                    and row["records"] == count
                    for row in durations["series"]
                )
            funnel = await send("POST", "analytics", query | {"metric": "funnel"})
            skills = await send(
                "POST", "analytics", query | {"metric": "skill_coverage"}
            )
            observations = [
                row for row in skills["series"] if row.get("application_id")
            ]
            assert {row["application_id"] for row in observations} == set(hired)
            skill_export = await api.get(
                "/v1/analytics/export",
                params={
                    "format": "csv",
                    "query": json.dumps(query | {"metric": "skill_coverage"}),
                    "chart_group": "Навыки отдельных заявок",
                },
            )
            assert skill_export.status_code == 200
            exported_skills = csv.DictReader(
                skill_export.content.decode("utf-8-sig").splitlines()[2:]
            )
            assert {row["application_id"] for row in exported_skills} == set(hired)
            assert all(
                row["key"] == "Пусконаладка · Нужно проверить" for row in observations
            )
            for row in skills["series"]:
                if row["group"] == "unknown":
                    assert row["value"] == sum(
                        item["vacancy_id"] == row["vacancy_id"] for item in observations
                    )
            individual = [row for row in funnel["series"] if row.get("application_id")]
            assert (
                len({row["application_id"] for row in individual})
                == funnel["records"]
                == 3
            )
            for row in funnel["series"]:
                if row["group"] == "Достигли этапа":
                    assert row["value"] == sum(
                        item["stage"] == row["stage"] for item in individual
                    )
            volume_query = query | {"metric": "volume"}
            volume = await send("POST", "analytics", volume_query)
            individual = [row for row in volume["series"] if row.get("application_id")]
            assert (
                len({row["application_id"] for row in individual})
                == volume["records"]
                == 3
            )
            for row in volume["series"]:
                if row["group"] == "Отклики":
                    assert row["value"] == sum(
                        item["key"] == row["key"] for item in individual
                    )
            exported = await api.get(
                "/v1/analytics/export",
                params={
                    "format": "csv",
                    "query": json.dumps(volume_query),
                    "chart_group": "Отдельные отклики",
                },
            )
            assert exported.status_code == 200
            rows = csv.DictReader(exported.content.decode("utf-8-sig").splitlines()[2:])
            assert {row["application_id"] for row in rows} == {
                row["application_id"] for row in individual
            }
            closings = [
                row for row in volume["series"] if row["group"] == "Отдельные закрытия"
            ]
            assert len(closings) == 3 and all(row["vacancy_id"] for row in closings)
            for row in volume["series"]:
                if row["group"] == "Закрытия вакансий":
                    assert row["value"] == sum(
                        item["key"] == row["key"] for item in closings
                    )
            match_distribution = await send(
                "POST", "analytics", query | {"metric": "match_distribution"}
            )
            for metric, group, expected in (
                (
                    "funnel",
                    "Достигли этапа",
                    [
                        row
                        for row in funnel["series"]
                        if row["group"] == "Достигли этапа"
                    ],
                ),
                (
                    "volume",
                    "Динамика по датам",
                    [
                        row
                        for row in volume["series"]
                        if row["group"] in {"Отклики", "Закрытия вакансий"}
                    ],
                ),
                (
                    "match_distribution",
                    "Распределение соответствия",
                    [
                        row
                        for row in match_distribution["series"]
                        if not row.get("application_id")
                    ],
                ),
                (
                    "stage_duration",
                    "Медианы этапов",
                    [row for row in durations["series"] if row["key"] == "median"],
                ),
            ):
                chart = {
                    "query": json.dumps(query | {"metric": metric}),
                    "chart_group": group,
                }
                response = await api.get(
                    "/v1/analytics/export", params=chart | {"format": "csv"}
                )
                assert response.status_code == 200, response.text
                rows = csv.DictReader(
                    response.content.decode("utf-8-sig").splitlines()[2:]
                )
                assert [
                    (
                        row["group"],
                        row["key"],
                        float(row["value"]) if row["value"] else None,
                    )
                    for row in rows
                ] == [
                    (row.get("group") or "", row["key"], row["value"])
                    for row in expected
                ]
                if metric == "volume":
                    for format, signature in (("png", b"\x89PNG"), ("pdf", b"%PDF")):
                        rendered = await api.get(
                            "/v1/analytics/export", params=chart | {"format": format}
                        )
                        assert rendered.status_code == 200
                        assert rendered.content.startswith(signature)
                        if format == "pdf":
                            with pymupdf.open(stream=rendered.content) as pdf:
                                assert len(pdf) == 1
                                assert {
                                    "Отклики",
                                    "Закрытия вакансий",
                                    "Записей",
                                } <= set(pdf[0].get_text().splitlines())
                                assert (
                                    sum(
                                        drawing["width"] == 2
                                        for drawing in pdf[0].get_drawings()
                                    )
                                    == 4
                                )
            observations = {
                "query": json.dumps(query | {"metric": "stage_duration"}),
                "chart_group": "Отдельные заявки",
                "title": "Длительность по заявкам",
            }
            for format in ("csv", "pdf", "png"):
                response = await api.get(
                    "/v1/analytics/export", params=observations | {"format": format}
                )
                assert response.status_code == 200, response.text
                if format == "csv":
                    exported = list(
                        csv.DictReader(
                            response.content.decode("utf-8-sig").splitlines()[2:]
                        )
                    )
                    assert [
                        (row["application_id"], row["stage"], float(row["value"]))
                        for row in exported
                    ] == [
                        (row["application_id"], row["stage"], row["value"])
                        for row in intervals
                    ]
                elif format == "pdf":
                    with pymupdf.open(stream=response.content) as pdf:
                        assert "Заявка 1" in pdf[0].get_text()
                        assert "Медиана" not in pdf[0].get_text()
                else:
                    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
            opened = await send(
                "POST",
                "analytics",
                query | {"metric": "vacancy_comparison", "open_vacancies_only": True},
            )
            assert opened["series"] == []
            filling = await send(
                "POST", "analytics", query | {"metric": "time_to_fill"}
            )
            assert filling["denominator"] == 2
            assert (
                next(row for row in filling["series"] if row["key"] == "median")[
                    "value"
                ]
                == 3
            )
            hiring = await send("POST", "analytics", query | {"metric": "time_to_hire"})
            assert (
                next(row for row in hiring["series"] if row["key"] == "median")["value"]
                == 2
            )
            outcomes = await send("POST", "analytics", query | {"metric": "outcomes"})
            assert outcomes["denominator"] == 3
            assert outcomes["series"][0]["records"] == 1
            assert outcomes["series"][-1]["value"] == pytest.approx(2 / 3)
            observed = {
                (row["application_id"], row["key"]): row["value"]
                for row in outcomes["series"]
                if row.get("group") == "Наблюдения по заявкам"
            }
            assert len(observed) == 15
            assert observed[hired[0], "quality"] == measured["observed"]["quality"]
            assert observed[hired[1], "quality"] is None
            efficiency = await send(
                "POST",
                "analytics",
                query
                | {
                    "metric": "efficiency",
                    "vacancy_id": teams[0].split("/")[-1],
                },
            )
            assert efficiency["series"][0]["reason"] == "insufficient_reference"

            for extension in ("csv", "pdf", "png"):
                output = await api.get(
                    "/v1/analytics/export",
                    params={
                        "format": extension,
                        "query": json.dumps(query),
                        "title": "Стоимость найма",
                    },
                )
                assert output.status_code == 200, output.text
                if extension == "csv":
                    assert "22000" in output.content.decode("utf-8-sig")
                elif extension == "pdf":
                    with pymupdf.open(
                        stream=output.content, filetype="pdf"
                    ) as report_pdf:
                        assert "Стоимость найма" in report_pdf[0].get_text()
                else:
                    assert output.content.startswith(b"\x89PNG\r\n\x1a\n")

            selection = {
                "query": json.dumps(query | {"metric": "vacancy_comparison"}),
                "chart_group": "Оплата",
                "title": "Оплата по вакансиям",
            }
            for extension in ("csv", "pdf", "png"):
                output = await api.get(
                    "/v1/analytics/export", params=selection | {"format": extension}
                )
                assert output.status_code == 200, output.text
                if extension == "csv":
                    data = output.content.decode("utf-8-sig")
                    assert "vacancy_salary_min,120000" in data
                    assert "vacancy_responses" not in data
                elif extension == "pdf":
                    with pymupdf.open(stream=output.content, filetype="pdf") as pdf:
                        assert "Оплата по вакансиям" in pdf[0].get_text()
                        assert "vacancy_responses" not in pdf[0].get_text()
                else:
                    assert output.content.startswith(b"\x89PNG\r\n\x1a\n")
            missing = await api.get(
                "/v1/analytics/export", params=selection | {"format": "csv", "page": 1}
            )
            assert missing.status_code == 422

            await send(
                "POST",
                f"{teams[0]}/costs",
                {
                    "category": "Размещение",
                    "currency": "RUB",
                    "amount_minor": 1_300_000,
                    "incurred_on": day(3),
                    "source": "accounting",
                    "source_ref": "fixture-0",
                },
            )
            revised = await send(
                "POST",
                "analytics",
                query | {"cutoff_at": datetime.now(UTC).isoformat()},
            )
            assert revised["series"][1]["value"] == 23_000
            assert (await send("POST", "analytics", query))["series"][1][
                "value"
            ] == 22_000

            rate = await send(
                "POST",
                "fx/snapshots",
                {
                    "snapshot_on": datetime.now(ZoneInfo("Europe/Moscow"))
                    .date()
                    .isoformat()
                },
            )
            assert rate["currencies"] == 1
            fx_expense = await send(
                "POST",
                f"{teams[0]}/costs",
                {
                    "category": "Инструмент",
                    "currency": "JPY",
                    "amount_minor": 1000,
                    "incurred_on": day(3),
                    "source": "accounting",
                    "source_ref": "fixture-fx",
                },
            )
            assert fx_expense["amount_rub_kopecks"] == 50_000

    asyncio.run(run())


def test_matching_small_cohort_keeps_missing_and_measured_rows(monkeypatch):
    from types import SimpleNamespace

    from services.api import analytics

    monkeypatch.setattr(analytics, "_match_scores", lambda db, data: {"a": 0.8})
    rows = analytics._matching(
        None, SimpleNamespace(cohort={"a", "b"}, active={"a", "b", "c"})
    )
    observations = [
        (row["application_id"], row["value"], row["unit"])
        for row in rows
        if row.get("application_id")
    ]
    assert observations == [("a", 0.8, "share"), ("b", None, "share")]
    assert (
        sum(
            row["value"]
            for row in rows
            if row.get("group") == "Сохранённые сопоставления"
        )
        == 1
    )
