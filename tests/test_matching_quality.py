from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from ml.evaluation.definitions import Fact
from ml.evaluation.matching import (
    EvidenceState,
    RequirementEvidence,
    ScoreState,
    confirmed_months,
    experience_score,
    match_index,
    text_score,
)
from ml.evaluation.quality import (
    Employment,
    PerformanceMeasurement,
    Probation,
    observed_quality,
    potential_quality,
)

START = datetime(2025, 1, 1, tzinfo=UTC)


def fact(day, confirmed=None):
    return Fact(
        START + timedelta(days=day),
        START + timedelta(days=day if confirmed is None else confirmed),
    )


def test_matching_renormalizes_applicable_evidence_and_tracks_mandatory_items():
    skills = [
        RequirementEvidence("verified", EvidenceState.CONFIRMED, 3, True, ("cv:1",)),
        RequirementEvidence("partial", EvidenceState.PARTIAL, 1),
    ]
    experience = experience_score(24, 12)
    qualification = RequirementEvidence(
        "permit", EvidenceState.NEEDS_VERIFICATION, 0, True
    )
    text = text_score(False, None, None)
    result = match_index(
        skills=skills, qualifications=[qualification], experience=experience, text=text
    )
    assert result.components["skill"].value == 0.875
    assert result.index.value == pytest.approx((0.5 * 0.875 + 0.2 * 0.5) / 0.7)
    assert [r.requirement_id for r in result.mandatory] == ["verified", "permit"]
    assert result.mandatory[0].fact_refs == ("cv:1",)
    assert result.mandatory[1].state == EvidenceState.NEEDS_VERIFICATION

    unknown = match_index(
        skills=skills,
        qualifications=[replace(qualification, weight=1)],
        experience=experience,
        text=text,
    )
    assert unknown.index.value is None
    assert unknown.index.state == ScoreState.UNKNOWN
    assert unknown.components["experience"].value == 0.5

    missing_resume = match_index(
        skills=[],
        qualifications=[],
        experience=experience_score(None, None),
        text=text_score(True, None, [1]),
    )
    assert missing_resume.components["skill"].state == ScoreState.NOT_APPLICABLE
    assert missing_resume.index.state == ScoreState.UNKNOWN
    zero_weights = match_index(
        skills=skills,
        qualifications=[],
        experience=experience,
        text=text,
        weights={"skill": 0, "experience": 0, "qualification": 0, "text": 0},
        weights_version="local_zero",
    )
    assert zero_weights.index.state == ScoreState.NOT_APPLICABLE
    assert zero_weights.weights_version == "local_zero"


def test_experience_overlaps_and_cosine_boundaries():
    assert (
        confirmed_months(
            [(date(2025, 1, 1), date(2025, 3, 1)), (date(2025, 2, 1), date(2025, 4, 1))]
        )
        == 3
    )
    assert confirmed_months([(date(2025, 1, 31), date(2025, 2, 28))]) == 1
    assert confirmed_months([(date(2025, 1, 1), date(2025, 1, 31))]) == 0
    with pytest.raises(ValueError, match="ends before"):
        confirmed_months([(date(2025, 2, 1), date(2025, 1, 1))])
    assert experience_score(18, 24).value == 1
    assert experience_score(18, None).state == ScoreState.UNKNOWN
    assert text_score(True, [1.0, 0], [-1, 0]).value == 0
    assert text_score(True, [1.0, 0], [0, 1]).value == 0.5
    assert text_score(True, [0, 0], [0, 1]).state == ScoreState.UNKNOWN


def fully_observed():
    return Employment(
        start=fact(0),
        employment_coverage=fact(365),
        performance_coverage=fact(180),
        performance=PerformanceMeasurement(
            "first_review_technical_acceptance_share",
            "approved_review",
            START.date() + timedelta(days=90),
            START.date() + timedelta(days=180),
            0.74,
            fact(180, 185),
        ),
        probation=Probation(True, fact(80, 85)),
        first_attainment=fact(90),
    )


def test_confirmed_quality_known_case_and_weight_sensitivity():
    employment = fully_observed()
    result = observed_quality(
        employment, "equipment_selection", START + timedelta(days=370)
    )
    assert (
        result.quality.performance,
        result.quality.ramp_up_speed,
        result.quality.total,
    ) == pytest.approx((0.5, 0.5, 0.75))
    assert result.quality.retention_12m is True and result.quality.adaptation is True
    assert result.survival.days == 365 and not result.survival.event

    sensitivity = potential_quality(
        "equipment_selection",
        kpi_value=0.74,
        retained=True,
        passed_probation=True,
        days_to_attainment=90,
        weight_set="retention_focus",
    )
    assert sensitivity.total == pytest.approx(0.8)
    reverse = potential_quality(
        "installation",
        kpi_value=0.115,
        retained=False,
        passed_probation=False,
        days_to_attainment=None,
    )
    assert (reverse.performance, reverse.ramp_up_speed, reverse.total) == pytest.approx(
        (0.5, 0.0, 0.2)
    )


def test_observation_cutoff_and_precise_exit_boundaries():
    early = START + timedelta(days=184)
    employment = fully_observed()
    labels = observed_quality(employment, "equipment_selection", early)
    assert labels.quality.performance is None and labels.quality.retention_12m is None
    assert labels.quality.total is None and labels.quality.adaptation is True
    rejected = observed_quality(
        replace(employment, start=None), "equipment_selection", early
    )
    assert (
        rejected.quality == type(rejected.quality)(None, None, None, None, None)
        and rejected.survival is None
    )
    retirement = observed_quality(
        replace(employment, exit=fact(365, 367)),
        "equipment_selection",
        START + timedelta(days=370),
    )
    assert retirement.quality.retention_12m is False and retirement.survival.event
    assert retirement.survival.days == 365
    after = observed_quality(
        replace(employment, exit=fact(366)),
        "equipment_selection",
        START + timedelta(days=370),
    )
    assert after.quality.retention_12m is True

    open_ramp = replace(
        employment,
        first_attainment=None,
        performance_coverage=fact(154),
        employment_coverage=fact(154),
        performance=None,
        probation=None,
    )
    incomplete = observed_quality(
        open_ramp, "equipment_selection", START + timedelta(days=155)
    )
    assert incomplete.quality.ramp_up_speed is None and incomplete.survival.days == 154
    complete = observed_quality(
        replace(open_ramp, performance_coverage=fact(155)),
        "equipment_selection",
        START + timedelta(days=155),
    )
    assert complete.quality.ramp_up_speed == 0
    exited = observed_quality(
        replace(open_ramp, exit=fact(155), performance_coverage=fact(155)),
        "equipment_selection",
        START + timedelta(days=155),
    )
    assert (
        exited.quality.ramp_up_speed is None and exited.quality.retention_12m is False
    )
