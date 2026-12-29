"""Exercise the frozen API with synthetic inputs and a new project-local profile."""

import argparse
import csv
import json
import os
import select
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from shutil import copy2, copytree
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pymupdf
from alembic import command
from alembic.config import Config

from scripts.bundle_manifest import inventory
from services.api.db.profile import profile_lock
from services.api.readiness import DATABASE_REVISION, inspect_profile

ROOT = Path(__file__).resolve().parents[1]


def finder_environment():
    blocked = {
        "DYLD_LIBRARY_PATH",
        "PYTHONPATH",
        "PRISM_API_SESSION",
        "PRISM_API_PORT",
        "PRISM_PROFILE_DIR",
    }
    return {key: value for key, value in os.environ.items() if key not in blocked} | {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"
    }


@contextmanager
def connection(binary: Path, profile_root: Path, log: Path):
    with (
        log.open("ab") as diagnostics,
        subprocess.Popen(
            [binary, "--profile-root", profile_root],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=diagnostics,
            env=finder_environment(),
        ) as server,
    ):
        try:
            if not select.select([server.stdout], [], [], 120)[0]:
                raise RuntimeError("The frozen API did not announce its loopback port.")
            line = server.stdout.readline(4096)
            if not line:
                raise RuntimeError("The frozen API stopped during profile startup.")
            announced = json.loads(line)
            url = f"http://127.0.0.1:{announced['port']}"
            with httpx.Client(base_url=url, trust_env=False, timeout=60) as client:
                deadline = time.monotonic() + 10
                while True:
                    try:
                        ready = client.get("/ready")
                        if ready.status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    if time.monotonic() >= deadline or server.poll() is not None:
                        raise RuntimeError("The frozen API did not reach readiness.")
                    time.sleep(0.1)
                assert ready.json()["database_revision"] == DATABASE_REVISION
                assert client.get("/v1/settings").status_code == 401
                client.headers["Authorization"] = f"Bearer {announced['session']}"
                yield client, Path(announced["profile"])
        finally:
            had_error = sys.exc_info()[0] is not None
            server.stdin.close()
            try:
                server.wait(timeout=12)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
                if not had_error:
                    raise RuntimeError(
                        "The frozen API did not stop after its parent pipe closed."
                    ) from None
        if server.returncode:
            raise RuntimeError("The frozen API exited with an error.")


def request(client, method, path, data=None, *, status=200):
    reply = client.request(
        method,
        f"/v1/{path}",
        json=data,
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert reply.status_code == status, (path, reply.status_code)
    return reply.json()


def finished(client, job, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = request(client, "GET", f"jobs/{job['id']}")
        if result["state"] == "completed":
            return result["result"]
        if result["state"] in {"failed", "cancelled"}:
            raise RuntimeError(f"Unexpected job exit: {job['kind']}, {result['error']}")
        time.sleep(0.18)
    raise RuntimeError(f"Timed out waiting for job: {job['kind']}")


def exercise_evidence_cases(client, inputs, imported_document):
    role = request(
        client,
        "POST",
        "vacancies",
        {
            "title": "Инженер по внутренним системам водоснабжения",
            "role_family": "system_design",
            "requirements": {
                "criteria": [
                    {
                        "key": "water_design",
                        "label": "Проектирование ВК",
                        "kind": "skill",
                        "mandatory": True,
                        "weight": 1,
                        "synonyms": ["Разработка внутренних систем водоснабжения"],
                    }
                ],
                "applicable_stages": ["screening", "assessment", "interview"],
                "reason": "Synthetic engineering evidence review",
            },
        },
        status=201,
    )
    request(client, "PATCH", f"vacancies/{role['id']}", {"status": "open"})
    cases = (
        (
            "resume-confirmed-scan.pdf",
            "application/pdf",
            "Инженер Тестов",
            "confirmed",
            "Профильный проект описан в подтверждённом резюме.",
        ),
        (
            "resume-equivalent.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "Анна Синтетическая",
            "confirmed",
            "Подтверждён практический эквивалент из справочника требований.",
        ),
        (
            "resume-term-only.txt",
            "text/plain",
            "Павел Макетов",
            "unmet",
            "В резюме описан просмотр презентации без практики проектирования.",
        ),
    )
    uploaded = client.post(
        "/v1/imports",
        data={"kind": "resume", "vacancy_id": role["id"]},
        files=[
            ("files", (name, (inputs / name).read_bytes(), content_type))
            for name, content_type, *_ in cases
        ],
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert uploaded.status_code == 202, uploaded.status_code
    job = uploaded.json()
    finished(client, job)
    draft = request(client, "GET", f"imports/{job['id']}/preview")
    by_name = {item["source_name"]: item for item in draft["items"]}
    selections = []
    for name, _, corrected_name, *_ in cases:
        item = by_name[name]
        assert item["action"] != "error", name
        selected = {
            "item_id": item["item_id"],
            "corrected_fields": {"display_name": corrected_name},
        }
        if name == "resume-confirmed-scan.pdf":
            existing = next(
                match for match in item["matches"] if match["reason"] == "sha256"
            )
            selected["existing_id"] = existing["id"]
        selections.append(selected)
    saved = request(
        client,
        "POST",
        f"imports/{job['id']}/confirm",
        {"expected_revision": draft["revision"], "selected_items": selections},
        status=202,
    )
    applications = finished(client, saved)["items"]
    assert len(applications) == len(cases) and all(
        item.get("application_id") for item in applications
    ), applications
    primary, equivalent, missing = applications
    assert primary["document_id"] == imported_document
    markers = ("autocad", "разработка внутренних систем", "просмотр презентации")
    for item, (name, _, _, status, basis), marker in zip(
        applications, cases, markers, strict=True
    ):
        excerpt = next(
            line.strip()
            for line in by_name[name]["text"].splitlines()
            if marker in line.casefold()
        )
        path = f"applications/{item['application_id']}/match"
        request(
            client,
            "POST",
            path + "/evidence",
            {
                "expected_revision": 1,
                "criterion_key": "water_design",
                "status": status,
                "author": "Synthetic acceptance reviewer",
                "source": "Reviewed fixture document",
                "basis": basis,
                "periods": [],
                "document_id": item["document_id"],
                "excerpt": excerpt,
            },
            status=201,
        )
    identities = ",".join(
        item["application_id"] for item in (primary, equivalent, missing)
    )
    compared = client.get(
        f"/v1/vacancies/{role['id']}/compare", params={"ids": identities}
    )
    assert compared.status_code == 200
    assert [item["match"]["criteria"][0]["status"] for item in compared.json()] == [
        "confirmed",
        "confirmed",
        "unmet",
    ]
    path = f"applications/{primary['application_id']}"
    for revision, stage in enumerate(("screening", "assessment", "interview"), 1):
        request(
            client,
            "POST",
            path + "/events",
            {
                "expected_revision": revision,
                "action": "transition",
                "to_stage": stage,
                "occurred_at": datetime.now(UTC).isoformat(),
                "reason": "Accepted synthetic review outcome",
            },
            status=201,
        )
        request(
            client,
            "POST",
            path + "/assessments",
            {
                "stage": stage,
                "score_basis_points": 8000,
                "occurred_at": datetime.now(UTC).isoformat(),
                "source": "Acceptance",
                "author": "Synthetic reviewer",
            },
            status=201,
        )
    missing_path = f"applications/{missing['application_id']}"
    request(
        client,
        "POST",
        missing_path + "/events",
        {
            "expected_revision": 1,
            "action": "transition",
            "to_stage": "rejected",
            "occurred_at": datetime.now(UTC).isoformat(),
            "reason": "Synthetic reviewer decision after the documented experience check",
        },
        status=201,
    )
    assert request(client, "GET", path)["stage"] == "interview"
    assert request(client, "GET", missing_path)["stage"] == "rejected"
    assert (
        request(client, "GET", f"applications/{equivalent['application_id']}")["stage"]
        == "new"
    )
    print(
        "Reviewed three resume formats and verified confirmed skill, accepted equivalence, insufficient evidence and independent human decisions.",
        flush=True,
    )


def exercise(
    client,
    scan,
    expected_model,
    *,
    check_cache=False,
    check_match_cohort=False,
    check_report_provenance=False,
    check_observation_export=False,
    check_application_activity=False,
):
    request(client, "PATCH", "settings", {"display_name": "PRISM Synthetic Acceptance"})
    role = request(
        client,
        "POST",
        "vacancies",
        {
            "title": "Инженер ВК",
            "role_family": "system_design",
            "description": "Проектирование внутренних систем водоснабжения, ВК и AutoCAD.",
            "salary_min_minor": 12_000_000,
            "salary_max_minor": 15_000_000,
            "salary_currency": "RUB",
            "requirements": {
                "criteria": [],
                "applicable_stages": ["interview"],
                "reason": "synthetic fixture",
            },
        },
        status=201,
    )
    request(client, "PATCH", f"vacancies/{role['id']}", {"status": "open"})
    original = scan.read_bytes()
    uploaded = client.post(
        "/v1/imports",
        data={"kind": "resume", "vacancy_id": role["id"]},
        files={
            "files": (scan.name, original, "application/pdf"),
        },
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert uploaded.status_code == 202, uploaded.status_code
    job = uploaded.json()
    finished(client, job)
    draft = request(client, "GET", f"imports/{job['id']}/preview")
    record = draft["items"][0]
    assert record["pages"][0]["method"] == "ocr", record["issues"]
    reviewed = request(
        client,
        "POST",
        f"imports/{job['id']}/confirm",
        {
            "expected_revision": draft["revision"],
            "selected_items": [
                {
                    "item_id": record["item_id"],
                    "corrected_fields": {
                        "display_name": "Инженер Тестов",
                        "skills": "Проектирование внутренних систем водоснабжения, ВК и AutoCAD.",
                    },
                }
            ],
        },
        status=202,
    )
    item = finished(client, reviewed)["items"][0]
    assert item["application_id"] and item["document_id"]
    match = request(client, "GET", f"applications/{item['application_id']}/match")
    assert match["components"]["text"] is not None, match["component_reasons"]
    assert match["encoder_version"] and 0 <= match["components"]["text"] <= 1
    application_id = item["application_id"]
    application = request(client, "GET", f"applications/{application_id}")
    second_role = request(
        client,
        "POST",
        "vacancies",
        {
            "title": "Инженер монтажного участка",
            "role_family": "installation",
            "requirements": {
                "criteria": [],
                "applicable_stages": ["interview"],
                "reason": "synthetic fixture",
            },
        },
        status=201,
    )
    request(client, "PATCH", f"vacancies/{second_role['id']}", {"status": "open"})
    second_application = request(
        client,
        "POST",
        "applications",
        {
            "candidate_id": application["candidate_id"],
            "vacancy_id": second_role["id"],
            "source": "synthetic acceptance",
            "applied_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    second_person = request(
        client,
        "POST",
        "candidates",
        {"display_name": "Мария Синтетическая", "source": "synthetic acceptance"},
        status=201,
    )
    comparison_application = request(
        client,
        "POST",
        "applications",
        {
            "candidate_id": second_person["id"],
            "vacancy_id": role["id"],
            "source": "synthetic acceptance",
            "applied_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    pay_values = [
        {"amount_minor": amount, "currency": "RUB"}
        for amount in (12_500_000, 14_000_000)
    ]
    for identity, expectancy in zip(
        (application_id, comparison_application["id"]), pay_values, strict=True
    ):
        saved_pay = request(
            client,
            "PATCH",
            f"applications/{identity}/pay-expectation",
            {"expected_revision": 0, "expectation": expectancy},
        )
        assert saved_pay["expectation"] == expectancy and saved_pay["revision"] == 1
    comparison = client.get(
        f"/v1/vacancies/{role['id']}/compare",
        params={"ids": f"{application_id},{comparison_application['id']}"},
    )
    assert comparison.status_code == 200
    assert [row["pay_expectation"] for row in comparison.json()] == pay_values
    forecast = None
    if expected_model:
        model = request(client, "GET", "model")
        assert model["version"] == expected_model["version"], model
        assert model["dataset"] == expected_model["dataset"], model
        saved_match = request(
            client,
            "POST",
            f"applications/{application_id}/match",
            {
                "expected_revision": application["revision"],
                "reason": "Accepted synthetic evidence",
            },
            status=201,
        )
        route = f"applications/{application_id}/forecast"
        state = request(client, "GET", route)
        assert state["stage"] == "match" and state["checkpoint_token"], state
        job = request(
            client,
            "POST",
            route,
            {"checkpoint_token": state["checkpoint_token"]},
            status=202,
        )
        finished(client, job, timeout=90)
        forecast = request(client, "GET", route)["latest"]
        assert forecast["stage"] == "match" and forecast["version"] == model["version"]
        assert (
            0
            <= forecast["outputs"]["Q_lower"]
            <= forecast["outputs"]["Q"]
            <= forecast["outputs"]["Q_upper"]
            <= 1
        )
        assert forecast["explanation"]["local"]["summary"]
        request(
            client,
            "POST",
            f"applications/{application_id}/events",
            {
                "expected_revision": application["revision"],
                "action": "transition",
                "to_stage": "interview",
                "occurred_at": datetime.now(UTC).isoformat(),
                "reason": "Confirmed synthetic interview",
            },
            status=201,
        )
        assert request(client, "GET", route)["stage"] == "match"
        request(
            client,
            "POST",
            f"applications/{application_id}/assessments",
            {
                "stage": "interview",
                "occurred_at": datetime.now(UTC).isoformat(),
                "score_basis_points": 8100,
                "author": "Synthetic reviewer",
                "source": "acceptance",
            },
            status=201,
        )
        state = request(client, "GET", route)
        assert state["stage"] == "interview" and state["latest"] == forecast, state
        job = request(
            client,
            "POST",
            route,
            {"checkpoint_token": state["checkpoint_token"]},
            status=202,
        )
        finished(client, job, timeout=90)
        forecast = request(client, "GET", route)["latest"]
        assert forecast["stage"] == "interview"
        if expected_model.get("vacancy_projection_sha256"):
            staffing = forecast["staffing_estimate"]
            assert staffing["cost_rub"] > 0 and staffing["days"] > 0
            assert staffing["score"] is None and staffing["reference"] is None
        history_route = f"{route}/history"
        history_response = client.get(f"/v1/{history_route}", params={"limit": 1})
        assert history_response.status_code == 200, history_response.text
        history = history_response.json()
        assert len(history["items"]) == 1 and history["next_cursor"]
        latest_entry = history["items"][0]
        assert latest_entry["stage"] == "interview"
        assert latest_entry["outputs"] == forecast["outputs"]
        assert latest_entry["provenance"] == forecast["provenance"]
        provenance = forecast["provenance"]
        assert provenance["dataset"] == latest_entry["dataset"]
        assert provenance["feature_schema"] == expected_model["feature_schema"]
        assert provenance["match_snapshot_id"] == saved_match["id"]
        assert provenance["manifest_sha256"] == expected_model[
            "manifest_sha256"
        ].removeprefix("sha256:")
        assert latest_entry["staffing_estimate"] == forecast["staffing_estimate"]
        assert latest_entry["key_factors"]
        history_response = client.get(
            f"/v1/{history_route}",
            params={"limit": 1, "cursor": history["next_cursor"]},
        )
        assert history_response.status_code == 200, history_response.text
        previous = history_response.json()
        assert len(previous["items"]) == 1 and previous["next_cursor"] is None
        assert previous["items"][0]["stage"] == "match"
        assert (
            previous["items"][0]["provenance"]["manifest_sha256"]
            == provenance["manifest_sha256"]
        )
        assert (
            request(
                client,
                "GET",
                f"applications/{second_application['id']}/forecast/history",
            )["items"]
            == []
        )
        print(
            f"Offline approved {model['version']} forecast, local explanation and paginated history verified at match and interview.",
            flush=True,
        )
    peer = request(client, "GET", f"applications/{second_application['id']}")
    assert peer["stage"] == "new" and peer["id"] != application["id"]
    report_query = {
        "metric": "model_quality" if expected_model else "funnel",
        "from": "2026-01-01",
        "until": "2027-01-01",
        "cutoff_at": datetime.now(UTC).isoformat(),
    }
    analytics = request(client, "POST", "analytics", report_query)
    analytics_job = request(client, "POST", "analytics/jobs", report_query, status=202)
    calculated = finished(client, analytics_job)
    assert calculated["report"] == analytics
    if expected_model:
        assert (
            analytics["data_origin"] == "synthetic"
            and analytics["dataset_version"] == expected_model["dataset"]
        )
    assert analytics["series"]
    if check_application_activity:
        funnel = request(
            client, "POST", "analytics", report_query | {"metric": "funnel"}
        )
        individual = [row for row in funnel["series"] if row.get("application_id")]
        assert {row["application_id"] for row in individual} == {
            application_id,
            second_application["id"],
            comparison_application["id"],
        }
        assert any(
            row["stage"] == "interview" and row["application_id"] == application_id
            for row in individual
        )
        volume = request(
            client, "POST", "analytics", report_query | {"metric": "volume"}
        )
        applications = [row for row in volume["series"] if row.get("application_id")]
        assert len(applications) == volume["records"] == 3
        assert sum(
            row["value"] for row in volume["series"] if row["group"] == "Отклики"
        ) == len(applications)
        chart = {
            "query": json.dumps(report_query | {"metric": "volume"}),
            "chart_group": "Динамика по датам",
        }
        exported = client.get("/v1/analytics/export", params=chart | {"format": "csv"})
        assert exported.status_code == 200
        points = list(
            csv.DictReader(exported.content.decode("utf-8-sig").splitlines()[2:])
        )
        assert {row["group"] for row in points} == {"Отклики", "Закрытия вакансий"}
        assert all(not row["application_id"] for row in points)
        assert sum(
            int(row["value"]) for row in points if row["group"] == "Отклики"
        ) == len(applications)
        exported = client.get("/v1/analytics/export", params=chart | {"format": "pdf"})
        assert exported.status_code == 200
        with pymupdf.open(stream=exported.content) as pdf:
            assert len(pdf) == 1
            assert "Закрытия вакансий" in pdf[0].get_text()
        print(
            "Verified individual activity and scoped trend exports in the packaged small cohort.",
            flush=True,
        )
    if check_match_cohort:
        matching = request(
            client,
            "POST",
            "analytics",
            report_query | {"metric": "match_distribution", "vacancy_id": role["id"]},
        )
        values = {
            row["application_id"]: row["value"]
            for row in matching["series"]
            if row.get("application_id")
        }
        assert set(values) == {application_id, comparison_application["id"]}, values
        assert (
            values[application_id] is not None
            and values[comparison_application["id"]] is None
        )
        print(
            "Verified packaged match cohort: measured and unmeasured applications.",
            flush=True,
        )
    staffing = request(
        client,
        "POST",
        "analytics",
        report_query | {"metric": "vacancy_comparison", "open_vacancies_only": True},
    )
    responses = [row for row in staffing["series"] if row["key"] == "vacancy_responses"]
    assert [(row["vacancy_id"], row["value"]) for row in responses] == [
        (role["id"], 2),
        (second_role["id"], 1),
    ]
    if check_application_activity:
        observations = {
            row["application_id"]: row["vacancy_id"]
            for row in staffing["series"]
            if row["group"] == "Заявки по вакансиям"
        }
        assert observations == {
            application_id: role["id"],
            comparison_application["id"]: role["id"],
            second_application["id"]: second_role["id"],
        }
    assert (
        next(
            row
            for row in staffing["series"]
            if row["vacancy_id"] == role["id"] and row["key"] == "vacancy_salary_max"
        )["value"]
        == 150_000
    )
    print(
        "Comparisons verified for two vacancies and two candidates, including monthly pay expectations.",
        flush=True,
    )
    for kind, marker in (("csv", b"metric"), ("pdf", b"%PDF"), ("png", b"\x89PNG")):
        chart = client.get(
            "/v1/analytics/export",
            params={"format": kind, "query": json.dumps(report_query)},
        )
        content = (
            chart.content.removeprefix(b"\xef\xbb\xbf")
            if kind == "csv"
            else chart.content
        )
        assert chart.status_code == 200 and content.startswith(marker), (
            kind,
            chart.status_code,
        )
        if kind == "pdf" and check_report_provenance:
            with pymupdf.open(stream=content) as pdf:
                rendered = pdf[0].get_text()
            assert (
                "разбиение test" in rendered and expected_model["dataset"] in rendered
            )
            assert report_query["from"] not in rendered
            print(
                "Verified packaged PDF provenance and synthetic test fold.", flush=True
            )
        selected = client.get(
            "/v1/analytics/export",
            params={
                "format": kind,
                "query": json.dumps(report_query | {"metric": "vacancy_comparison"}),
                "chart_group": "Оплата",
            },
        )
        assert selected.status_code == 200, (kind, selected.status_code)
        if kind == "csv":
            assert b"vacancy_salary_max" in selected.content
            assert b"vacancy_responses" not in selected.content
        else:
            assert selected.content.startswith(marker), kind
    if check_observation_export:
        observations = {
            "query": json.dumps(
                report_query | {"metric": "stage_duration", "vacancy_id": role["id"]}
            ),
            "chart_group": "Отдельные заявки",
            "title": "Длительность по заявкам",
        }
        for kind, marker in (("csv", b"metric"), ("pdf", b"%PDF"), ("png", b"\x89PNG")):
            chart = client.get(
                "/v1/analytics/export", params=observations | {"format": kind}
            )
            content = chart.content.removeprefix(b"\xef\xbb\xbf")
            assert chart.status_code == 200 and content.startswith(marker), (
                kind,
                chart.status_code,
            )
            if kind == "csv":
                rows = list(csv.DictReader(content.decode("utf-8").splitlines()[2:]))
                assert rows and {row["application_id"] for row in rows} == {
                    application_id
                }
                assert {row["stage"] for row in rows} == {"new"}
        print(
            "Verified packaged per-application duration exports in CSV, PDF and PNG.",
            flush=True,
        )
    report = request(
        client,
        "POST",
        "exports",
        {
            "destination": "local",
            "format": "json",
            "selection": {
                "application_ids": [application_id],
                "include": ["predictions"] if forecast else [],
            },
        },
        status=202,
    )
    assert finished(client, report)["download_available"]
    exported = client.get(f"/v1/exports/{report['id']}/download")
    assert exported.status_code == 200
    if forecast:
        with ZipFile(BytesIO(exported.content)) as archive:
            outputs = [
                row["outputs"] for row in json.loads(archive.read("predictions.json"))
            ]
            assert any(row["Q"] == forecast["outputs"]["Q"] for row in outputs)
    if check_cache:
        cache = request(client, "POST", "storage/cleanup", {"older_than_days": 30})
        assert cache == {
            "removed_exports": 0,
            "removed_market_snapshots": 0,
            "pending_files": 0,
        }
        assert client.get(f"/v1/exports/{report['id']}/download").status_code == 200
        print(
            "Verified local forecast export and confirmed cache cleanup preserved the fresh export.",
            flush=True,
        )
    phrase = token_urlsafe(27)
    handle = request(
        client, "POST", "storage/password-handles", {"password": phrase}, status=201
    )
    copy = request(
        client,
        "POST",
        "storage/backups",
        {
            "destination_handle": str(uuid4()),
            "encryption_handle": handle["handle"],
        },
        status=202,
    )
    assert finished(client, copy)["download_available"]
    packed = client.get(f"/v1/storage/backups/{copy['id']}/download")
    assert packed.status_code == 200
    restored = client.post(
        "/v1/storage/restore-files",
        content=packed.content,
        headers={
            "Content-Type": "application/octet-stream",
            "Idempotency-Key": str(uuid4()),
        },
    )
    assert restored.status_code == 201, restored.status_code
    handle = request(
        client, "POST", "storage/password-handles", {"password": phrase}, status=201
    )
    recovery = request(
        client,
        "POST",
        "storage/restores",
        {
            "source_handle": restored.json()["source_handle"],
            "encryption_handle": handle["handle"],
        },
        status=202,
    )
    restored_profile = finished(client, recovery)
    assert restored_profile["restore_ready"]
    activation = request(
        client, "POST", f"storage/restores/{recovery['id']}/activate", status=202
    )
    assert finished(client, activation)["restart_required"]
    print(
        f"Local OCR confidence {record['pages'][0]['confidence']}. E5 cosine score {match['components']['text']:.4f}.",
        flush=True,
    )
    return (
        item["document_id"],
        original,
        restored_profile["profile_id"],
        application_id,
        forecast,
        second_application["id"],
    )


def check_upgrade(binary, active, profile_root, log, identity, original):
    home = profile_root.with_name(profile_root.name + "-upgrade")
    older = home / "local"
    home.mkdir(mode=0o700, exist_ok=False)
    copytree(active, older)
    database = older / "recruitment.sqlite3"
    migration = Config(ROOT / "alembic.ini")
    migration.attributes["profile_database"] = str(database)
    command.downgrade(migration, "0007")
    with connection(binary, home, log) as (client, _profile):
        assert client.get(f"/v1/documents/{identity}/content").content == original
        assert (
            request(client, "GET", "settings")["display_name"]
            == "PRISM Synthetic Acceptance"
        )
    (known_good,) = (older / "recovery").glob("before-migration-*.sqlite3")

    with closing(sqlite3.connect(database)) as restored, restored:
        restored.execute("UPDATE alembic_version SET version_num = 'future'")
    original_database = database.read_bytes()
    with log.open("ab") as diagnostics:
        failure = subprocess.run(
            [binary, "--profile-root", home],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=diagnostics,
            env=finder_environment(),
            timeout=30,
        )
    assert failure.returncode != 0
    assert database.read_bytes() == original_database
    assert len(list((older / "recovery").glob("before-migration-*.sqlite3"))) == 2
    rollback = profile_root.with_name(profile_root.name + "-rollback")
    rollback.mkdir(mode=0o700, exist_ok=False)
    copytree(older, rollback / "local")
    copy2(known_good, rollback / "local/recruitment.sqlite3")
    with connection(binary, rollback, log) as (client, _profile):
        assert client.get(f"/v1/documents/{identity}/content").content == original
        assert (
            request(client, "GET", "settings")["display_name"]
            == "PRISM Synthetic Acceptance"
        )


def check_native_start(executable, profile_root, log):
    home = profile_root.with_name(profile_root.name + "-native")
    home.mkdir(mode=0o700, exist_ok=False)
    profile = home / "local"
    with (
        log.open("ab") as diagnostics,
        subprocess.Popen(
            [
                executable,
                "--acceptance-profile-root",
                home,
                "-ApplePersistenceIgnoreState",
                "YES",
            ],
            stdin=subprocess.DEVNULL,
            stdout=diagnostics,
            stderr=diagnostics,
            env=finder_environment(),
        ) as desktop,
    ):
        try:
            deadline = time.monotonic() + 125
            while inspect_profile(profile / "recruitment.sqlite3").status != "ready":
                if desktop.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        "The native shell did not start its packaged service."
                    )
                time.sleep(0.1)
            try:
                with profile_lock(profile):
                    raise AssertionError(
                        "The packaged service did not lock its active profile."
                    )
            except RuntimeError as error:
                if "already open" not in str(error):
                    raise
        finally:
            desktop.terminate()
            try:
                desktop.wait(timeout=12)
            except subprocess.TimeoutExpired:
                desktop.kill()
                desktop.wait()
                raise RuntimeError(
                    "The native acceptance process did not exit."
                ) from None
    deadline = time.monotonic() + 12
    while True:
        try:
            with profile_lock(profile):
                return
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    "The packaged service kept the profile locked after its owner exited."
                ) from None
        time.sleep(0.1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("scan", type=Path)
    parser.add_argument("--evidence-cases", type=Path)
    parser.add_argument("--check-cache", action="store_true")
    parser.add_argument("--check-match-cohort", action="store_true")
    parser.add_argument("--check-report-provenance", action="store_true")
    parser.add_argument("--check-observation-export", action="store_true")
    parser.add_argument("--check-application-activity", action="store_true")
    args = parser.parse_args()
    app = args.application.resolve(strict=True)
    if (
        not args.run_id.isascii()
        or not args.run_id.replace("-", "").replace("_", "").isalnum()
    ):
        parser.error("Use a new ASCII run ID with hyphens or underscores.")
    profile_root = ROOT / ".local/profiles" / f"acceptance-{args.run_id}"
    profile_root.mkdir(mode=0o700, parents=True, exist_ok=False)
    log = ROOT / ".local/logs" / f"{args.run_id}-service.log"
    binary = app / "Contents/Resources/runtime/prism-api"
    manifest = json.loads((app.parent / "manifest.json").read_text())
    assert manifest["files"] == inventory(app)
    executable = app / "Contents/MacOS/prism-ai"
    assert executable.is_file()
    with connection(binary, profile_root, log) as (client, profile):
        identity, original, restored_id, application_id, forecast, peer_id = exercise(
            client,
            args.scan,
            manifest.get("prediction_model"),
            check_cache=args.check_cache,
            check_match_cohort=args.check_match_cohort,
            check_report_provenance=args.check_report_provenance,
            check_observation_export=args.check_observation_export,
            check_application_activity=args.check_application_activity,
        )
        if args.evidence_cases is not None:
            exercise_evidence_cases(client, args.evidence_cases, identity)
    with connection(binary, profile_root, log) as (client, reopened):
        assert profile != reopened and reopened == profile_root / restored_id
        loaded = client.get(f"/v1/documents/{identity}/content")
        assert loaded.status_code == 200 and loaded.content == original
        assert (
            request(client, "GET", "settings")["display_name"]
            == "PRISM Synthetic Acceptance"
        )
        assert request(client, "GET", f"applications/{peer_id}")["stage"] == "new"
        assert request(client, "GET", f"applications/{application_id}/pay-expectation")[
            "expectation"
        ] == {"amount_minor": 12_500_000, "currency": "RUB"}
        if forecast:
            assert (
                request(client, "GET", f"applications/{application_id}/forecast")[
                    "latest"
                ]
                == forecast
            )
    check_upgrade(binary, profile, profile_root, log, identity, original)
    check_native_start(executable, profile_root, log)
    with TemporaryDirectory(prefix="launch-link-", dir=ROOT / "dist") as directory:
        link = Path(directory) / app.name
        link.symlink_to(app, target_is_directory=True)
        check_native_start(
            link / "Contents/MacOS/prism-ai",
            profile_root.with_name(profile_root.name + "-symlink"),
            log,
        )
    assert manifest["files"] == inventory(app)
    assert inspect_profile(profile / "recruitment.sqlite3").status == "ready"
    print(
        "Verified frozen API, private loopback readiness, backup, restore, profile upgrade, native child lifetime, and unchanged app resources."
    )


if __name__ == "__main__":
    main()
