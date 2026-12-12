"""Concordance and inverse-censoring-weighted survival Brier scores."""

from collections.abc import Sequence
from itertools import groupby
from typing import Any

import numpy as np

from ml.evaluation.definitions import metric_definitions
from ml.evaluation.quality import Survival


def _outcomes(rows: Sequence[Survival]) -> tuple[np.ndarray, np.ndarray]:
    if any(
        row.days < 0
        or not np.isfinite(row.days)
        or not isinstance(row.event, (bool, np.bool_))
        for row in rows
    ):
        raise ValueError(
            "Survival observations require nonnegative time and a boolean event indicator."
        )
    return np.asarray([row.days for row in rows], dtype=float), np.asarray(
        [row.event for row in rows], dtype=bool
    )


def _prefix(tree: list[int], index: int) -> int:
    count = 0
    while index:
        count += tree[index]
        index -= index & -index
    return count


def _increment(tree: list[int], rank: int) -> None:
    index = rank + 1
    while index < len(tree):
        tree[index] += 1
        index += index & -index


def _concordance(duration, event, risk, tolerance=1e-8):
    ranks, inverse = np.unique(risk, return_inverse=True)
    counts = [0] * (len(ranks) + 1)
    prior = comparable = concordant = tied = 0
    order = np.argsort(duration, kind="stable")[::-1]
    for _, same_time in groupby(order, key=duration.__getitem__):
        group = list(same_time)
        failures = []
        for row in group:
            if event[row]:
                failures.append(row)
            else:
                _increment(counts, int(inverse[row]))
                prior += 1
        for row in failures:
            lo = int(np.searchsorted(ranks, risk[row] - tolerance, side="left"))
            hi = int(np.searchsorted(ranks, risk[row] + tolerance, side="right"))
            smaller = _prefix(counts, lo)
            concordant += smaller
            tied += _prefix(counts, hi) - smaller
            comparable += prior
        for row in failures:
            _increment(counts, int(inverse[row]))
            prior += 1
    return (concordant + 0.5 * tied) / comparable if comparable else None, comparable


def _censoring_curve(duration, event):
    days, inverse, counts = np.unique(duration, return_inverse=True, return_counts=True)
    failed = np.bincount(inverse, weights=event, minlength=len(days))
    censored = counts - failed
    at_risk = len(duration) - np.r_[0, np.cumsum(counts)[:-1]] - failed
    fractions = np.divide(
        censored, at_risk, out=np.zeros_like(censored, dtype=float), where=at_risk > 0
    )
    return days, np.r_[1.0, np.cumprod(1 - fractions)]


def _brier_rows(train_duration, train_event, duration, event, horizons, estimate):
    days, survival = _censoring_curve(train_duration, train_event)
    for index, horizon in enumerate(horizons):
        entry = {"day": horizon, "brier": None, "outcomes_n": None, "reason": None}
        if horizon >= min(max(duration), max(train_duration)):
            entry["reason"] = "outside_follow_up_support"
        else:
            cases = (duration <= horizon) & event
            controls = duration > horizon
            case_g = survival[np.searchsorted(days, duration[cases], side="right")]
            control_g = survival[np.searchsorted(days, horizon, side="right")]
            entry["outcomes_n"] = int(cases.sum() + controls.sum())
            if np.any(case_g <= 0) or control_g <= 0:
                entry["reason"] = "censoring_probability_zero"
            else:
                p = estimate[:, index]
                error = np.sum(p[cases] ** 2 / case_g) + np.sum(
                    (1 - p[controls]) ** 2 / control_g
                )
                entry["brier"] = float(error / len(duration))
        yield entry


def survival_metrics(
    observed: Sequence[Survival],
    risk_scores: Sequence[float],
    *,
    training_history: Sequence[Survival] | None = None,
    horizons: Sequence[int] = (),
    survival_probabilities: Sequence[Sequence[float]] | None = None,
) -> dict[str, Any]:
    duration, event = _outcomes(observed)
    risk = np.asarray(risk_scores, dtype=float)
    if risk.shape != duration.shape or not np.isfinite(risk).all():
        raise ValueError("Each observed duration requires a finite aligned risk score.")
    if any(day < 0 or not np.isfinite(day) for day in horizons) or any(
        a >= b for a, b in zip(horizons, horizons[1:])
    ):
        raise ValueError(
            "Survival horizons must be finite, nonnegative and strictly increasing."
        )
    estimate = None
    if survival_probabilities is not None:
        estimate = np.asarray(survival_probabilities, dtype=float)
        if (
            estimate.shape != (len(observed), len(horizons))
            or not np.isfinite(estimate).all()
            or np.any((estimate < 0) | (estimate > 1))
            or np.any(np.diff(estimate, axis=1) > 1e-8)
        ):
            raise ValueError(
                "Survival probabilities need one aligned nonincreasing series in [0, 1] per person."
            )

    config = metric_definitions()["model_assessment"]["survival"]
    events = int(event.sum())
    censored = len(event) - events
    result: dict[str, Any] = {
        "events_n": events,
        "censored_n": censored,
        "concordance_index": None,
        "comparable_pairs": 0,
        "time_dependent_brier": [],
        "reason": None,
        "brier_reason": None,
    }
    if events < config["minimum_events"] or censored < config["minimum_censored"]:
        result["reason"] = "insufficient_events_or_censoring"
        return result
    result["concordance_index"], result["comparable_pairs"] = _concordance(
        duration, event, risk
    )
    if result["comparable_pairs"] == 0:
        result["reason"] = "no_comparable_pairs"
    if not horizons:
        result["brier_reason"] = "no_horizons_requested"
    elif estimate is None or not training_history:
        result["brier_reason"] = (
            "missing_training_censoring_history_or_probability_curves"
        )
    else:
        train_duration, train_event = _outcomes(training_history)
        result["time_dependent_brier"] = list(
            _brier_rows(
                train_duration, train_event, duration, event, horizons, estimate
            )
        )
    return result
