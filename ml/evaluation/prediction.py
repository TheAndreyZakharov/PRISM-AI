"""Evaluation primitives for regression, probabilities, ranking and paired stages."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from math import fsum, isfinite

import numpy as np
from sklearn.metrics import (
    auc,
    average_precision_score,
    log_loss,
    ndcg_score,
    precision_recall_curve,
    roc_auc_score,
)

from ml.evaluation.definitions import metric_definitions


def _numbers(values: Sequence[float | None]) -> np.ndarray:
    if any(v is not None and not isfinite(v) for v in values):
        raise ValueError(
            "Use null for missing data. All measured or predicted values must be finite."
        )
    return np.asarray(values, dtype=float)


def _aligned(actual, predicted):
    target, prediction = _numbers(actual), _numbers(predicted)
    if target.shape != prediction.shape or target.ndim != 1:
        raise ValueError(
            "Outcomes and predictions require the same one-dimensional cohort."
        )
    eligible = np.isfinite(target)
    paired = eligible & np.isfinite(prediction)
    coverage = {"eligible_n": int(eligible.sum()), "evaluated_n": int(paired.sum())}
    coverage["prediction_coverage"] = (
        coverage["evaluated_n"] / coverage["eligible_n"]
        if coverage["eligible_n"]
        else None
    )
    return target, prediction, paired, coverage


def regression_metrics(
    actual: Sequence[float | None],
    predicted: Sequence[float | None],
    *,
    lower: Sequence[float | None] | None = None,
    upper: Sequence[float | None] | None = None,
) -> dict:
    target, prediction, paired, coverage = _aligned(actual, predicted)
    y, adjusted = target[paired], prediction[paired]
    absolute, squared = np.abs(y - adjusted), np.square(y - adjusted)
    variance_total = float(np.square(y - y.mean()).sum()) if len(y) > 1 else 0.0
    result = dict(
        coverage, mae=None, rmse=None, r2=None, interval_n=0, interval_coverage=None
    )
    if len(y):
        result.update(mae=float(absolute.mean()), rmse=float(np.sqrt(squared.mean())))
        if variance_total > 0:
            result["r2"] = 1 - float(squared.sum()) / variance_total
    if lower is not None or upper is not None:
        if lower is None or upper is None:
            raise ValueError("Uncertainty coverage requires both interval endpoints.")
        lo, hi = _numbers(lower), _numbers(upper)
        if lo.shape != target.shape or hi.shape != target.shape or np.any(lo > hi):
            raise ValueError("Uncertainty intervals must be aligned and ordered.")
        covered = paired & np.isfinite(lo) & np.isfinite(hi)
        result["interval_n"] = int(covered.sum())
        if covered.any():
            result["interval_coverage"] = float(
                (
                    (lo[covered] <= target[covered]) & (target[covered] <= hi[covered])
                ).mean()
            )
    return result


def binary_metrics(
    actual: Sequence[bool | int | None],
    predicted: Sequence[float | None],
    *,
    bins: int = 10,
) -> dict:
    target, prediction, paired, coverage = _aligned(actual, predicted)
    if (
        bins < 1
        or np.any(np.isfinite(target) & ~np.isin(target, [0, 1]))
        or np.any((prediction < 0) | (prediction > 1))
    ):
        raise ValueError(
            "Binary metrics require binary outcomes, probabilities in [0, 1] and at least one bin."
        )
    y, p = target[paired], prediction[paired]
    positive = int(y.sum())
    result = dict(
        coverage,
        positives=positive,
        negatives=len(y) - positive,
        brier=None,
        log_loss=None,
        roc_auc=None,
        pr_auc=None,
        average_precision=None,
        calibration_error=None,
        calibration_bins=[],
    )
    if not len(y):
        return result
    slots = np.minimum((p * bins).astype(int), bins - 1)
    for index in range(bins):
        member = slots == index
        if member.any():
            result["calibration_bins"].append(
                {
                    "n": int(member.sum()),
                    "low": index / bins,
                    "high": (index + 1) / bins,
                    "predicted": float(p[member].mean()),
                    "observed": float(y[member].mean()),
                }
            )
    result.update(
        brier=float(np.square(y - p).mean()),
        log_loss=float(log_loss(y, p, labels=[0, 1])),
        calibration_error=fsum(
            row["n"] * abs(row["predicted"] - row["observed"])
            for row in result["calibration_bins"]
        )
        / len(y),
    )
    if 0 < positive < len(y):
        precision, recall, _ = precision_recall_curve(y, p)
        result.update(
            roc_auc=float(roc_auc_score(y, p)),
            pr_auc=float(auc(recall, precision)),
            average_precision=float(average_precision_score(y, p)),
        )
    return result


def vacancy_ndcg(
    relevance: Mapping[str, float | None],
    prediction: Mapping[str, float | None],
    vacancy_ids: Mapping[str, str],
    *,
    k: int = 10,
) -> dict:
    if (
        k < 1
        or relevance.keys() - vacancy_ids.keys()
        or prediction.keys() - relevance.keys()
    ):
        raise ValueError(
            "Ranking requires positive k, known application identities and vacancy groups."
        )
    groups = defaultdict(list)
    for application, target in relevance.items():
        if target is not None:
            score = prediction.get(application)
            if (
                not isfinite(target)
                or target < 0
                or score is not None
                and not isfinite(score)
            ):
                raise ValueError(
                    "Ranking requires finite predictions and finite nonnegative relevance."
                )
            groups[vacancy_ids[application]].append((target, score))
    scores = []
    skipped = {"no_relevance": 0, "single_application": 0, "incomplete_predictions": 0}
    for rows in groups.values():
        if len(rows) < 2:
            skipped["single_application"] += 1
        elif not any(y > 0 for y, _ in rows):
            skipped["no_relevance"] += 1
        elif any(p is None for _, p in rows):
            skipped["incomplete_predictions"] += 1
        else:
            y, p = zip(*rows, strict=True)
            scores.append(float(ndcg_score([y], [p], k=k)))
    return {
        "ndcg": fsum(scores) / len(scores) if scores else None,
        "k": k,
        "evaluated_vacancies": len(scores),
        "eligible_vacancies": len(groups),
        "skipped": skipped,
    }


def vacancy_ranking_curve(
    actual: np.ndarray,
    scores: np.ndarray,
    vacancies: np.ndarray,
    *,
    cutoffs: Sequence[int] = (1, 3, 5, 10),
) -> dict:
    """Calculate the same vacancy-average NDCG at several cutoffs in batches."""
    if (
        actual.shape != scores.shape
        or actual.shape != vacancies.shape
        or actual.ndim != 1
        or not np.isfinite(actual).all()
        or not np.isfinite(scores).all()
        or (actual < 0).any()
        or len(cutoffs) == 0
        or any(k < 1 for k in cutoffs)
    ):
        raise ValueError("Ranking requires aligned finite scores and positive cutoffs.")
    order = np.argsort(vacancies)
    ordered_vacancies = vacancies[order]
    boundaries = np.flatnonzero(ordered_vacancies[1:] != ordered_vacancies[:-1]) + 1
    grouped = defaultdict(list)
    for indices in np.split(order, boundaries):
        if len(indices) > 1 and actual[indices].max() > 0:
            grouped[len(indices)].append(indices)
    totals = np.zeros(len(cutoffs), dtype=float)
    count = 0
    for groups in grouped.values():
        y, p = actual[groups], scores[groups]
        count += len(groups)
        totals += [len(groups) * ndcg_score(y, p, k=k) for k in cutoffs]
    return {
        "eligible_vacancies": len(np.unique(vacancies)),
        "evaluated_vacancies": count,
        "ndcg": {
            str(k): float(total / count) if count else None
            for k, total in zip(cutoffs, totals, strict=True)
        },
    }


def vacancy_leader_changes(
    reference: np.ndarray, candidate: np.ndarray, vacancies: np.ndarray
) -> dict:
    """Compare the sets of top-scoring applications within shared vacancies."""
    if (
        reference.shape != candidate.shape
        or reference.shape != vacancies.shape
        or reference.ndim != 1
        or not np.isfinite(reference).all()
        or not np.isfinite(candidate).all()
    ):
        raise ValueError("Ranking changes require aligned finite scores.")
    _, group, sizes = np.unique(vacancies, return_inverse=True, return_counts=True)
    maximum = np.full((2, len(sizes)), -np.inf)
    np.maximum.at(maximum[0], group, reference)
    np.maximum.at(maximum[1], group, candidate)
    previous = reference == maximum[0, group]
    current = candidate == maximum[1, group]
    changed = np.bincount(group[previous ^ current], minlength=len(sizes)) > 0
    shared = np.bincount(group[previous & current], minlength=len(sizes)) > 0
    comparable = sizes > 1
    total = int(comparable.sum())
    different = int(np.count_nonzero(comparable & changed))
    return {
        "compared_vacancies": total,
        "single_application_vacancies": int(np.count_nonzero(~comparable)),
        "changed_leader_set": different,
        "disjoint_leader_sets": int(np.count_nonzero(comparable & ~shared)),
        "changed_leader_set_fraction": different / total if total else None,
    }


def _paired_ids(targets, previous, current):
    if (previous.keys() | current.keys()) - targets.keys():
        raise ValueError(
            "Stage predictions contain applications outside the comparison cohort."
        )
    return sorted(
        identifier
        for identifier, outcome in targets.items()
        if outcome is not None
        and previous.get(identifier) is not None
        and current.get(identifier) is not None
    )


def paired_stage_comparison(
    actual: Mapping[str, float | None],
    previous: Mapping[str, float | None],
    current: Mapping[str, float | None],
    *,
    clusters: Mapping[str, str] | None = None,
    resamples: int = 1000,
    seed: int = 20261030,
) -> dict:
    if resamples < 2:
        raise ValueError("At least two bootstrap draws are required.")
    paired = _paired_ids(actual, previous, current)
    if clusters is not None and set(paired) - clusters.keys():
        raise ValueError(
            "Every paired application requires its declared bootstrap cluster."
        )
    result = {
        "previous": regression_metrics(
            list(actual.values()), [previous.get(i) for i in actual]
        ),
        "current": regression_metrics(
            list(actual.values()), [current.get(i) for i in actual]
        ),
        "paired_n": len(paired),
        "mae_delta": None,
        "interval_95": None,
        "bootstrap_unit": "application" if clusters is None else "provided_cluster",
        "bootstrap_clusters": 0,
        "seed": seed,
        "resamples": resamples,
    }
    if not paired:
        return result
    changes = defaultdict(list)
    for identifier in paired:
        error = abs(actual[identifier] - previous[identifier]) - abs(
            actual[identifier] - current[identifier]
        )
        changes[identifier if clusters is None else clusters[identifier]].append(error)
    sums = np.asarray([fsum(values) for values in changes.values()])
    counts = np.asarray([len(values) for values in changes.values()])
    result.update(
        mae_delta=float(sums.sum() / counts.sum()), bootstrap_clusters=len(counts)
    )
    if len(counts) >= 2:
        rng = np.random.default_rng(seed)
        estimates = np.empty(resamples)
        for index in range(resamples):
            selection = rng.integers(len(counts), size=len(counts))
            estimates[index] = sums[selection].sum() / counts[selection].sum()
        result["interval_95"] = np.quantile(estimates, [0.025, 0.975]).tolist()
    shared = [actual[i] for i in paired]
    result["previous_paired"] = regression_metrics(
        shared, [previous[i] for i in paired]
    )
    result["current_paired"] = regression_metrics(shared, [current[i] for i in paired])
    return result


def predictive_spread(predictions: Sequence[Mapping[str, float]]) -> dict[str, float]:
    minimum = metric_definitions()["model_assessment"]["minimum_seed_repeats"]
    if len(predictions) < minimum or any(
        run.keys() != predictions[0].keys() for run in predictions[1:]
    ):
        raise ValueError(
            "Predictive spread requires the configured number of seed runs on the same cohort."
        )
    return {
        i: float(_numbers([run[i] for run in predictions]).std(ddof=1))
        for i in predictions[0]
    }
