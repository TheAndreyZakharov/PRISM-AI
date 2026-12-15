from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient

from ml.evaluation.recruiting import Reference, efficiency
from services.api import analytics as analytics_api
from services.api import forecasts
from services.api.chart_export import image_report
from services.api.db.profile import prepare_database
from services.api.integrations import connections, explanations
from services.api.integrations.http import JsonReply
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
        expected_dataset = manifest["dataset"]
    else:
        expected_dataset = "synthetic-v1"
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
    _, active_checksum, active_manifest, _ = forecasts.active_model()
    assert prediction["provenance"] == {
        "dataset": active_manifest["dataset"],
        "feature_schema": active_manifest["feature_schema"],
        "manifest_sha256": active_checksum.removeprefix("sha256:"),
        "match_snapshot_id": match["id"],
    }
    history = send(api, "GET", f"{route}/history")["items"]
    assert history[0]["provenance"] == prediction["provenance"]
    if use_real_bundle:
        assert (
            0
            <= prediction["outputs"]["Q_lower"]
            <= prediction["outputs"]["Q"]
            <= prediction["outputs"]["Q_upper"]
            <= 1
        )
        projection = prediction["staffing_estimate"]
        assert projection["cost_rub"] > 0 and projection["days"] > 0
        assert projection["score"] is None and projection["reference"] is None
        reference = Reference(Decimal(50_000), 20, "family_level", 30)
        measured = efficiency(
            prediction["outputs"]["Q"],
            Decimal(str(projection["cost_rub"])),
            projection["days"],
            reference,
        )
        with monkeypatch.context() as patch:
            patch.setattr(analytics_api, "staffing_reference", lambda *_: reference)
            active_path, active_hash, active_manifest, _ = forecasts.active_model()
            with app.state.jobs.engine.connect() as db:
                row = forecasts.row_by_id(db, forecasts.application, record["id"])
                snapshot, _ = forecasts.latest_checkpoint(
                    db, row, forecasts.now_micros()
                )
            projected = forecasts._staffing_estimate(
                active_path,
                active_hash,
                active_manifest,
                snapshot,
                role["id"],
                prediction["outputs"]["Q"],
                app.state.jobs.engine,
            )
        assert projected["score"] == pytest.approx(measured.score)
        assert projected["reference"] == {
            "cost_rub": 50_000,
            "days": 20,
            "level": "family_level",
            "records": 30,
        }
    else:
        assert prediction["outputs"]["Q"] == pytest.approx(0.68)
        assert prediction["staffing_estimate"] is None
    if use_real_bundle:
        analytics = send(
            api,
            "POST",
            "analytics",
            {
                "metric": "model_quality",
                "from": "2026-01-01",
                "until": "2026-12-31",
                "cutoff_at": datetime.now(UTC).isoformat(),
                "stage": "new",
                "model_version": version,
            },
        )
        assert analytics["data_origin"] == "synthetic"
        assert analytics["dataset_version"] == expected_dataset
        assert f"набор {expected_dataset} · разбиение test" in analytics["reason"]
        assert f"выпуск генератора {expected_dataset}" in analytics["reason"]
        assert all(item["group"] == "Сопоставление" for item in analytics["series"])
        quality = next(
            item for item in analytics["series"] if item["key"] == "MAE качества Q"
        )
        assert quality["records"] > 1000 and 0 < quality["value"] < 0.2
        exported = image_report(analytics, "Оценка модели", "pdf", 0)
        with pymupdf.open(stream=exported) as pdf:
            text = pdf[0].get_text()
        assert "разбиение test" in text
        assert f"выпуск генератора {expected_dataset}" in text
        assert analytics["query"]["from"] not in text
    assert prediction["explanation"]["local"]["summary"]
    reopened = TestClient(
        create_app(database, "forecast-session"), base_url="http://127.0.0.1"
    )
    assert send(reopened, "GET", route)["latest"] == prediction

    if not use_real_bundle:
        calls = []
        token = "Bearer fixture-token"
        headers = {
            "Authorization": "Bearer forecast-session",
            "X-PRISM-Integration-Authorization": token,
            "X-PRISM-Integration-Target": "fixture-account/fixture-gateway",
            "Idempotency-Key": str(uuid4()),
        }
        send(
            api,
            "PATCH",
            "settings",
            {
                "cloudflare_enabled": True,
                "cloudflare_account_id": "fixture-account",
                "cloudflare_gateway_id": "fixture-gateway",
            },
        )
        monkeypatch.setattr(
            connections,
            "request_json",
            lambda *args, **kwargs: JsonReply(
                200, {"choices": [{"message": {"content": '{"status":"ok"}'}}]}
            ),
        )

        def fake_cloud(url, **kwargs):
            assert kwargs["headers"]["Authorization"] == token
            calls.append(kwargs["body"])
            return JsonReply(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": (
                                    '{"summary":"Пояснение","positive_evidence":[{"text":"Навыки",'
                                    '"evidence_ids":["f1"]}],"concerns":[],"missing_information":[],'
                                    '"caveat":"Решение принимает специалист"}'
                                )
                            }
                        }
                    ]
                },
            )

        monkeypatch.setattr(explanations, "request_json", fake_cloud)
        assert not send(api, "GET", route)["cloudflare_available"]
        confirm = {
            "application_id": record["id"],
            "forecast_id": prediction["id"],
            "confirm_preview": True,
        }
        endpoint = "/v1/integrations/cloudflare/explain"
        assert api.post(endpoint, json=confirm, headers=headers).status_code == 409
        assert (
            api.post(
                "/v1/integrations/cloudflare/check",
                json={"confirm_gateway_privacy": True},
                headers=headers,
            ).status_code
            == 200
        )
        assert send(api, "GET", route)["cloudflare_available"]
        assert (
            api.post(
                endpoint, json=confirm | {"confirm_preview": False}, headers=headers
            ).status_code
            == 422
        )
        assert calls == []
        explained = api.post(endpoint, json=confirm, headers=headers)
        assert explained.status_code == 200, explained.text
        assert (
            api.post(endpoint, json=confirm, headers=headers).json() == explained.json()
        )
        assert explained.json()["source"] == "cloudflare"
        assert explained.json()["forecast_id"] == prediction["id"]
        assert len(calls) == 1
        assert (
            send(api, "GET", route)["latest"]["explanation"]["cloudflare"]
            == explained.json()
        )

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
