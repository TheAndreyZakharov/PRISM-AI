"""Verify completed classical and neural development fits against the full schedule."""

import argparse
import json
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.modeling.stage_data import PROTOCOL_FILE


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _verify_file(path: Path, sha256: str) -> None:
    if digest(path) != sha256:
        raise ValueError(f"Changed fitted experiment artifact: {path.name}.")


def _predictive_spread(predictions: list[np.ndarray]) -> dict:
    if len(predictions) < 2:
        return {"rows": 0, "average_std": None, "p95_std": None}
    vectors = np.stack(predictions)
    if vectors.ndim != 2 or not np.isfinite(vectors).all():
        raise ValueError(
            "Seed predictions must be finite vectors from the same cohort."
        )
    per_row = vectors.std(axis=0, ddof=1)
    return {
        "rows": len(per_row),
        "average_std": float(per_row.mean()),
        "p95_std": float(np.quantile(per_row, 0.95)),
    }


def _classical(root: Path, protocol: dict, data_sha256: str) -> tuple[dict, list]:
    results, pending = {}, []
    required = protocol["comparison"]["classical_trials_per_family_and_task"]
    stages, targets, families = (
        protocol["checkpoints"],
        protocol["application_targets"],
        protocol["comparison"]["classical"],
    )
    for stage, target, family in product(stages, targets, families):
        name = f"{stage}-{target}-{family}"
        store = root / name
        path = store / "manifest.json"
        if not path.exists():
            pending.append(name)
            continue
        model = _json(path)
        if (
            model["task"] != f"{stage}/{target}/{family}"
            or model["stage_data_sha256"] != data_sha256
            or model["protocol_sha256"] != digest(PROTOCOL_FILE)
            or len(model["trials"]) != required
            or {trial["index"] for trial in model["trials"]} != set(range(required))
            or {trial["seed"] for trial in model["refits"]} != set(protocol["seeds"])
        ):
            raise ValueError(f"Incomplete or incompatible classical result at {name}.")
        metric = targets[target]["primary"]
        values, predictions = [], []
        for fit in model["refits"]:
            seed = fit["seed"]
            _verify_file(store / f"seed-{seed}.joblib", fit["artifact_sha256"])
            _verify_file(
                store / f"seed-{seed}-validation.npy",
                fit["validation_predictions_sha256"],
            )
            predictions.append(
                np.load(store / f"seed-{seed}-validation.npy", allow_pickle=False)
            )
            values.append(fit["metrics"][metric])
        results[name] = {
            "manifest_sha256": digest(path),
            "trials": len(model["trials"]),
            "selection_metric": metric,
            "mean": float(np.mean(values)),
            "standard_deviation": float(np.std(values, ddof=1)),
            "by_seed": values,
            "prediction_spread": _predictive_spread(predictions),
        }
    return results, pending


def _neural_schedule(protocol: dict):
    for stage, seed in product(protocol["checkpoints"], protocol["seeds"]):
        for outcome in ("potential", "observed"):
            yield outcome, stage, "multitask_ft_transformer", "Q", seed
        for family in ("mlp", "ft_transformer"):
            yield "potential", stage, family, "Q", seed


def _neural(root: Path, protocol: dict, data_sha256: str) -> tuple[dict, list]:
    results, pending = {}, []
    for origin, stage, family, target, seed in _neural_schedule(protocol):
        name = f"{origin}-{stage}-{family}-{target}-{seed}"
        directory = root / name
        path = directory / "manifest.json"
        if not path.exists():
            pending.append(name)
            continue
        model = _json(path)
        if (
            (model["label_origin"], model["stage"], model["family"], model["seed"])
            != (origin, stage, family, seed)
            or model["stage_data_sha256"] != data_sha256
            or model["protocol_sha256"] != digest(PROTOCOL_FILE)
            or target not in model["validation_metrics"]
        ):
            raise ValueError(f"Incompatible completed neural result in {name}.")
        _verify_file(directory / "weights.pt", model["weights_sha256"])
        _verify_file(
            directory / "validation-predictions.npz",
            model["validation_predictions_sha256"],
        )
        results[name] = {
            "manifest_sha256": digest(path),
            "best_epoch": model["best_epoch"],
            "validation_metrics": model["validation_metrics"],
            "seed_group": f"{origin}/{stage}/{family}/{target}",
            "seed": seed,
        }
    return results, pending


def inventory(data: Path, classical: Path, neural: Path) -> dict:
    protocol = read_yaml(PROTOCOL_FILE)
    data_sha256 = digest(data / "manifest.json")
    trees, trees_needed = _classical(classical, protocol, data_sha256)
    networks, networks_needed = _neural(neural, protocol, data_sha256)
    seed_scores = defaultdict(list)
    seed_predictions = defaultdict(list)
    for run, model in networks.items():
        group = model["seed_group"]
        target = group.rsplit("/", 1)[-1]
        name = protocol["application_targets"][target]["primary"]
        seed_scores[group].append(model["validation_metrics"][target][name])
        with np.load(
            neural / run / "validation-predictions.npz", allow_pickle=False
        ) as data:
            seed_predictions[group].append(data[target])
    return {
        "stage_data_sha256": data_sha256,
        "validation_fold": "validation_select",
        "classical": {"completed": trees, "pending": trees_needed},
        "neural": {"completed": networks, "pending": networks_needed},
        "neural_seed_summary": {
            name: {
                "completed_seeds": len(values),
                "scored_seeds": sum(value is not None for value in values),
                "mean": float(np.mean(known))
                if (known := [value for value in values if value is not None])
                else None,
                "standard_deviation": float(np.std(known, ddof=1))
                if len(known) > 1
                else None,
                "prediction_spread": _predictive_spread(seed_predictions[name]),
            }
            for name, values in seed_scores.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--classical", type=Path, required=True)
    parser.add_argument("--neural", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    data, classical, neural, output = (
        item.resolve() for item in (args.data, args.classical, args.neural, args.output)
    )
    if (
        any(
            not item.is_relative_to(ROOT / ".local" / "d3")
            for item in (data, classical, neural, output)
        )
        or output.exists()
    ):
        raise SystemExit("Use local D3 paths and a new report file.")
    summary = inventory(data, classical, neural)
    if args.require_complete and (
        summary["classical"]["pending"] or summary["neural"]["pending"]
    ):
        raise SystemExit("Scheduled development experiments remain incomplete.")
    write_json(output, summary)
    for name in ("classical", "neural"):
        print(
            f"{name}: {len(summary[name]['completed'])} complete, {len(summary[name]['pending'])} pending."
        )


if __name__ == "__main__":
    main()
