"""Evidence-based components and configurable match scoring."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from math import fsum, hypot, isfinite

from ml.evaluation.definitions import add_months, metric_definitions


class EvidenceState(StrEnum):
    CONFIRMED = "confirmed"
    PARTIAL = "partial"
    MISMATCH = "mismatch"
    NEEDS_VERIFICATION = "needs_verification"


class ScoreState(StrEnum):
    KNOWN = "known"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class Score:
    value: float | None
    state: ScoreState
    reason: str | None = None

    def __post_init__(self):
        if (self.state == ScoreState.KNOWN) != (self.value is not None):
            raise ValueError("A score value requires a known state.")
        if self.value is not None and not 0 <= self.value <= 1:
            raise ValueError("Matching scores must be in [0, 1].")


@dataclass(frozen=True)
class RequirementEvidence:
    requirement_id: str
    state: EvidenceState
    weight: float
    mandatory: bool = False
    fact_refs: tuple[str, ...] = ()

    def __post_init__(self):
        if self.weight < 0 or not isfinite(self.weight):
            raise ValueError("Requirement weights must be finite and nonnegative.")


@dataclass(frozen=True)
class Match:
    components: dict[str, Score]
    index: Score
    mandatory: tuple[RequirementEvidence, ...]
    weights: dict[str, float]
    weights_version: str


def weighted_evidence(requirements: Iterable[RequirementEvidence]) -> Score:
    weighted = [r for r in requirements if r.weight > 0]
    if not weighted:
        return Score(None, ScoreState.NOT_APPLICABLE, "no_weighted_requirements")
    scale = metric_definitions()["match"]["evidence_values"]
    if any(scale[r.state] is None for r in weighted):
        return Score(None, ScoreState.UNKNOWN, "evidence_needs_verification")
    return Score(
        fsum(r.weight * scale[r.state] for r in weighted)
        / fsum(r.weight for r in weighted),
        ScoreState.KNOWN,
    )


def confirmed_months(periods: Iterable[tuple[date, date]]) -> int:
    """Sum full calendar months per continuous interval with exclusive end dates."""
    merged: list[tuple[date, date]] = []
    for start, end in sorted(periods):
        if end < start:
            raise ValueError("Experience ends before it starts.")
        if merged and start <= merged[-1][1]:
            first, previous_end = merged[-1]
            merged[-1] = (first, max(end, previous_end))
        else:
            merged.append((start, end))
    months = 0
    for start, end in merged:
        possible = 12 * (end.year - start.year) + end.month - start.month
        months += possible - (add_months(start, possible) > end)
    return months


def experience_score(required: int | None, confirmed: int | None) -> Score:
    if (required is not None and required < 0) or (
        confirmed is not None and confirmed < 0
    ):
        raise ValueError("Experience in months cannot be negative.")
    if not required:
        return Score(None, ScoreState.NOT_APPLICABLE, "no_experience_threshold")
    if confirmed is None:
        return Score(None, ScoreState.UNKNOWN, "experience_needs_verification")
    return Score(min(confirmed / required, 1.0), ScoreState.KNOWN)


def text_score(
    vacancy_has_text: bool,
    candidate_vector: Sequence[float] | None,
    vacancy_vector: Sequence[float] | None,
) -> Score:
    if not vacancy_has_text:
        return Score(None, ScoreState.NOT_APPLICABLE, "no_vacancy_text")
    if candidate_vector is None or vacancy_vector is None:
        return Score(None, ScoreState.UNKNOWN, "missing_text_evidence")
    if len(candidate_vector) != len(vacancy_vector):
        raise ValueError("Text vectors must have the same dimension.")
    if not all(isfinite(x) for v in (candidate_vector, vacancy_vector) for x in v):
        raise ValueError("Text vectors must contain only finite values.")
    left, right = hypot(*candidate_vector), hypot(*vacancy_vector)
    if not left or not right:
        return Score(None, ScoreState.UNKNOWN, "missing_text_evidence")
    cosine = fsum(
        (x / left) * (y / right)
        for x, y in zip(candidate_vector, vacancy_vector, strict=True)
    )
    return Score((1 + min(1.0, max(-1.0, cosine))) / 2, ScoreState.KNOWN)


def match_index(
    *,
    skills: Iterable[RequirementEvidence],
    qualifications: Iterable[RequirementEvidence],
    experience: Score,
    text: Score,
    weights: Mapping[str, float] | None = None,
    weights_version: str | None = None,
) -> Match:
    config = metric_definitions()["match"]
    skill_rows, qualification_rows = tuple(skills), tuple(qualifications)
    components = {
        "skill": weighted_evidence(skill_rows),
        "experience": experience,
        "qualification": weighted_evidence(qualification_rows),
        "text": text,
    }
    if weights is not None and not weights_version:
        raise ValueError("Custom weights require a version.")
    applied_weights = dict(config["defaults"] if weights is None else weights)
    if set(applied_weights) != set(components) or any(
        w < 0 or not isfinite(w) for w in applied_weights.values()
    ):
        raise ValueError("Each component requires a finite nonnegative weight.")
    included = [
        (applied_weights[k], v)
        for k, v in components.items()
        if applied_weights[k] > 0 and v.state != ScoreState.NOT_APPLICABLE
    ]
    if not included:
        index = Score(None, ScoreState.NOT_APPLICABLE, "no_weighted_components")
    elif any(v.value is None for _, v in included):
        index = Score(None, ScoreState.UNKNOWN, "missing_weighted_component")
    else:
        index = Score(
            fsum(w * v.value for w, v in included) / fsum(w for w, _ in included),
            ScoreState.KNOWN,
        )
    return Match(
        components,
        index,
        tuple(r for r in (*skill_rows, *qualification_rows) if r.mandatory),
        applied_weights,
        weights_version or config["weights_version"],
    )
