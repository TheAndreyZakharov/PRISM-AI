"""Freeze selected D3 networks, calibrate on the dedicated fold and explain Q."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.evaluation.definitions import quality_definitions
from ml.evaluation.prediction import binary_metrics, regression_metrics
from ml.inference.stage_model import (
    calibrated_scores,
    explain,
    new_network,
    predict_logits,
)
from ml.modeling.release_inputs import load_calibration
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.neural.models import ARCHITECTURE
from ml.text.embeddings import CONFIG, RECEIPT, verify_model

D3 = ROOT / ".local/d3"
D4 = ROOT / ".local/d4"
DATASETS = {
    "synthetic-v1": {
        "release": ROOT / "data/synthetic/v1",
        "preprocessors": ROOT / ".local/d1/preprocessing-v1-final",
        "stages": D3 / "stage-data-v1",
        "vectors": D3 / "e5-cache-v1",
    },
    "synthetic-v2": {
        "release": ROOT / "data/synthetic/v2",
        "preprocessors": ROOT / ".local/d1/preprocessing-v2",
        "stages": D3 / "stage-data-v2",
        "vectors": D3 / "e5-cache-v2",
    },
}
EXPLANATION = {"seed": 20261030, "permutations": 32, "sample_rows": 128}
REPLAY_TOLERANCE = 1e-5


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def select_network(training_run, stage, protocol, lineage):
    candidates = []
    for seed in protocol["seeds"]:
        path = (
            training_run
            / "neural"
            / f"potential-{stage}-multitask_ft_transformer-Q-{seed}"
        )
        manifest = read(path / "manifest.json")
        if (
            any(manifest[key] != value for key, value in lineage.items())
            or manifest["stage"] != stage
            or manifest["family"] != "multitask_ft_transformer"
            or manifest["seed"] != seed
            or manifest["label_origin"] != "potential"
            or manifest["targets"] != ["P", "R12", "A", "V"]
            or digest(path / "weights.pt") != manifest["weights_sha256"]
            or digest(path / "validation-predictions.npz")
            != manifest["validation_predictions_sha256"]
        ):
            raise ValueError(f"Incompatible selection result for {stage}/{seed}.")
        candidates.append(
            (manifest["validation_metrics"]["Q"]["mae"], seed, path, manifest)
        )
    # Select on the predeclared primary quality metric in validation_select.
    return min(candidates, key=lambda item: (item[0], item[1]))


def fit_calibrator(logits, actual, minimum_class):
    target = np.asarray(actual)
    values, counts = np.unique(target, return_counts=True)
    if not np.array_equal(values, [0, 1]) or min(counts) < minimum_class:
        raise ValueError("Calibration requires the protocol minimum for both outcomes.")
    estimator = LogisticRegression(solver="lbfgs", max_iter=1000)
    estimator.fit(logits.numpy().reshape(-1, 1), target)
    slope = float(estimator.coef_[0, 0])
    if slope <= 0:
        raise ValueError("Calibration reversed the probability ordering.")
    return {"slope": slope, "intercept": float(estimator.intercept_[0])}


def aggregate_explanations(network, cohort, state, calibrators, weights):
    rng = np.random.default_rng(EXPLANATION["seed"])
    eligible = np.flatnonzero(cohort.eligible)
    sample = sorted(
        rng.choice(
            eligible, min(len(eligible), EXPLANATION["sample_rows"]), replace=False
        )
    )
    values = {}
    for index in sample:
        explanation = explain(
            network,
            cohort.features.select(slice(index, index + 1)),
            state,
            calibrators,
            weights,
            seed=EXPLANATION["seed"],
            permutations=EXPLANATION["permutations"],
        )
        contributions = explanation["contributions"]
        if (
            abs(
                sum(contributions.values())
                + explanation["reference_q"]
                - explanation["prediction_q"]
            )
            > REPLAY_TOLERANCE
        ):
            raise ValueError("The local explanation does not reconstruct Q.")
        for name, contribution in contributions.items():
            values.setdefault(name, []).append(contribution)
    edges = np.linspace(-0.3, 0.3, 49)
    summaries = {}
    for name, scores in values.items():
        numeric = state["numeric"].get(name)
        dependence = []
        if numeric:
            standardized = [cohort.inputs[i]["numeric"][name] for i in sample]
            present = [not cohort.inputs[i]["missing"][name] for i in sample]
            for low, high in zip([-np.inf, -1, 0, 1], [-1, 0, 1, np.inf], strict=True):
                bucket = [
                    score
                    for value, known, score in zip(
                        standardized, present, scores, strict=True
                    )
                    if known and low <= value < high
                ]
                if len(bucket) >= 5:
                    dependence.append(
                        {
                            "low": None if not np.isfinite(low) else low,
                            "high": None if not np.isfinite(high) else high,
                            "n": len(bucket),
                            "mean_shap_q": float(np.mean(bucket)),
                        }
                    )
        summaries[name] = {
            "mean_abs_shap_q": float(np.abs(scores).mean()),
            "histogram": np.histogram(np.clip(scores, edges[0], edges[-1]), bins=edges)[
                0
            ].tolist(),
            "standardized_dependence": dependence,
        }
    return {
        "n": len(sample),
        "q_contribution_bin_edges": edges.tolist(),
        "features": summaries,
    }


def run(training_run: Path, destination: Path, device: str, dataset: str):
    protocol = read_yaml(PROTOCOL_FILE)
    if dataset not in DATASETS:
        raise ValueError(f"Unsupported dataset: {dataset}")
    paths = DATASETS[dataset]
    release_path = paths["release"]
    prep = paths["preprocessors"] / "preprocessors.json"
    receipt_path = paths["preprocessors"] / "manifest.json"
    receipt = read(receipt_path)
    if (
        digest(prep) != receipt["preprocessors_sha256"]
        or digest(release_path / "manifest.json") != receipt["release_manifest_sha256"]
        or receipt.get("source_release", "synthetic-v1") != dataset
    ):
        raise ValueError("The frozen data or preprocessing differs from D1.")
    states = read(prep)
    cache_path = paths["vectors"]
    stage_data = paths["stages"]
    text_config = read_yaml(CONFIG)
    verify_model(text_config)
    summary = read(training_run / "summary.json")
    inputs = read(training_run / "inputs.json")
    if summary.get("status") != "completed" or inputs.get("dataset") != dataset:
        raise ValueError("Use a completed D3 training run.")
    lineage = {
        "architecture_config_sha256": digest(ARCHITECTURE),
        "architecture_code_sha256": digest(ROOT / "ml/neural/models.py"),
        "protocol_sha256": digest(PROTOCOL_FILE),
        "stage_data_sha256": digest(stage_data / "manifest.json"),
        "embedding_cache_sha256": digest(cache_path / "manifest.json"),
    }
    selected = {
        stage: select_network(training_run, stage, protocol, lineage)
        for stage in protocol["checkpoints"]
    }
    torch.set_num_threads(2)
    cohorts = load_calibration(
        states, protocol, cache_path, device, release_path=release_path
    )
    weight_config = quality_definitions()["quality_weights_v1"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(
        dir=destination.parent, prefix=destination.name + "."
    ) as temporary:
        output = Path(temporary) / "candidate"
        output.mkdir()
        shutil.copyfile(prep, output / "preprocessors.json")
        stages = {}
        for stage, (mae, seed, source, manifest) in selected.items():
            cohort = cohorts[stage]
            network = new_network(states[stage], text_config["dimension"])
            network.load_state_dict(
                torch.load(source / "weights.pt", weights_only=True, map_location="cpu")
            )
            logits = predict_logits(network, cohort.features)
            actual = cohort.targets
            eligible = cohort.eligible
            calibrators = {
                name: fit_calibrator(
                    logits[name][eligible],
                    np.asarray(actual[name])[eligible],
                    protocol["acceptance"]["minimum_examples_per_binary_class"],
                )
                for name in ("R12", "A")
            }
            scores = calibrated_scores(logits, calibrators, weight_config)
            errors = np.abs(
                np.asarray(actual["Q"])[eligible] - scores["Q"].numpy()[eligible]
            )
            radius = float(np.quantile(errors, 0.90, method="higher"))
            calibrated = {
                name: binary_metrics(
                    actual[name], np.where(eligible, scores[name].numpy(), None)
                )
                for name in calibrators
            }
            uncalibrated = {
                name: binary_metrics(
                    actual[name],
                    np.where(eligible, logits[name].sigmoid().numpy(), None),
                )
                for name in calibrators
            }
            weights_file = output / f"{stage}.pt"
            shutil.copyfile(source / "weights.pt", weights_file)
            explanation_report = aggregate_explanations(
                network, cohort, states[stage], calibrators, weight_config
            )
            stages[stage] = {
                "seed": seed,
                "selection_mae": mae,
                "best_epoch": manifest["best_epoch"],
                "weights": weights_file.name,
                "weights_sha256": digest(weights_file),
                "calibrators": calibrators,
                "q_interval_radius": radius,
                "calibration": {
                    "uncalibrated": uncalibrated,
                    "calibrated": calibrated,
                    "Q": regression_metrics(
                        actual["Q"], np.where(eligible, scores["Q"].numpy(), None)
                    ),
                    "n": len(cohort.eligible),
                    "eligible_n": int(eligible.sum()),
                },
                "explanations": explanation_report,
            }
            print(
                f"{stage}: seed {seed}, selection MAE {mae:.5f}, Q interval radius {radius:.4f}",
                flush=True,
            )
        write_json(
            output / "manifest.json",
            {
                "version": destination.name,
                "status": "candidate",
                "dataset": dataset,
                "selection_split": "validation_select",
                "calibration_split": "validation_calibration",
                "source_run": training_run.name,
                "feature_schema": protocol["feature_contract"],
                "encoder_config_sha256": digest(CONFIG),
                "encoder_receipt_sha256": digest(RECEIPT),
                "preprocessors_sha256": digest(prep),
                "release_sha256": receipt["release_manifest_sha256"],
                "lineage": lineage,
                "quality_weights": weight_config,
                "acceptance": protocol["acceptance"],
                "application_targets": protocol["application_targets"],
                "explanation_policy": EXPLANATION,
                "ineligible_display": "unavailable_with_reason",
                "replay_absolute_tolerance": REPLAY_TOLERANCE,
                "text_dimension": text_config["dimension"],
                "stages": stages,
            },
        )
        output.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=tuple(DATASETS), default="synthetic-v1")
    parser.add_argument("--run-id")
    parser.add_argument("--version")
    parser.add_argument("--device", choices=("cpu", "mps"), default="mps")
    args = parser.parse_args()
    run_id = args.run_id or (
        "fresh-v1" if args.dataset == "synthetic-v1" else "synthetic-v2-full"
    )
    version = args.version or (
        "candidate-v1" if args.dataset == "synthetic-v1" else "synthetic-v2-candidate"
    )
    for identity in (run_id, version):
        if Path(identity).name != identity or identity in {".", ".."}:
            raise ValueError("Use a simple local run ID and candidate version.")
    run(D3 / "training-runs" / run_id, D4 / version, args.device, args.dataset)


if __name__ == "__main__":
    main()
