from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from ml.features.preprocessing import fit_preprocessor, transform
from ml.features.professional_text import professional_text
from ml.features.stages import ApplicationEvidence, latest_snapshot, stage_snapshots
from ml.features.temporal import temporal_partition

START = datetime(2025, 3, 3, 9, tzinfo=UTC)


def event(kind, sequence, minutes, result=None, score=None):
    when = START + timedelta(minutes=minutes)
    return {
        "application_id": "application-a",
        "event_type": kind,
        "sequence": sequence,
        "occurred_at": when - timedelta(minutes=10) if sequence > 1 else when,
        "available_at": when,
        "result": result,
        "score": score,
        "score_state": "not_reached" if score is None else "observed",
    }


@pytest.fixture
def evidence():
    app = {
        "application_id": "application-a",
        "candidate_id": "candidate-a",
        "vacancy_id": "vacancy-a",
        "available_at": START,
        "channel": "referral",
    }
    candidate = {
        "candidate_id": "candidate-a",
        "total_experience_months": 0,
        "available_at": START,
    }
    vacancy = {
        "vacancy_id": "vacancy-a",
        "available_at": START,
        "role_family": "equipment_selection",
        "seniority": "associate",
        "salary_min_minor": 100,
        "salary_max_minor": 200,
        "salary_currency": "RUB",
    }
    matching = {
        "application_id": "application-a",
        "cutoff_at": START,
        "available_at": START,
        "requirement_version": 1,
        "candidate_document_id": "resume-a",
        "match_score": 0.2,
    }
    doc = {
        "document_id": "resume-a",
        "candidate_id": "candidate-a",
        "available_at": START,
        "document_type": "resume",
        "text_state": "present",
        "text": "Резюме инженера.",
    }
    sent = event("offer_sent", 6, 90)
    offer = {
        "application_id": "application-a",
        "sent_at": sent["occurred_at"],
        "sent_available_at": sent["available_at"],
        "salary_minor": 150,
        "salary_currency": "RUB",
    }
    return ApplicationEvidence(
        app,
        candidate,
        vacancy,
        (matching,),
        (doc,),
        (
            event("application_received", 1, 0),
            event("screening_result", 2, 30, "passed"),
            event("assessment_skipped", 3, 45, "skipped"),
            event("interview_result", 4, 60, "confirmed", 0.7),
            sent,
        ),
        (offer,),
    )


def test_later_and_same_time_evidence_preserves_earlier_snapshots(evidence):
    reference = stage_snapshots(evidence, START + timedelta(hours=2))
    assert [snapshot.stage for snapshot in reference] == [
        "match",
        "screening",
        "interview",
        "offer",
    ]
    match, screening, interview, offer = reference
    assert match.features["match_score"] == 0.2
    assert screening.features["application_channel"] == "referral"
    assert interview.features["assessment_evidence"] == "not_applicable"
    assert interview.features["assessment_score"] is None
    assert offer.features["offer_to_vacancy_midpoint"] == 1.0
    assert "interview_score" not in screening.features
    assert "offer_to_vacancy_midpoint" not in interview.features

    later_time = START + timedelta(hours=3)
    updated_doc = dict(
        evidence.documents[0],
        document_id="resume-b",
        available_at=later_time,
        text="Новое резюме",
    )
    updated_match = dict(
        evidence.matches[0],
        candidate_document_id="resume-b",
        available_at=later_time,
        match_score=1.0,
    )
    updated = replace(
        evidence,
        events=(
            *evidence.events,
            event("offer_accepted", 7, 90),
            event("employment_started", 8, 180),
        ),
        documents=(*evidence.documents, updated_doc),
        matches=(*evidence.matches, updated_match),
    )
    assert stage_snapshots(updated, later_time) == reference
    assert latest_snapshot(updated, START + timedelta(minutes=58)) == screening


def test_unconfirmed_score_falls_back_and_preprocessing_freezes_training_statistics(
    evidence,
):
    no_show = replace(
        evidence,
        events=(*evidence.events[:3], event("interview_result", 4, 60, "no_show")),
    )
    assert latest_snapshot(no_show, START + timedelta(hours=2)).stage == "screening"
    snapshot = stage_snapshots(evidence, START)[0]
    state = fit_preprocessor("match", [snapshot])
    prepared = transform(snapshot, state)
    assert prepared["numeric"]["total_experience_months"] == 0
    assert not prepared["missing"]["total_experience_months"]
    assert prepared["missing"]["relevant_experience_months"]
    assert prepared["text"]["resume_text"] == "Резюме инженера."
    incoming = replace(
        snapshot, features={**snapshot.features, "vacancy_family": "new_role"}
    )
    assert transform(incoming, state)["categorical"]["vacancy_family"] == 1
    assert state["categorical"]["vacancy_family"] == {"equipment_selection": 2}


def test_temporal_partition_keeps_boundary_ties_and_purges_both_shared_entities():
    rows = [
        {
            "application_id": "a",
            "candidate_id": "c1",
            "vacancy_id": "v1",
            "available_at": START,
        },
        {
            "application_id": "b",
            "candidate_id": "c2",
            "vacancy_id": "v2",
            "available_at": START,
        },
        {
            "application_id": "c",
            "candidate_id": "c3",
            "vacancy_id": "v3",
            "available_at": START,
        },
        {
            "application_id": "d",
            "candidate_id": "c2",
            "vacancy_id": "v3",
            "available_at": START + timedelta(days=1),
        },
        {
            "application_id": "e",
            "candidate_id": "c4",
            "vacancy_id": "v4",
            "available_at": START + timedelta(days=1),
        },
    ]
    split = temporal_partition(rows, proportion=0.2)
    assert split["train"] == ["a"]
    assert split["validation"] == ["d", "e"]
    assert split["excluded_overlap"] == ["b", "c"]


def test_professional_text_excludes_explicit_age_and_contact_labels():
    first = "Опыт — 12 лет\nВозраст — 34 лет.\nПол: мужской\nМонтаж насосов"
    second = "Опыт — 12 лет\nВозраст — 54 лет.\nПол: женский\nМонтаж насосов"
    assert (
        professional_text(first)
        == professional_text(second)
        == "Опыт — 12 лет\nМонтаж насосов"
    )
