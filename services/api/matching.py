"""Recruiter-verified, versioned matching for one candidate and vacancy pair."""

import json
from datetime import date
from functools import cache
from hashlib import sha256
from math import fsum
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import exists, func, insert, or_, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ml.evaluation.definitions import metric_definitions
from ml.evaluation.matching import (
    EvidenceState,
    RequirementEvidence,
    Score,
    ScoreState,
    confirmed_months,
    experience_score,
    match_index,
    text_score,
)
from ml.features.professional_text import professional_text
from services.api.db.schema import (
    application,
    application_criterion_evidence,
    application_match_snapshot,
    candidate,
    candidate_skill,
    company_profile,
    resume_document,
    vacancy,
    vacancy_requirements,
)
from services.api.local_store import LocalModel, Text, engine_for, mutation, row_by_id
from services.api.operations import ApiError, IdempotencyKey, instant, now_micros
from services.api.pay_expectations import pay_view
from services.api.vacancies import Revision

router = APIRouter(prefix="/v1")
proof = application_criterion_evidence
snapshot = application_match_snapshot
Status = Literal["confirmed", "partial", "unmet", "unknown"]
STATES = {
    "confirmed": EvidenceState.CONFIRMED,
    "partial": EvidenceState.PARTIAL,
    "unmet": EvidenceState.MISMATCH,
    "unknown": EvidenceState.NEEDS_VERIFICATION,
}
PROFESSIONAL_FIELDS = (
    "role",
    "experience",
    "education",
    "skills",
    "certifications",
    "projects",
)
ENCODER_LOCK = Lock()


class Period(LocalModel):
    start: date
    end: date


class EvidenceInput(LocalModel):
    expected_revision: Revision
    expected_evidence_id: UUID | None = None
    criterion_key: Text
    status: Status
    author: Text
    source: Text
    basis: Text
    periods: list[Period] = Field(default_factory=list, max_length=50)
    document_id: UUID | None = None
    excerpt: Text | None = None

    @model_validator(mode="after")
    def valid_sources(self):
        today = date.today()
        if any(not period.start < period.end <= today for period in self.periods):
            raise ValueError("Experience periods require ordered dates in the past.")
        if bool(self.document_id) != bool(self.excerpt):
            raise ValueError("A resume excerpt requires its document.")
        return self


class SnapshotInput(LocalModel):
    expected_revision: Revision
    reason: Text


class MatchWeights(LocalModel):
    skill: Annotated[float, Field(ge=0, le=1)]
    experience: Annotated[float, Field(ge=0, le=1)]
    qualification: Annotated[float, Field(ge=0, le=1)]
    text: Annotated[float, Field(ge=0, le=1)]

    @model_validator(mode="after")
    def has_full_weight(self):
        if (
            abs(
                fsum((self.skill, self.experience, self.qualification, self.text)) - 1.0
            )
            > 1e-8
        ):
            raise ValueError("Matching weights must sum to 1.")
        return self


class MatchWeightsInput(MatchWeights):
    expected_version: Text


def _fingerprint(value):
    return sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _version_and_weights(company):
    settings = company["settings"] if company else {}
    versioned = settings.get("matching")
    if versioned is not None:
        return versioned["version"], versioned["weights"]
    default = metric_definitions()["match"]
    return default["weights_version"], default["defaults"]


def _pair(db, application_id):
    row = row_by_id(db, application, application_id)
    role = row_by_id(db, vacancy, row["vacancy_id"])
    req = (
        db.execute(
            select(vacancy_requirements).where(
                vacancy_requirements.c.vacancy_id == row["vacancy_id"],
                vacancy_requirements.c.version == row["requirements_version"],
            )
        )
        .mappings()
        .one()
    )
    return row, role, req


def _proofs(db, row):
    records = db.execute(
        select(proof)
        .where(
            proof.c.application_id == row["id"],
            proof.c.requirements_version == row["requirements_version"],
        )
        .order_by(proof.c.created_at.desc(), proof.c.id.desc())
    ).mappings()
    latest = {}
    for item in records:
        latest.setdefault(item["criterion_key"], item)
    return latest


def candidate_has_skill(candidate_id, skill: str):
    return exists().where(
        candidate_skill.c.candidate_id == candidate_id,
        candidate_skill.c.confirmation == "confirmed",
        func.prism_fold(candidate_skill.c.skill_key).contains(
            skill.casefold(), autoescape=True
        ),
    )


def application_has_skill(skill: str):
    newer = proof.alias("newer_criterion_evidence")
    latest = ~exists().where(
        newer.c.application_id == proof.c.application_id,
        newer.c.requirements_version == proof.c.requirements_version,
        newer.c.criterion_key == proof.c.criterion_key,
        or_(
            newer.c.created_at > proof.c.created_at,
            (newer.c.created_at == proof.c.created_at) & (newer.c.id > proof.c.id),
        ),
    )
    reviewed = exists().where(
        proof.c.application_id == application.c.id,
        proof.c.requirements_version == application.c.requirements_version,
        proof.c.criterion_kind == "skill",
        proof.c.status == "confirmed",
        or_(
            func.prism_fold(proof.c.criterion_key).contains(
                skill.casefold(), autoescape=True
            ),
            func.prism_fold(proof.c.criterion_label).contains(
                skill.casefold(), autoescape=True
            ),
        ),
        latest,
    )
    return or_(reviewed, candidate_has_skill(application.c.candidate_id, skill))


def _evidence_view(row):
    return {
        name: row[name]
        for name in (
            "id",
            "status",
            "basis",
            "source",
            "author",
            "document_id",
            "excerpt",
            "periods",
        )
    } | {"created_at": instant(row["created_at"])}


def _professional_resume(db, candidate_id):
    documents = db.execute(
        select(resume_document.c.id, resume_document.c.extracted_fields)
        .where(
            resume_document.c.candidate_id == candidate_id,
            resume_document.c.review_state == "confirmed",
        )
        .order_by(resume_document.c.confirmed_at.desc(), resume_document.c.id.desc())
        .limit(20)
    )
    for key, fields in documents:
        values = (fields or {}).items()
        text = professional_text(
            "\n".join(
                str(value) for name, value in values if name in PROFESSIONAL_FIELDS
            )
        )
        if text:
            return key, text
    return None, None


@cache
def _text_encoder():
    from ml.data_generation.engineering_profiles import read_yaml
    from ml.text.embeddings import CONFIG, LocalTextEncoder

    config = read_yaml(CONFIG)
    return LocalTextEncoder(config, device="cpu"), config["revision"]


def _text_component(left, right, weight):
    if not right or not left or not weight:
        return text_score(bool(right), None, None), None
    try:
        with ENCODER_LOCK:
            encoder, version = _text_encoder()
            candidate_vector = encoder.encode([left], "resume")[0]
            vacancy_vector = encoder.encode([right], "vacancy")[0]
        return text_score(
            True, candidate_vector.tolist(), vacancy_vector.tolist()
        ), version
    except (ImportError, OSError, RuntimeError, ValueError):
        return Score(None, ScoreState.UNKNOWN, "text_encoder_unavailable"), None


def _criterion_state(criterion, entry):
    status = entry["status"] if entry else "unknown"
    if criterion["kind"] != "experience":
        return status, None, None
    required = criterion.get("minimum_months")
    periods = entry["periods"] if entry else []
    months = (
        confirmed_months(
            (date.fromisoformat(p["start"]), date.fromisoformat(p["end"]))
            for p in periods
        )
        if periods
        else 0
        if status == "unmet"
        else None
    )
    score = experience_score(required, months)
    if score.value is not None:
        status = (
            "confirmed"
            if score.value == 1
            else "partial"
            if score.value > 0
            else "unmet"
        )
    elif required:
        status = "unknown"
    return status, months, score


def _public_match(result):
    return {key: value for key, value in result.items() if key != "forecast_context"}


def _forecast_context(row, role, criteria, vacancy_text):
    states = {item["status"] for item in criteria if item["mandatory"]}
    priority = ("unmet", "unknown", "partial", "confirmed")
    mandatory = next(
        (STATES[name].value for name in priority if name in states), "not_applicable"
    )
    months = [
        item["confirmed_months"]
        for item in criteria
        if item["kind"] == "experience" and item["confirmed_months"] is not None
    ]
    return {
        "role_family": role["role_family"],
        "seniority": role["seniority"],
        "channel": row["source"],
        "vacancy_text": vacancy_text,
        "mandatory_evidence": mandatory,
        "relevant_experience_months": max(months, default=None),
    }


def _evaluate(db, row, role, requirements):
    matched = _proofs(db, row)
    company = row_by_id(db, company_profile, role["company_id"])
    weight_version, weights = _version_and_weights(company)
    skills, qualifications, experiences, criteria = [], [], [], []
    for criterion in requirements["criteria"]:
        key = criterion["key"]
        entry = matched.get(key)
        status, months, experience = _criterion_state(criterion, entry)
        evidence = RequirementEvidence(
            key,
            STATES[status],
            criterion["weight"],
            criterion["mandatory"],
            (entry["id"],) if entry else (),
        )
        criteria.append(
            {
                "criterion_key": key,
                "status": status,
                "evidence_ids": list(evidence.fact_refs),
                "label": criterion["label"],
                "kind": criterion["kind"],
                "mandatory": criterion["mandatory"],
                "weight": criterion["weight"],
                "minimum_months": criterion.get("minimum_months"),
                "confirmed_months": months,
                "evidence": _evidence_view(entry) if entry else None,
            }
        )
        if criterion["kind"] == "skill":
            skills.append(evidence)
        elif criterion["kind"] == "experience":
            if experience.state != ScoreState.NOT_APPLICABLE and evidence.weight > 0:
                experiences.append((experience, evidence.weight))
        else:
            qualifications.append(evidence)
    if not experiences:
        experience = Score(None, ScoreState.NOT_APPLICABLE, "no_experience_threshold")
    elif any(score.value is None for score, _ in experiences):
        experience = Score(None, ScoreState.UNKNOWN, "experience_needs_verification")
    else:
        experience = Score(
            fsum(score.value * weight for score, weight in experiences)
            / fsum(weight for _, weight in experiences),
            ScoreState.KNOWN,
        )
    document_id, resume_text = _professional_resume(db, row["candidate_id"])
    vacancy_text = professional_text(role["description"])
    text, encoder_version = _text_component(resume_text, vacancy_text, weights["text"])
    result = match_index(
        skills=skills,
        qualifications=qualifications,
        experience=experience,
        text=text,
        weights=weights,
        weights_version=weight_version,
    )
    forecast_context = _forecast_context(row, role, criteria, vacancy_text)
    provenance = {
        "application_revision": row["revision"],
        "requirements_version": row["requirements_version"],
        "weights_version": weight_version,
        "evidence_ids": sorted(item["id"] for item in matched.values()),
        "text_document_id": document_id,
        "vacancy_text_digest": _fingerprint(vacancy_text) if vacancy_text else None,
        "encoder_version": encoder_version,
    }
    return {
        "application_id": row["id"],
        "requirements_version": row["requirements_version"],
        "score": result.index.value,
        "components": {key: score.value for key, score in result.components.items()},
        "component_reasons": {
            key: score.reason for key, score in result.components.items()
        },
        "criteria": criteria,
        "missing_reason": result.index.reason,
        "weights": weights,
        "weights_version": result.weights_version,
        "input_version": _fingerprint(
            {"matching": provenance, "forecast_context": forecast_context}
        ),
        "forecast_context": forecast_context,
        "encoder_version": encoder_version,
        "inputs": provenance,
    }


@router.get("/applications/{application_id}/match")
def get_match(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        return _public_match(_evaluate(db, *_pair(db, str(application_id))))


@router.post("/applications/{application_id}/match/evidence", status_code=201)
def confirm_match_evidence(
    request: Request,
    application_id: UUID,
    body: EvidenceInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        row, _, requirements = _pair(db, str(application_id))
        if row["archived_at"] or row["revision"] != body.expected_revision:
            raise ApiError(
                409, "revision_conflict", "Обновите заявку перед проверкой критерия."
            )
        criterion = next(
            (
                item
                for item in requirements["criteria"]
                if item["key"] == body.criterion_key
            ),
            None,
        )
        if not criterion:
            raise ApiError(
                422,
                "invalid_criterion",
                "Критерий отсутствует в текущей версии требований.",
            )
        current = _proofs(db, row).get(body.criterion_key)
        if (current["id"] if current else None) != (
            str(body.expected_evidence_id) if body.expected_evidence_id else None
        ):
            raise ApiError(
                409, "revision_conflict", "Критерий уже изменился. Обновите данные."
            )
        if body.periods and criterion["kind"] != "experience":
            raise ApiError(
                422, "invalid_periods", "Периоды указываются для критерия опыта."
            )
        if (
            criterion["kind"] == "experience"
            and criterion.get("minimum_months")
            and (body.status in {"confirmed", "partial"}) != bool(body.periods)
        ):
            raise ApiError(
                422,
                "invalid_periods",
                "Для подтверждения опыта укажите проверенные периоды.",
            )
        if body.document_id:
            document = row_by_id(db, resume_document, str(body.document_id))
            if (
                document["candidate_id"] != row["candidate_id"]
                or document["review_state"] != "confirmed"
                or body.excerpt not in (document["extracted_text"] or "")
            ):
                raise ApiError(
                    422,
                    "invalid_excerpt",
                    "Фрагмент должен быть из проверенного резюме кандидата.",
                )
        values = body.model_dump(
            mode="json", exclude={"expected_revision", "expected_evidence_id"}
        )
        saved = (
            db.execute(
                insert(proof)
                .values(
                    **values,
                    application_id=row["id"],
                    requirements_version=row["requirements_version"],
                    criterion_label=criterion["label"],
                    criterion_kind=criterion["kind"],
                    created_at=now_micros(),
                )
                .returning(proof)
            )
            .mappings()
            .one()
        )
        return _evidence_view(saved)

    return mutation(request, idempotency_key, body, write)


@router.get("/applications/{application_id}/match/history")
def list_match_snapshots(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        row_by_id(db, application, str(application_id))
        rows = db.execute(
            select(snapshot)
            .where(snapshot.c.application_id == str(application_id))
            .order_by(snapshot.c.created_at.desc(), snapshot.c.id.desc())
            .limit(50)
        ).mappings()
        return [
            {
                "id": row["id"],
                "created_at": instant(row["created_at"]),
                "reason": row["reason"],
                "match": _public_match(row["result"]),
            }
            for row in rows
        ]


@router.post("/applications/{application_id}/match", status_code=201)
def snapshot_match(
    request: Request,
    application_id: UUID,
    body: SnapshotInput,
    idempotency_key: IdempotencyKey,
):
    with engine_for(request).connect() as db:
        result = _evaluate(db, *_pair(db, str(application_id)))

    def write(db):
        row = row_by_id(db, application, str(application_id))
        matched_ids = sorted(item["id"] for item in _proofs(db, row).values())
        result_ids = sorted(
            key for item in result["criteria"] for key in item["evidence_ids"]
        )
        role = row_by_id(db, vacancy, row["vacancy_id"])
        version, _ = _version_and_weights(
            row_by_id(db, company_profile, role["company_id"])
        )
        document_id, _ = _professional_resume(db, row["candidate_id"])
        vacancy_text = professional_text(role["description"])
        if (
            row["revision"] != body.expected_revision
            or row["requirements_version"] != result["requirements_version"]
            or row["archived_at"]
            or matched_ids != result_ids
            or version != result["weights_version"]
            or _forecast_context(row, role, result["criteria"], vacancy_text)
            != result["forecast_context"]
            or document_id != result["inputs"]["text_document_id"]
            or (_fingerprint(vacancy_text) if vacancy_text else None)
            != result["inputs"]["vacancy_text_digest"]
        ):
            raise ApiError(
                409,
                "revision_conflict",
                "Данные сопоставления изменились. Обновите заявку.",
            )
        db.execute(
            sqlite_insert(snapshot)
            .values(
                application_id=row["id"],
                requirements_version=row["requirements_version"],
                reason=body.reason,
                result=result,
                fingerprint=result["input_version"],
                created_at=now_micros(),
            )
            .on_conflict_do_nothing(
                index_elements=[snapshot.c.application_id, snapshot.c.fingerprint]
            )
        )
        saved = (
            db.execute(
                select(snapshot).where(
                    snapshot.c.application_id == row["id"],
                    snapshot.c.fingerprint == result["input_version"],
                )
            )
            .mappings()
            .one()
        )
        return {
            "id": saved["id"],
            "created_at": instant(saved["created_at"]),
            "reason": saved["reason"],
            "match": _public_match(saved["result"]),
        }

    return mutation(request, idempotency_key, body, write)


@router.get("/vacancies/{vacancy_id}/compare")
def compare_matches(
    request: Request, vacancy_id: UUID, ids: Annotated[str, Query(max_length=185)]
):
    try:
        selected = list(dict.fromkeys(str(UUID(value)) for value in ids.split(",")))
        if not 2 <= len(selected) <= 5:
            raise ValueError
    except ValueError:
        raise ApiError(
            422, "invalid_comparison", "Выберите от двух до пяти заявок."
        ) from None
    with engine_for(request).connect() as db:
        results = []
        for application_id in selected:
            pair = _pair(db, application_id)
            row = pair[0]
            if row["vacancy_id"] != str(vacancy_id) or row["archived_at"]:
                raise ApiError(
                    409,
                    "invalid_comparison",
                    "Сравнить можно активные заявки одной вакансии.",
                )
            person = row_by_id(db, candidate, row["candidate_id"])
            results.append(
                {
                    "candidate_name": person["display_name"],
                    "pay_expectation": pay_view(db, application_id)["expectation"],
                    "match": _public_match(_evaluate(db, *pair)),
                }
            )
        return results


@router.get("/vacancies/{vacancy_id}/match-weights")
def get_weights(request: Request, vacancy_id: UUID):
    with engine_for(request).connect() as db:
        role = row_by_id(db, vacancy, str(vacancy_id))
        version, weights = _version_and_weights(
            row_by_id(db, company_profile, role["company_id"])
        )
        return {"version": version, "weights": weights}


@router.patch("/vacancies/{vacancy_id}/match-weights")
def update_weights(
    request: Request,
    vacancy_id: UUID,
    body: MatchWeightsInput,
    idempotency_key: IdempotencyKey,
):
    def write(db):
        role = row_by_id(db, vacancy, str(vacancy_id))
        company = row_by_id(db, company_profile, role["company_id"])
        version, _ = _version_and_weights(company)
        if body.expected_version != version:
            raise ApiError(
                409, "revision_conflict", "Веса уже изменились. Обновите настройки."
            )
        weights = body.model_dump(exclude={"expected_version"})
        current = {"weights": weights, "version": "local-" + _fingerprint(weights)[:16]}
        db.execute(
            update(company_profile)
            .where(company_profile.c.id == company["id"])
            .values(settings=company["settings"] | {"matching": current})
        )
        return current

    return mutation(request, idempotency_key, body, write)
