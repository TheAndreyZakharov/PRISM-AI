"""Asynchronous prediction over model-approved and time-bounded local facts."""

import json
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ml.artifact_io import digest
from ml.evaluation.definitions import CONFIG
from ml.evaluation.recruiting import efficiency
from ml.features.preprocessing import transform
from ml.features.stages import stage_contract
from ml.inference.bundle import load_manifest
from ml.inference.vacancy_projection import ARTIFACT, load_projections, project_vacancy
from services.api.db.schema import (
    application,
    model_artifact,
    operation_receipt,
    prediction,
)
from services.api.forecast_inputs import latest_checkpoint
from services.api.integrations.connections import (
    cloudflare_reviewed,
    credential,
    preferences,
)
from services.api.integrations.explanations import (
    CloudflareExplanation,
    Explanation,
    allowed_packet,
    local_explanation,
)
from services.api.jobs import JobExecution, _queue
from services.api.local_store import (
    Cursor,
    Limit,
    LocalModel,
    engine_for,
    micros,
    page,
    row_by_id,
)
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.settings import cloudflare_model

router = APIRouter(prefix="/v1")
APPLICATION_FORECAST = "/applications/{application_id}/forecast"
REGISTRY = CONFIG.parents[1] / "ml/artifacts"
STAGES = tuple(stage_contract()["checkpoints"])
ERRORS = {
    "model_not_installed": "Утверждённая локальная модель недоступна.",
    "model_incompatible": "Комплект модели повреждён или несовместим.",
    "checkpoint_unavailable": "Сохраните подтверждённый снимок сопоставления для заявки.",
    "checkpoint_changed": "Данные этапа изменились. Обновите карточку и повторите расчёт.",
    "unsupported_role_family": "Для этой группы вакансий прогноз не проверен.",
    "missing_professional_evidence": "Недостаточно подтверждённых профессиональных данных.",
}


class ForecastRequest(LocalModel):
    checkpoint_token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


@lru_cache(maxsize=4)
def _verified(path: Path, checksum: str):
    return load_manifest(path, approved=True)


@lru_cache(maxsize=2)
def _predictor(path: Path, checksum: str):
    from ml.inference.predictor import LocalPredictor

    return LocalPredictor(path)


def active_model():
    path = (REGISTRY / "approved").resolve()
    if (
        not path.is_relative_to(REGISTRY.resolve())
        or not (path / "manifest.json").is_file()
    ):
        return None, None, None, "model_not_installed"
    try:
        checksum = digest(path / "manifest.json")
        return path, checksum, _verified(path, checksum), None
    except (OSError, ValueError, KeyError, TypeError):
        return None, None, None, "model_incompatible"


@lru_cache(maxsize=4)
def _preprocessors(path: Path, checksum: str):
    return json.loads((path / "preprocessors.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def evaluation_report(path: Path, checksum: str):
    return json.loads((path / "final-evaluation.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def _validated_metrics(path: Path, checksum: str):
    report = evaluation_report(path, checksum)
    return {
        stage: {
            "q_mae": record["targets"]["Q"]["metrics"]["mae"],
            "interval_coverage": record["targets"]["Q"]["metrics"]["interval_coverage"],
            "r12_calibration_error": record["targets"]["R12"]["metrics"][
                "calibration_error"
            ],
            "a_calibration_error": record["targets"]["A"]["metrics"][
                "calibration_error"
            ],
        }
        for stage, record in report["stages"].items()
    }


@router.get("/model")
def model_status():
    path, checksum, manifest, reason = active_model()
    return {
        "version": manifest["version"] if manifest else None,
        "dataset": manifest["dataset"] if manifest else None,
        "metrics": _validated_metrics(path, checksum) if manifest else {},
        "unavailable": ERRORS[reason] if reason else None,
    }


def _domain_reason(path, checksum, snapshot):
    if snapshot is None:
        return "checkpoint_unavailable"
    state = _preprocessors(path, checksum)[snapshot.stage]
    values = transform(snapshot, state)
    if values["categorical"]["vacancy_family"] < 2:
        return "unsupported_role_family"
    if not values["text"]["resume_text"] and all(
        values["missing"][field]
        for field in (
            "relevant_experience_months",
            "skill_score",
            "qualification_score",
        )
    ):
        return "missing_professional_evidence"
    return None


def _signature(snapshot, match_id, checksum):
    return sha256(
        json.dumps(
            {
                "features": snapshot.features,
                "cutoff": snapshot.cutoff.isoformat(),
                "stage": snapshot.stage,
                "match": match_id,
                "model": checksum,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()


_PROVENANCE_COLUMNS = (
    model_artifact.c.data_version,
    model_artifact.c.feature_schema_version,
    model_artifact.c.manifest_sha256,
    prediction.c.input_snapshot["match_snapshot_id"]
    .as_string()
    .label("match_snapshot_id"),
)


def _forecast_provenance(row):
    return {
        "dataset": row["data_version"],
        "feature_schema": row["feature_schema_version"],
        "manifest_sha256": row["manifest_sha256"],
        "match_snapshot_id": row["match_snapshot_id"],
    }


def _latest_prediction(db, app_id):
    row = (
        db.execute(
            select(prediction, model_artifact.c.version, *_PROVENANCE_COLUMNS)
            .join(model_artifact, prediction.c.model_artifact_id == model_artifact.c.id)
            .where(prediction.c.application_id == app_id)
            .order_by(prediction.c.cutoff_at.desc(), prediction.c.created_at.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return None
    return {
        "id": row["id"],
        "stage": STAGES[row["checkpoint"] - 1],
        "version": row["version"],
        "provenance": _forecast_provenance(row),
        "cutoff": instant(row["cutoff_at"]),
        "created_at": instant(row["created_at"]),
        "outputs": {
            key: value
            for key, value in row["outputs"].items()
            if key != "staffing_estimate"
        },
        "staffing_estimate": row["outputs"].get("staffing_estimate"),
        "explanation": row["explanation"],
        "requirements_version": row["requirements_version"],
    }


@router.get(APPLICATION_FORECAST)
def forecast_status(request: Request, application_id: UUID):
    app_id = str(application_id)
    path, checksum, manifest, error = active_model()
    with engine_for(request).connect() as db:
        row = row_by_id(db, application, app_id)
        latest = _latest_prediction(db, app_id)
        snapshot, match_id = (
            latest_checkpoint(db, row, now_micros()) if not error else (None, None)
        )
    reason = error or _domain_reason(path, checksum, snapshot)
    return {
        "model_version": manifest["version"] if manifest else None,
        "stage": snapshot.stage if snapshot else None,
        "cutoff": snapshot.cutoff.isoformat() if snapshot else None,
        "checkpoint_token": _signature(snapshot, match_id, checksum)
        if snapshot
        else None,
        "unavailable": ERRORS.get(reason) if reason else None,
        "latest": latest,
        "cloudflare_available": cloudflare_reviewed(preferences(request)),
    }


@router.get(f"{APPLICATION_FORECAST}/history")
def forecast_history(
    request: Request, application_id: UUID, limit: Limit = 20, cursor: Cursor = None
):
    app_id = str(application_id)
    query = (
        select(
            prediction.c.id,
            prediction.c.checkpoint,
            prediction.c.created_at,
            prediction.c.cutoff_at,
            prediction.c.outputs,
            prediction.c.explanation,
            prediction.c.requirements_version,
            model_artifact.c.version,
            *_PROVENANCE_COLUMNS,
        )
        .join(model_artifact, prediction.c.model_artifact_id == model_artifact.c.id)
        .where(prediction.c.application_id == app_id)
    )

    def summary(row):
        explanation = row["explanation"] or {}
        contributions = explanation.get("attribution", {}).get("contributions", {})
        strongest = sorted(contributions.items(), key=lambda item: -abs(item[1]))[:3]
        return {
            "id": row["id"],
            "stage": STAGES[row["checkpoint"] - 1],
            "version": row["version"],
            "dataset": row["data_version"],
            "provenance": _forecast_provenance(row),
            "cutoff": instant(row["cutoff_at"]),
            "created_at": instant(row["created_at"]),
            "outputs": {
                key: value
                for key, value in row["outputs"].items()
                if key != "staffing_estimate"
            },
            "staffing_estimate": row["outputs"].get("staffing_estimate"),
            "key_factors": dict(strongest),
            "requirements_version": row["requirements_version"],
        }

    with engine_for(request).connect() as db:
        row_by_id(db, application, app_id)
        return page(
            db,
            query,
            prediction.c.cutoff_at,
            prediction.c.id,
            descending=True,
            limit=limit,
            cursor=cursor,
            scope=("forecast_history", app_id),
            present=summary,
        )


@router.post(APPLICATION_FORECAST, status_code=202)
def calculate_forecast(
    request: Request,
    application_id: UUID,
    body: ForecastRequest,
    idempotency_key: IdempotencyKey,
):
    app_id = str(application_id)
    path, checksum, manifest, reason = active_model()
    if reason:
        raise ApiError(409, reason, ERRORS[reason])
    with engine_for(request).connect() as db:
        row = row_by_id(db, application, app_id)
        snapshot, match_id = latest_checkpoint(db, row, now_micros())
        if snapshot is None or row["archived_at"] is not None:
            raise ApiError(
                409, "checkpoint_unavailable", ERRORS["checkpoint_unavailable"]
            )
    if reason := _domain_reason(path, checksum, snapshot):
        raise ApiError(422, reason, ERRORS[reason])
    token = _signature(snapshot, match_id, checksum)
    if token != body.checkpoint_token:
        raise ApiError(409, "checkpoint_changed", ERRORS["checkpoint_changed"])
    return _queue(request).enqueue(
        "prediction",
        idempotency_key,
        {
            "application_id": app_id,
            "cutoff": micros(snapshot.cutoff),
            "stage": snapshot.stage,
            "token": token,
            "match_id": match_id,
            "requirements_version": row["requirements_version"],
            "model_version": manifest["version"],
            "manifest_sha256": checksum,
        },
    )


def _guarded_snapshot(db, args, checksum):
    row = row_by_id(db, application, args["application_id"])
    snapshot, match_id = latest_checkpoint(db, row, args["cutoff"])
    if (
        not snapshot
        or row["archived_at"] is not None
        or args["requirements_version"] != row["requirements_version"]
        or _signature(snapshot, match_id, checksum) != args["token"]
    ):
        raise ApiError(409, "checkpoint_changed", ERRORS["checkpoint_changed"])
    return row, snapshot


def _staffing_estimate(path, checksum, manifest, snapshot, vacancy_id, quality, engine):
    artifact = manifest.get("vacancy_artifact", f"../{ARTIFACT}")
    if not (path / artifact).is_dir():
        return None
    from services.api.analytics import AnalyticsQuery, staffing_reference

    try:
        models = load_projections(path, manifest["files"]["final-evaluation.json"])
        cost, days = project_vacancy(
            models, snapshot, _preprocessors(path, checksum)[snapshot.stage]
        )
        day = snapshot.cutoff.date()
        query = AnalyticsQuery.model_validate(
            {
                "metric": "efficiency",
                "from": day - timedelta(days=366),
                "until": day + timedelta(days=1),
                "cutoff_at": snapshot.cutoff,
            }
        )
        with engine.connect() as db:
            reference = staffing_reference(
                db,
                query,
                vacancy_id,
                snapshot.features["vacancy_family"],
                snapshot.features["vacancy_seniority"],
            )
        result = efficiency(quality, Decimal(str(cost)), days, reference)
    except (KeyError, OSError, TypeError, ValueError):
        return None
    return {
        "cost_rub": cost,
        "days": days,
        "score": result.score,
        "reference": {
            "cost_rub": float(reference.cost_rub),
            "days": reference.days,
            "level": reference.level,
            "records": reference.n,
        }
        if reference
        else None,
    }


def run_forecast(execution: JobExecution, args: dict):
    path, checksum, manifest, error = active_model()
    if error or checksum != args["manifest_sha256"]:
        raise ApiError(409, "model_incompatible", ERRORS["model_incompatible"])
    with execution.engine.connect() as db:
        row, snapshot = _guarded_snapshot(db, args, checksum)
    if not execution.progress(0, 1):
        return {}
    result = _predictor(path, checksum).predict(snapshot)
    if result["status"] != "available":
        reason = result["reason"]
        raise ApiError(422, reason, ERRORS[reason])
    outputs = result["prediction"]
    staffing = _staffing_estimate(
        path,
        checksum,
        manifest,
        snapshot,
        row["vacancy_id"],
        outputs["Q"],
        execution.engine,
    )
    attribution = result["attribution"]
    packet = allowed_packet(
        snapshot.stage,
        snapshot.features["vacancy_family"],
        snapshot.features,
        outputs,
        attribution["contributions"],
    )
    explanation = local_explanation(packet).model_dump(mode="json")
    inputs = {
        "schema": manifest["feature_schema"],
        "manifest_sha256": checksum,
        "match_snapshot_id": args["match_id"],
        "token": args["token"],
        "scalars": {
            key: value
            for key, value in snapshot.features.items()
            if not key.endswith("_text")
        },
        "text_sha256": {
            key: sha256(value.encode("utf-8")).hexdigest()
            for key, value in snapshot.features.items()
            if key.endswith("_text") and value
        },
    }

    def save(db):
        _guarded_snapshot(db, args, checksum)
        values = {
            "name": "prism-recruitment",
            "version": manifest["version"],
            "feature_schema_version": manifest["feature_schema"],
            "data_version": manifest["dataset"],
            "manifest_sha256": checksum.removeprefix("sha256:"),
            "manifest_key": "ml/artifacts/" + manifest["version"] + "/manifest.json",
            "registered_at": now_micros(),
        }
        db.execute(
            sqlite_insert(model_artifact)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[model_artifact.c.name, model_artifact.c.version]
            )
        )
        model = (
            db.execute(
                select(model_artifact).where(
                    model_artifact.c.name == values["name"],
                    model_artifact.c.version == values["version"],
                )
            )
            .mappings()
            .one()
        )
        if model["manifest_sha256"] != values["manifest_sha256"]:
            raise ApiError(409, "model_incompatible", ERRORS["model_incompatible"])
        identity = db.execute(
            insert(prediction)
            .values(
                application_id=row["id"],
                vacancy_id=row["vacancy_id"],
                requirements_version=row["requirements_version"],
                model_artifact_id=model["id"],
                checkpoint=STAGES.index(snapshot.stage) + 1,
                cutoff_at=micros(snapshot.cutoff),
                created_at=now_micros(),
                input_snapshot=inputs,
                outputs=outputs | {"staffing_estimate": staffing}
                if staffing
                else outputs,
                uncertainty={
                    "Q_lower": outputs["Q_lower"],
                    "Q_upper": outputs["Q_upper"],
                },
                explanation={
                    "local": explanation,
                    "attribution": attribution,
                    "preview": packet,
                },
            )
            .returning(prediction.c.id)
        ).scalar_one()
        return {"resource_id": identity, "succeeded": 1}

    execution.finish({}, save)
    return {}


class ExplainForecastRequest(LocalModel):
    application_id: UUID
    forecast_id: UUID
    confirm_preview: Annotated[bool, Field(strict=True)]


@router.post("/integrations/cloudflare/explain")
def explain_forecast(
    request: Request, body: ExplainForecastRequest, idempotency_key: IdempotencyKey
):
    if body.confirm_preview is not True:
        raise ApiError(
            422, "forecast_preview_required", "Сначала подтвердите отправляемые поля."
        )
    config = preferences(request)
    if not cloudflare_reviewed(config):
        raise ApiError(
            409,
            "gateway_privacy_not_verified",
            "Подтвердите настройки конфиденциальности Cloudflare.",
        )
    account, gateway = config["cloudflare_account_id"], config["cloudflare_gateway_id"]
    auth = credential(request, f"{account}/{gateway}")
    forecast_id, app_id = str(body.forecast_id), str(body.application_id)
    engine = engine_for(request)

    def query():
        return select(prediction).where(
            prediction.c.id == forecast_id, prediction.c.application_id == app_id
        )

    fingerprint = sha256(
        f"cloudflare:{app_id}:{forecast_id}:{cloudflare_model(config)}".encode()
    ).hexdigest()
    pending = {"application_id": app_id, "forecast_id": forecast_id}
    with engine.begin() as db:
        saved = db.execute(query()).mappings().one_or_none()
        if not saved:
            raise ApiError(404, "forecast_missing", "Прогноз не найден.")
        details = saved["explanation"]
        admitted = db.execute(
            sqlite_insert(operation_receipt)
            .values(
                idempotency_key=idempotency_key,
                fingerprint=fingerprint,
                created_at=now_micros(),
                response=pending,
            )
            .on_conflict_do_nothing(
                index_elements=[operation_receipt.c.idempotency_key]
            )
        ).rowcount
        if not admitted:
            old = (
                db.execute(
                    select(operation_receipt).where(
                        operation_receipt.c.idempotency_key == idempotency_key
                    )
                )
                .mappings()
                .one()
            )
            if old["fingerprint"] != fingerprint:
                raise ApiError(
                    409,
                    "idempotency_conflict",
                    "Ключ уже использован для другого запроса.",
                )
            if answer := (old["response"] or {}).get("answer"):
                return answer
            raise ApiError(
                409,
                "explanation_pending",
                "Запрос уже был отправлен. Для повтора подтвердите отправку заново.",
            )
    local = Explanation.model_validate(details["local"])
    model = cloudflare_model(config)
    generated = CloudflareExplanation(account, gateway, auth, model).explain(
        details["preview"], local
    )
    answer = {
        "source": generated.source,
        "model": model,
        "forecast_id": forecast_id,
        "generated_at": instant(now_micros()),
        "fallback_reason": generated.fallback_reason,
        "explanation": generated.explanation.model_dump(mode="json"),
    }
    with engine.begin() as db:
        current = db.execute(query()).mappings().one_or_none()
        if not current:
            raise ApiError(404, "forecast_missing", "Прогноз больше не доступен.")
        if generated.source == "cloudflare":
            db.execute(
                update(prediction)
                .where(
                    prediction.c.id == forecast_id,
                    prediction.c.application_id == app_id,
                )
                .values(explanation=current["explanation"] | {"cloudflare": answer})
            )
        db.execute(
            update(operation_receipt)
            .where(operation_receipt.c.idempotency_key == idempotency_key)
            .values(response=pending | {"answer": answer})
        )
    return answer
