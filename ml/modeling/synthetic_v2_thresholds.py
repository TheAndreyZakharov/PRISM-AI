"""Choose operating thresholds on calibration data and score saved test outputs."""

import numpy as np
import torch

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.inference.stage_model import new_network, predict_logits
from ml.modeling.calibrate_release import DATASETS, read
from ml.modeling.release_inputs import load_calibration
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.text.embeddings import CONFIG, verify_model
from ml.text.embeddings import read_yaml as _read_config

RUN_ID = "synthetic-v2-full"
CANDIDATE = "synthetic-v2-candidate"
OUTPUT = ROOT / ".local/d5" / CANDIDATE


def _balanced_threshold(probabilities: np.ndarray, labels: np.ndarray) -> dict:
    candidates = np.unique(
        np.r_[
            0.0, (np.unique(probabilities)[:-1] + np.unique(probabilities)[1:]) / 2, 1.0
        ]
    )
    choices = []
    for threshold in candidates:
        predicted = probabilities >= threshold
        tp = int(np.sum(predicted & (labels == 1)))
        tn = int(np.sum(~predicted & (labels == 0)))
        positives = int(np.sum(labels == 1))
        negatives = int(np.sum(labels == 0))
        sensitivity, specificity = tp / positives, tn / negatives
        balanced = (sensitivity + specificity) / 2
        accuracy = (tp + tn) / len(labels)
        choices.append(
            (
                balanced,
                -abs(float(threshold) - 0.5),
                -float(threshold),
                threshold,
                accuracy,
                sensitivity,
                specificity,
                tp,
                tn,
            )
        )
    best = max(choices)
    return {
        "threshold": float(best[3]),
        "balanced_accuracy": float(best[0]),
        "accuracy": float(best[4]),
        "sensitivity": float(best[5]),
        "specificity": float(best[6]),
        "true_positives": int(best[7]),
        "true_negatives": int(best[8]),
        "n": int(len(labels)),
        "positive_n": int(np.sum(labels == 1)),
        "negative_n": int(np.sum(labels == 0)),
    }


def run(device: str | None = None) -> dict:
    dataset = "synthetic-v2"
    paths = DATASETS[dataset]
    release_path = paths["release"]
    stage_data = ROOT / ".local/d3/stage-data-v2"
    vectors = paths["vectors"]
    prep_dir = paths["preprocessors"]
    prep_path = prep_dir / "preprocessors.json"
    training = ROOT / ".local/d3/training-runs" / RUN_ID
    candidate_path = ROOT / ".local/d4" / CANDIDATE
    test_report = OUTPUT / "final-evaluation.json"
    if not test_report.is_file() or not read(test_report).get("passed"):
        raise ValueError(
            "A passed final test evaluation must exist before this analysis."
        )
    candidate = read(candidate_path / "manifest.json")
    training_inputs = read(training / "inputs.json")
    frozen_report = read(test_report)
    if (
        candidate.get("dataset") != dataset
        or training_inputs.get("dataset") != dataset
        or candidate["release_sha256"] != digest(release_path / "manifest.json")
        or candidate["lineage"]["stage_data_sha256"]
        != digest(stage_data / "manifest.json")
        or candidate["preprocessors_sha256"] != digest(prep_path)
        or frozen_report["dataset_sha256"] != candidate["release_sha256"]
        or frozen_report["bundle_manifest_sha256"]
        != digest(OUTPUT / "bundle/manifest.json")
    ):
        raise ValueError(
            "Candidate and evaluation lineage does not match synthetic-v2."
        )
    protocol = read_yaml(PROTOCOL_FILE)
    encoder_config = _read_config(CONFIG)
    states = read(prep_path)
    verify_model(encoder_config)
    if device is None:
        device = "mps" if torch.backends.mps.is_available() else "cpu"
    cohorts = load_calibration(
        states, protocol, vectors, device, release_path=release_path
    )
    torch.set_num_threads(2)
    thresholds = {
        "dataset": dataset,
        "candidate": CANDIDATE,
        "calibration_split": "validation_calibration",
        "threshold_policy": "maximize balanced accuracy; ties choose closest to 0.50, then the lower threshold",
        "test_report_sha256": digest(test_report),
        "stages": {},
    }
    for stage, spec in candidate["stages"].items():
        source = (
            training
            / "neural"
            / f"potential-{stage}-multitask_ft_transformer-Q-{spec['seed']}"
        )
        network = new_network(read(prep_path)[stage], encoder_config["dimension"])
        network.load_state_dict(
            torch.load(source / "weights.pt", weights_only=True, map_location="cpu")
        )
        logits = predict_logits(network, cohorts[stage].features)
        outcomes = {}
        for target in ("R12", "A"):
            raw_y = np.asarray(cohorts[stage].targets[target], dtype=float)
            eligible = cohorts[stage].eligible & np.isfinite(raw_y)
            y = raw_y[eligible]
            calibrator = spec["calibrators"][target]
            p = torch.sigmoid(
                logits[target][eligible] * calibrator["slope"] + calibrator["intercept"]
            ).numpy()
            if len(np.unique(y)) != 2:
                raise ValueError(
                    f"Calibration fold lacks both classes for {stage}/{target}."
                )
            outcomes[target] = _balanced_threshold(p, y.astype(int))
        thresholds["stages"][stage] = outcomes
        print(
            f"{stage}: R12={outcomes['R12']['threshold']:.4f}, A={outcomes['A']['threshold']:.4f}",
            flush=True,
        )

    prediction_path = OUTPUT / "test-predictions.npz"
    evaluation = read(test_report)
    if digest(prediction_path) != evaluation["test_predictions"]["sha256"]:
        raise ValueError("Saved test predictions no longer match their final report.")
    scored = {
        "dataset": dataset,
        "candidate": CANDIDATE,
        "calibration_thresholds_sha256": None,
        "test_predictions_sha256": digest(prediction_path),
        "test_report_sha256": digest(test_report),
        "thresholds_selected_on": "validation_calibration",
        "stages": {},
    }
    with np.load(prediction_path, allow_pickle=False) as archive:
        for stage in candidate["stages"]:
            eligible = archive[f"{stage}_eligible"]
            outcomes = {}
            for target in ("R12", "A"):
                y = archive[f"{stage}_{target}_actual"]
                p = archive[f"{stage}_{target}_predicted"]
                valid = eligible & np.isfinite(y) & np.isfinite(p)
                cutoff = thresholds["stages"][stage][target]["threshold"]
                labels = y[valid].astype(int)
                predicted = p[valid] >= cutoff
                tp = int(np.sum(predicted & (labels == 1)))
                tn = int(np.sum(~predicted & (labels == 0)))
                fp = int(np.sum(predicted & (labels == 0)))
                fn = int(np.sum(~predicted & (labels == 1)))
                sensitivity = tp / (tp + fn)
                specificity = tn / (tn + fp)
                outcomes[target] = {
                    "threshold": cutoff,
                    "n": int(valid.sum()),
                    "accuracy": (tp + tn) / int(valid.sum()),
                    "balanced_accuracy": (sensitivity + specificity) / 2,
                    "sensitivity": sensitivity,
                    "specificity": specificity,
                    "true_positives": tp,
                    "true_negatives": tn,
                    "false_positives": fp,
                    "false_negatives": fn,
                }
            scored["stages"][stage] = outcomes

    write_json(OUTPUT / "thresholds.json", thresholds)
    scored["calibration_thresholds_sha256"] = digest(OUTPUT / "thresholds.json")
    write_json(OUTPUT / "test-threshold-metrics.json", scored)
    return {"thresholds": thresholds, "test_metrics": scored}


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "mps"))
    args = parser.parse_args()
    run(args.device)
    print(f"Saved validation thresholds and test metrics under {OUTPUT}")
    print(f"Thresholds hash: {digest(OUTPUT / 'thresholds.json')}")


if __name__ == "__main__":
    main()
