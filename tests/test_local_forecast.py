from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.api import forecasts
from services.api.db.profile import prepare_database
from services.api.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("use_real_bundle", [False, True])
def test_local_forecast_uses_confirmed_stage_and_persists_after_reopening(
    tmp_path, monkeypatch, use_real_bundle
):
    class Predictor:
        def predict(self, snapshot):
            assert snapshot.features.get("resume_text") is None
            assert snapshot.features["vacancy_family"] == "system_design"
            assert snapshot.features["skill_score"] == 1.0
            return {
                "status": "available",
                "prediction": {
                    "P": 0.65,
                    "R12": 0.7,
                    "A": 0.75,
                    "V": 0.55,
                    "Q": 0.68,
                    "Q_lower": 0.4,
                    "Q_upper": 0.96,
                },
                "attribution": {
                    "reference_q": 0.58,
                    "prediction_q": 0.68,
                    "contributions": {"skill_score": 0.1},
                },
            }

    version, checksum = "synthetic-approved", "sha256:" + "1" * 64
    if use_real_bundle:
        _, _, manifest, problem = forecasts.active_model()
        if problem:
            pytest.skip("Approved local Git LFS bundle is unavailable")
        version = manifest["version"]
    else:
        monkeypatch.setattr(
            forecasts,
            "active_model",
            lambda: (
                tmp_path,
                checksum,
                {
                    "version": version,
                    "dataset": "synthetic-v1",
                    "feature_schema": "stage_features_v1",
                },
                None,
            ),
        )
        monkeypatch.setattr(
            forecasts,
            "_domain_reason",
            lambda *args: "checkpoint_unavailable" if args[-1] is None else None,
        )
        monkeypatch.setattr(forecasts, "_predictor", lambda *args: Predictor())
    database = prepare_database(tmp_path, ROOT / "alembic.ini")

    def send(api, method, path, body=None, status=200):
        result = api.request(
            method,
            "/v1/" + path,
            json=body,
            headers={
                "Authorization": "Bearer forecast-session",
                "Idempotency-Key": str(uuid4()),
            },
        )
        assert result.status_code == status, result.text
        return result.json()

    app = create_app(database, "forecast-session")
    api = TestClient(app, base_url="http://127.0.0.1")
    role = send(
        api,
        "POST",
        "vacancies",
        {
            "title": "Инженер ВК",
            "role_family": "system_design",
            "description": "Проектирование систем водоснабжения.",
            "requirements": {
                "criteria": [
                    {
                        "key": "design",
                        "label": "Проектирование",
                        "kind": "skill",
                        "mandatory": True,
                        "weight": 1,
                    }
                ],
                "applicable_stages": ["screening", "interview"],
                "reason": "Синтетическая проверка",
            },
        },
        201,
    )
    send(api, "PATCH", f"vacancies/{role['id']}", {"status": "open"})
    candidate = send(
        api,
        "POST",
        "candidates",
        {"display_name": "Синтетический кандидат", "source": "fixture"},
        201,
    )
    record = send(
        api,
        "POST",
        "applications",
        {
            "candidate_id": candidate["id"],
            "vacancy_id": role["id"],
            "source": "fixture",
            "applied_at": datetime.now(UTC).isoformat(),
        },
        201,
    )
    path = f"applications/{record['id']}"
    route = f"{path}/forecast"
    assert send(api, "GET", route)["checkpoint_token"] is None
    send(
        api,
        "POST",
        f"{path}/match/evidence",
        {
            "expected_revision": record["revision"],
            "criterion_key": "design",
            "status": "confirmed",
            "author": "Проверяющий",
            "source": "fixture",
            "basis": "Синтетический факт",
            "periods": [],
        },
        201,
    )
    match = send(
        api,
        "POST",
        f"{path}/match",
        {"expected_revision": record["revision"], "reason": "Оценка"},
        201,
    )
    assert "forecast_context" not in match["match"]
    state = send(api, "GET", route)
    assert state["stage"] == "match"
    job = send(api, "POST", route, {"checkpoint_token": state["checkpoint_token"]}, 202)
    assert app.state.jobs.process_one()
    assert send(api, "GET", f"jobs/{job['id']}")["state"] == "completed"
    prediction = send(api, "GET", route)["latest"]
    assert prediction["version"] == version
    if use_real_bundle:
        assert (
            0
            <= prediction["outputs"]["Q_lower"]
            <= prediction["outputs"]["Q"]
            <= prediction["outputs"]["Q_upper"]
            <= 1
        )
    else:
        assert prediction["outputs"]["Q"] == pytest.approx(0.68)
    assert prediction["explanation"]["local"]["summary"]
    reopened = TestClient(
        create_app(database, "forecast-session"), base_url="http://127.0.0.1"
    )
    assert send(reopened, "GET", route)["latest"] == prediction

    send(
        api,
        "POST",
        f"{path}/events",
        {
            "expected_revision": record["revision"],
            "action": "transition",
            "occurred_at": datetime.now(UTC).isoformat(),
            "to_stage": "screening",
            "reason": "Начало просмотра",
        },
        201,
    )
    assert send(api, "GET", route)["stage"] == "match"
    send(
        api,
        "POST",
        f"{path}/assessments",
        {
            "stage": "screening",
            "score_basis_points": 7300,
            "occurred_at": datetime.now(UTC).isoformat(),
            "source": "fixture",
            "author": "Проверяющий",
        },
        201,
    )
    send(
        api,
        "POST",
        f"{path}/events",
        {
            "expected_revision": record["revision"] + 1,
            "action": "transition",
            "occurred_at": datetime.now(UTC).isoformat(),
            "to_stage": "interview",
            "reason": "Просмотр завершён",
        },
        201,
    )
    assert send(api, "GET", route)["stage"] == "screening"
    send(api, "POST", route, {"checkpoint_token": state["checkpoint_token"]}, 409)
    send(
        api,
        "POST",
        f"{path}/assessments",
        {
            "stage": "interview",
            "score_basis_points": 8300,
            "occurred_at": datetime.now(UTC).isoformat(),
            "source": "fixture",
            "author": "Проверяющий",
        },
        201,
    )
    state = send(api, "GET", route)
    assert state["stage"] == "interview"
    send(
        api,
        "POST",
        f"{path}/events",
        {
            "expected_revision": record["revision"] + 2,
            "action": "transition",
            "occurred_at": datetime.now(UTC).isoformat(),
            "to_stage": "offer",
            "reason": "Предложение отправлено",
        },
        201,
    )
    assert send(api, "GET", route)["stage"] == "offer"
    assert send(api, "GET", route)["latest"]["stage"] == "match"
