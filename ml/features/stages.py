"""Build prediction snapshots using facts confirmed at each application checkpoint."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache

import yaml

from ml.evaluation.definitions import CONFIG, utc
from ml.features.professional_text import professional_text

CONTRACT = CONFIG / "stage_features_v1.yml"
Row = Mapping[str, object]


@cache
def stage_contract() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@cache
def available_features(stage: str) -> dict:
    contract = stage_contract()
    stages = list(contract["checkpoints"])
    if stage not in stages:
        raise ValueError(f"Unknown prediction stage: {stage}.")
    return {
        field: rule
        for field, rule in contract["features"].items()
        if stages.index(rule["available_from"]) <= stages.index(stage)
    }


@dataclass(frozen=True, slots=True)
class ApplicationEvidence:
    application: Row
    candidate: Row
    vacancy: Row
    matches: Sequence[Row]
    documents: Sequence[Row]
    events: Sequence[Row]
    offers: Sequence[Row]


@dataclass(frozen=True, slots=True)
class StageSnapshot:
    application_id: str
    stage: str
    cutoff: datetime
    sequence: int
    features: dict[str, object]


def _confirmed(row: Row, cutoff: datetime, field="available_at") -> bool:
    value = row.get(field)
    return value is not None and utc(value) <= cutoff


def _event_key(event: Row) -> tuple[datetime, int]:
    return utc(event["available_at"]), event["sequence"]


def _scope(evidence: ApplicationEvidence) -> None:
    app = evidence.application
    if (
        evidence.candidate["candidate_id"] != app["candidate_id"]
        or evidence.vacancy["vacancy_id"] != app["vacancy_id"]
    ):
        raise ValueError("The candidate and vacancy must belong to the application.")
    for entries in (evidence.events, evidence.matches, evidence.offers):
        if any(row["application_id"] != app["application_id"] for row in entries):
            raise ValueError("Application evidence belongs to a different application.")


def _ready(
    rule: str,
    checkpoint: Row,
    offer: Row | None,
) -> bool:
    match rule:
        case "confirmed_match":
            return True
        case "screening_decision":
            return checkpoint.get("result") in {"passed", "failed"}
        case "observed_score":
            return (
                checkpoint.get("score_state") == "observed"
                and checkpoint.get("score") is not None
            )
        case "sent_offer":
            return offer is not None
        case _:
            raise ValueError(f"Unknown feature checkpoint requirement: {rule}.")


def _visible_match(evidence: ApplicationEvidence, cutoff: datetime) -> Row | None:
    if not all(
        _confirmed(record, cutoff)
        for record in (
            evidence.application,
            evidence.candidate,
            evidence.vacancy,
        )
    ):
        return None
    return max(
        (
            row
            for row in evidence.matches
            if _confirmed(row, cutoff) and _confirmed(row, cutoff, "cutoff_at")
        ),
        key=lambda row: (
            utc(row["available_at"]),
            utc(row["cutoff_at"]),
            row["requirement_version"],
        ),
        default=None,
    )


def _document(
    evidence: ApplicationEvidence,
    matching: Row,
    cutoff: datetime,
    side: str,
) -> str | None:
    document_id = matching.get(f"{side}_document_id")
    owner_field = f"{side}_id"
    kind = "resume" if side == "candidate" else "vacancy"
    return next(
        (
            professional_text(doc.get("text"))
            for doc in evidence.documents
            if document_id is not None
            and doc["document_id"] == document_id
            and doc.get(owner_field) == evidence.application[owner_field]
            and doc["document_type"] == kind
            and doc["text_state"] == "present"
            and _confirmed(doc, cutoff)
        ),
        None,
    )


def _known_offer(
    offers: Sequence[Row], sent: Row | None, cutoff: datetime
) -> Row | None:
    if sent is None:
        return None
    return next(
        (
            offer
            for offer in offers
            if offer["sent_at"] == sent["occurred_at"]
            and offer["sent_available_at"] == sent["available_at"]
            and _confirmed(offer, cutoff, "sent_available_at")
        ),
        None,
    )


def _offer_ratio(offer: Row | None, vacancy: Row) -> float | None:
    if not offer or offer.get("salary_currency") != vacancy.get("salary_currency"):
        return None
    minimum = vacancy.get("salary_min_minor")
    maximum = vacancy.get("salary_max_minor")
    salary = offer.get("salary_minor")
    if minimum is None or maximum is None or salary is None or minimum + maximum <= 0:
        return None
    return 2 * salary / (minimum + maximum)


def _features(evidence, matching, facts, offer, cutoff):
    earlier_screen = facts.get("screening_result", {})
    earlier_assessment = facts.get("assessment_result", {})
    earlier_interview = facts.get("interview_result", {})
    return {
        "vacancy_family": evidence.vacancy.get("role_family"),
        "vacancy_seniority": evidence.vacancy.get("seniority"),
        "vacancy_headcount": evidence.vacancy.get("headcount"),
        "total_experience_months": evidence.candidate.get("total_experience_months"),
        "relevant_experience_months": evidence.candidate.get(
            "relevant_experience_months"
        ),
        "skill_score": matching.get("skill_score"),
        "experience_score": matching.get("experience_score"),
        "qualification_score": matching.get("qualification_score"),
        "text_score": matching.get("text_score"),
        "match_score": matching.get("match_score"),
        "mandatory_evidence": matching.get("mandatory_evidence"),
        "resume_text": _document(evidence, matching, cutoff, "candidate"),
        "vacancy_text": _document(evidence, matching, cutoff, "vacancy"),
        "application_channel": evidence.application.get("channel"),
        "screening_result": earlier_screen.get("result"),
        "assessment_score": (
            earlier_assessment.get("score")
            if earlier_assessment.get("score_state") == "observed"
            else None
        ),
        "assessment_evidence": (
            "not_applicable"
            if "assessment_skipped" in facts
            else earlier_assessment.get("score_state", "not_reached")
        ),
        "interview_score": (
            earlier_interview.get("score")
            if earlier_interview.get("score_state") == "observed"
            else None
        ),
        "interview_evidence": earlier_interview.get("score_state", "not_reached"),
        "offer_to_vacancy_midpoint": _offer_ratio(offer, evidence.vacancy),
    }


def stage_snapshots(
    evidence: ApplicationEvidence, as_of: datetime
) -> tuple[StageSnapshot, ...]:
    """Return the available checkpoints in order for training and live inference."""
    _scope(evidence)
    as_of = utc(as_of)
    events = sorted(
        (row for row in evidence.events if _confirmed(row, as_of)), key=_event_key
    )
    checkpoints = {
        rule["event"]: (stage, rule["requires"])
        for stage, rule in stage_contract()["checkpoints"].items()
    }
    facts, snapshots = {}, {}
    for event in events:
        event_type = event["event_type"]
        facts[event_type] = event
        if event_type not in checkpoints:
            continue
        stage, requires = checkpoints[event_type]
        cutoff, sequence = _event_key(event)
        matching = _visible_match(evidence, cutoff)
        offer = _known_offer(evidence.offers, facts.get("offer_sent"), cutoff)
        if matching is None or not _ready(requires, event, offer):
            continue
        known = _features(evidence, matching, facts, offer, cutoff)
        snapshots[stage] = StageSnapshot(
            application_id=evidence.application["application_id"],
            stage=stage,
            cutoff=cutoff,
            sequence=sequence,
            features={name: known[name] for name in available_features(stage)},
        )
    return tuple(snapshots.values())


def latest_snapshot(
    evidence: ApplicationEvidence, as_of: datetime
) -> StageSnapshot | None:
    """Return the last usable prediction basis, including its original time and stage."""
    snapshots = stage_snapshots(evidence, as_of)
    return max(snapshots, key=lambda snap: (snap.cutoff, snap.sequence), default=None)
