"""Build prediction checkpoints exclusively from confirmed local application facts."""

from datetime import datetime

from sqlalchemy import select

from ml.features.professional_text import professional_text
from ml.features.stages import ApplicationEvidence, stage_snapshots
from services.api.db.schema import (
    application_match_snapshot,
    assessment,
    interview,
    resume_document,
    stage_event,
)
from services.api.matching import PROFESSIONAL_FIELDS
from services.api.operations import instant


def _time(value):
    return datetime.fromisoformat(instant(value))


def _match_context(db, application):
    return (
        db.execute(
            select(application_match_snapshot)
            .where(
                application_match_snapshot.c.application_id == application["id"],
                application_match_snapshot.c.requirements_version
                == application["requirements_version"],
            )
            .order_by(application_match_snapshot.c.created_at)
        )
        .mappings()
        .all()
    )


def _resume(db, candidate_id, document_id, cutoff):
    document = (
        db.execute(
            select(resume_document).where(
                resume_document.c.id == document_id,
                resume_document.c.candidate_id == candidate_id,
                resume_document.c.review_state == "confirmed",
                resume_document.c.confirmed_at <= cutoff,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not document:
        return None
    return {
        "document_id": document_id,
        "candidate_id": candidate_id,
        "document_type": "resume",
        "text_state": "present",
        "text": professional_text(
            "\n".join(
                str(value)
                for field, value in (document["extracted_fields"] or {}).items()
                if field in PROFESSIONAL_FIELDS
            )
        ),
        "available_at": _time(document["confirmed_at"]),
    }


def _stage_facts(db, application, cutoff):
    app_id, version = application["id"], application["requirements_version"]
    transitions = (
        db.execute(
            select(stage_event)
            .where(
                stage_event.c.application_id == app_id,
                stage_event.c.available_at <= cutoff,
            )
            .order_by(stage_event.c.sequence)
        )
        .mappings()
        .all()
    )
    corrected = {
        event["corrects_sequence"]
        for event in transitions
        if event["corrects_sequence"]
    }
    originals = {event["sequence"]: event for event in transitions}
    facts, offers = [], []
    for event in transitions:
        if event["sequence"] in corrected or event["requirements_version"] != version:
            continue
        if event["event_type"] not in {"transition", "correction"}:
            continue
        previous = (
            originals[event["corrects_sequence"]]["from_stage"]
            if event["corrects_sequence"]
            else event["from_stage"]
        )
        occurred, available = _time(event["occurred_at"]), _time(event["available_at"])
        base = {
            "application_id": app_id,
            "occurred_at": occurred,
            "available_at": available,
        }
        if previous == "screening":
            result = "failed" if event["to_stage"] == "rejected" else "passed"
            if event["to_stage"] not in {"screening", "new", "withdrawn"}:
                facts.append(
                    base | {"event_type": "screening_result", "result": result}
                )
        if "assessment" in event["skipped_stages"]:
            facts.append(base | {"event_type": "assessment_skipped"})
        if event["to_stage"] == "offer" and previous != "offer":
            facts.append(base | {"event_type": "offer_sent"})
            offers.append(
                {
                    "application_id": app_id,
                    "sent_at": occurred,
                    "sent_available_at": available,
                }
            )
    for table, name in ((assessment, "assessment"), (interview, "interview")):
        query = select(table).where(
            table.c.application_id == app_id, table.c.available_at <= cutoff
        )
        if table is assessment:
            query = query.where(assessment.c.stage == name)
        for row in db.execute(query).mappings():
            facts.append(
                {
                    "application_id": app_id,
                    "event_type": f"{name}_result",
                    "occurred_at": _time(row["occurred_at"]),
                    "available_at": _time(row["available_at"]),
                    "score": row["score_basis_points"] / 10000,
                    "score_state": "observed",
                }
            )
    return facts, offers


def latest_checkpoint(db, application, cutoff):
    app_id, candidate_id, vacancy_id = (
        application[key] for key in ("id", "candidate_id", "vacancy_id")
    )
    best = None
    facts, offers = _stage_facts(db, application, cutoff)
    for matching in _match_context(db, application):
        approved_at = matching["created_at"]
        if approved_at > cutoff:
            break
        result = matching["result"]
        context = result.get("forecast_context")
        if not context:
            continue
        moment = _time(approved_at)
        document_id = result["inputs"]["text_document_id"]
        documents = []
        if document_id and (
            document := _resume(db, candidate_id, document_id, approved_at)
        ):
            documents.append(document)
        vacancy_ref = matching["id"]
        if context["vacancy_text"]:
            documents.append(
                {
                    "document_id": vacancy_ref,
                    "vacancy_id": vacancy_id,
                    "document_type": "vacancy",
                    "text_state": "present",
                    "text": context["vacancy_text"],
                    "available_at": moment,
                }
            )
        match = {
            "application_id": app_id,
            "candidate_document_id": document_id,
            "vacancy_document_id": vacancy_ref,
            "requirement_version": application["requirements_version"],
            "cutoff_at": moment,
            "available_at": moment,
            **{f"{key}_score": value for key, value in result["components"].items()},
            "match_score": result["score"],
            "mandatory_evidence": context["mandatory_evidence"],
        }
        app = {
            "application_id": app_id,
            "candidate_id": candidate_id,
            "vacancy_id": vacancy_id,
            "available_at": moment,
            "channel": context["channel"],
        }
        candidate = {
            "candidate_id": candidate_id,
            "available_at": moment,
            "relevant_experience_months": context["relevant_experience_months"],
        }
        vacancy = {
            "vacancy_id": vacancy_id,
            "role_family": context["role_family"],
            "seniority": context["seniority"],
            "available_at": moment,
        }
        events = [
            {
                "application_id": app_id,
                "event_type": "application_received",
                "occurred_at": moment,
                "available_at": moment,
            }
        ]
        events.extend(facts)
        ordered = tuple(
            dict(entry, sequence=index)
            for index, entry in enumerate(
                sorted(events, key=lambda entry: entry["available_at"]), 1
            )
        )
        evidence = ApplicationEvidence(
            app, candidate, vacancy, (match,), tuple(documents), ordered, offers
        )
        for snapshot in stage_snapshots(evidence, _time(cutoff)):
            rank = (snapshot.cutoff, snapshot.sequence)
            if best is None or rank > best[0]:
                best = rank, snapshot, matching["id"]
    return (best[1], best[2]) if best else (None, None)
