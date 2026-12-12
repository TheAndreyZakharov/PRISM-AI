"""Compare two checkpoints on aligned outcome labels and shared bootstrap draws."""

from collections.abc import Mapping

import numpy as np
from sklearn.metrics import auc, precision_recall_curve

from ml.evaluation.prediction import (
    _paired_ids,
    binary_metrics,
    paired_stage_comparison,
    regression_metrics,
)

BINARY_COMPARISONS = {
    "brier": "previous_minus_current",
    "pr_auc": "current_minus_previous",
    "calibration_error": "previous_minus_current",
}
CALIBRATION_BINS = 10


def _interval(
    delta: float | None, draws: list[float], *, direction="previous_minus_current"
) -> dict:
    return {
        "delta": delta,
        "direction": direction,
        "interval_95": np.quantile(draws, [0.025, 0.975]).tolist()
        if len(draws) >= 2
        else None,
        "valid_bootstrap_draws": len(draws),
    }


def _paired_arrays(
    actual, previous, current
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    paired = _paired_ids(actual, previous, current)
    return tuple(
        np.asarray([values[key] for key in paired], dtype=float)
        for values in (actual, previous, current)
    )


def _regression(actual, previous, current, resamples, seed) -> dict:
    result = paired_stage_comparison(
        actual, previous, current, resamples=resamples, seed=seed
    )
    y, p, q = _paired_arrays(actual, previous, current)
    if not len(y):
        result["previous_paired"] = regression_metrics([], [])
        result["current_paired"] = regression_metrics([], [])
    p_square, q_square = np.square(p - y), np.square(q - y)
    rmse_delta = (
        float(np.sqrt(p_square.mean()) - np.sqrt(q_square.mean())) if len(y) else None
    )
    rng = np.random.default_rng(seed)
    rmse_draws = []
    if len(y) >= 2:
        for _ in range(resamples):
            sample = rng.integers(len(y), size=len(y))
            rmse_draws.append(
                float(
                    np.sqrt(p_square[sample].mean()) - np.sqrt(q_square[sample].mean())
                )
            )
    result["improvements"] = {
        "mae": {
            "delta": result["mae_delta"],
            "direction": "previous_minus_current",
            "interval_95": result["interval_95"],
            "valid_bootstrap_draws": resamples
            if result["interval_95"] is not None
            else 0,
        },
        "rmse": _interval(rmse_delta, rmse_draws),
    }
    return result


def _pr_area(actual: np.ndarray, scores: np.ndarray) -> float:
    precision, recall, _ = precision_recall_curve(actual, scores)
    return float(auc(recall, precision))


def _calibration_error(errors: np.ndarray, slots: np.ndarray) -> float:
    return float(
        np.abs(np.bincount(slots, weights=errors, minlength=CALIBRATION_BINS)).sum()
        / len(errors)
    )


def _binary(actual, previous, current, resamples, seed) -> dict:
    before = binary_metrics(
        list(actual.values()),
        [previous.get(key) for key in actual],
        bins=CALIBRATION_BINS,
    )
    after = binary_metrics(
        list(actual.values()),
        [current.get(key) for key in actual],
        bins=CALIBRATION_BINS,
    )
    y, p, q = _paired_arrays(actual, previous, current)
    matched_before = binary_metrics(y, p, bins=CALIBRATION_BINS)
    matched_after = binary_metrics(y, q, bins=CALIBRATION_BINS)
    draws = {name: [] for name in BINARY_COMPARISONS}
    if len(y) >= 2:
        rng = np.random.default_rng(seed)
        p_error, q_error = p - y, q - y
        brier_delta = np.square(p_error) - np.square(q_error)
        p_slots, q_slots = (
            np.minimum((scores * CALIBRATION_BINS).astype(int), CALIBRATION_BINS - 1)
            for scores in (p, q)
        )
        for _ in range(resamples):
            sample = rng.integers(len(y), size=len(y))
            draws["brier"].append(float(brier_delta[sample].mean()))
            draws["calibration_error"].append(
                _calibration_error(p_error[sample], p_slots[sample])
                - _calibration_error(q_error[sample], q_slots[sample])
            )
            observed = y[sample]
            if 0 < observed.sum() < len(observed):
                draws["pr_auc"].append(
                    _pr_area(observed, q[sample]) - _pr_area(observed, p[sample])
                )
    improvements = {}
    for metric, direction in BINARY_COMPARISONS.items():
        earlier, later = matched_before[metric], matched_after[metric]
        delta = None if earlier is None or later is None else earlier - later
        if delta is not None and direction == "current_minus_previous":
            delta = -delta
        improvements[metric] = _interval(delta, draws[metric], direction=direction)
    return {
        "previous": before,
        "current": after,
        "previous_paired": matched_before,
        "current_paired": matched_after,
        "paired_n": len(y),
        "bootstrap_unit": "application",
        "bootstrap_clusters": len(y),
        "seed": seed,
        "resamples": resamples,
        "improvements": improvements,
    }


def paired_checkpoint_metrics(
    actual: Mapping[str, float | None],
    previous: Mapping[str, float | None],
    current: Mapping[str, float | None],
    *,
    kind: str,
    resamples: int,
    seed: int,
) -> dict:
    if resamples < 2:
        raise ValueError("At least two bootstrap draws are required.")
    match kind:
        case "regression":
            return _regression(actual, previous, current, resamples, seed)
        case "binary":
            return _binary(actual, previous, current, resamples, seed)
        case _:
            raise ValueError(f"Unknown paired outcome kind {kind!r}.")
