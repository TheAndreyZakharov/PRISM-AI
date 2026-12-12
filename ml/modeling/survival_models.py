"""Fit Cox survival models on confirmed synthetic employment cohorts."""

import argparse
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from scipy.optimize import minimize

from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.quality import Survival
from ml.evaluation.survival import survival_metrics
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.matrices import load_stage, tabular_matrix

HORIZONS = (90, 180, 365)
PENALTY = 0.01


def fit_cox(features: np.ndarray, duration: np.ndarray, event: np.ndarray) -> dict:
    order = np.argsort(duration, kind="stable")
    x, days, exits = features[order], duration[order], event[order]
    periods, starts = np.unique(days, return_index=True)
    counts = np.add.reduceat(exits.astype(int), starts)
    failure_times = counts > 0
    if not failure_times.any():
        raise ValueError("Fitting a survival model requires observed exits.")
    observed = int(exits.sum())
    observed_feature_sum = x[exits].sum(axis=0)

    def moments(coefficients):
        risk = x @ coefficients
        center = np.max(risk)
        weights = np.exp(np.clip(risk - center, -700, 0))
        mass = np.cumsum(weights[::-1])[::-1][starts]
        return risk, float(center), weights, mass

    def objective(coefficients):
        risk, center, weights, mass = moments(coefficients)
        weighted = np.cumsum((weights[:, None] * x)[::-1], axis=0)[::-1][starts]
        log_risk_set = np.log(mass[failure_times]) + center
        counts_at_failure = counts[failure_times]
        cost = (
            counts_at_failure @ log_risk_set - risk[exits].sum()
        ) / observed + 0.5 * PENALTY * coefficients @ coefficients
        derivative = (
            counts_at_failure @ (weighted[failure_times] / mass[failure_times, None])
            - observed_feature_sum
        ) / observed + PENALTY * coefficients
        return cost, derivative

    fit = minimize(objective, np.zeros(features.shape[1]), method="L-BFGS-B", jac=True)
    if not fit.success:
        raise ValueError(f"Cox model failed to converge: {fit.message}")
    _, center, _, mass = moments(fit.x)
    return {
        "coefficients": fit.x.tolist(),
        "risk_center": center,
        "exit_days": periods[failure_times].tolist(),
        "baseline_cumulative_hazard": np.cumsum(
            counts[failure_times] / mass[failure_times]
        ).tolist(),
    }


def cox_predict(model: dict, features: np.ndarray, horizons: tuple[int, ...]):
    risk = features @ np.asarray(model["coefficients"])
    adjusted = np.exp(np.clip(risk - model["risk_center"], -100, 100))
    positions = np.searchsorted(model["exit_days"], horizons, side="right")
    hazard = np.r_[0, model["baseline_cumulative_hazard"]][positions]
    return risk, np.exp(-adjusted[:, None] * hazard[None, :])


def _observed(release, split):
    entry = release["files"][split]["employment_outcomes"]
    path = DEFAULT_RELEASE / entry["path"]
    if digest(path) != entry["sha256"]:
        raise ValueError("Survival outcome checksum differs from the release.")
    columns = ["application_id", "survival_days", "survival_event"]
    return {
        item["application_id"].encode("ascii"): (
            item["survival_days"],
            item["survival_event"],
        )
        for batch in pq.ParquetFile(path).iter_batches(columns=columns)
        for item in batch.to_pylist()
        if item["survival_days"] is not None and item["survival_event"] is not None
    }


def _select(data, split, stage, outcomes):
    matrix, manifest = load_stage(data, split, stage)
    identifiers = matrix["application_id"]
    known = np.array([name in outcomes for name in identifiers])
    selected = [outcomes[name] for name in identifiers[known]]
    x = tabular_matrix(matrix, manifest["category_sizes"])[known].astype(np.float64)
    days = np.asarray([item[0] for item in selected], dtype=float)
    exits = np.asarray([item[1] for item in selected], dtype=bool)
    history = [
        Survival(int(time), bool(event))
        for time, event in zip(days, exits, strict=True)
    ]
    return x, days, exits, history


def run(data: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=False)
    path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(path.read_text(encoding="utf-8"))
    cohorts = {
        split: _observed(release, split) for split in ("train", "validation_select")
    }
    results = {}
    for stage in ("match", "screening", "assessment", "interview", "offer"):
        train, duration, event, train_history = _select(
            data, "train", stage, cohorts["train"]
        )
        validation, _, _, selection_history = _select(
            data, "validation_select", stage, cohorts["validation_select"]
        )
        model = fit_cox(train, duration, event)
        risk, prediction = cox_predict(model, validation, HORIZONS)
        metrics = survival_metrics(
            selection_history,
            risk,
            training_history=train_history,
            horizons=HORIZONS,
            survival_probabilities=prediction,
        )
        artifact = destination / f"{stage}.json"
        write_json(artifact, model)
        results[stage] = {
            "training_starts": len(train_history),
            "selection_starts": len(selection_history),
            "metrics": metrics,
            "artifact_sha256": digest(artifact),
        }
        print(
            f"{stage}: survival selection support {len(selection_history)}.", flush=True
        )
    write_json(
        destination / "manifest.json",
        {
            "release_sha256": digest(path),
            "stage_data_sha256": digest(data / "manifest.json"),
            "model": "Cox proportional hazards, Breslow ties, L2 regularization",
            "penalty": PENALTY,
            "horizons_days": list(HORIZONS),
            "results": results,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    if any(not item.is_relative_to(ROOT / ".local" / "d3") for item in (data, output)):
        raise SystemExit("Use local D3 inputs and outputs.")
    run(data, output)


if __name__ == "__main__":
    main()
