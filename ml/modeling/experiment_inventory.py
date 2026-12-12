"""Verify completed classical and neural development fits against the full schedule."""

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
from math import isclose, isfinite
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.modeling.classical import SEARCH, _schedule
from ml.modeling.matrices import load_stage
from ml.modeling.stage_data import PROTOCOL_FILE

MODEL_CONFIG = ROOT / "data/config/neural_architecture_v1.yml"
MODEL_CODE = ROOT / "ml/neural/models.py"
TRAINER_CODE = Path(__file__).with_name("neural_fitting.py")
ATOL = 1e-12


@dataclass(frozen=True)
class Cohort:
    training_rows: int
    observed_training_rows: int
    observed_validation: np.ndarray
    labels: dict[str, dict[str, np.ndarray]]
    roles: np.ndarray


def _cohort(data: Path, stage: str, heads: list[str]) -> Cohort:
    training, train_spec = load_stage(data, "train", stage)
    validation, valid_spec = load_stage(data, "validation_select", stage)
    columns = valid_spec["target_columns"]
    if train_spec["target_columns"] != columns:
        raise ValueError(f"Different training and validation targets at {stage}.")
    positions = [columns.index(target) for target in heads]
    train_observed = np.isfinite(training["observed"][:, positions]).any(axis=1)
    valid_observed = np.isfinite(validation["observed"][:, positions]).any(axis=1)
    labels = {
        "potential": dict(zip(columns, validation["potential"].T, strict=True)),
        "observed": dict(
            zip(columns, validation["observed"][valid_observed].T, strict=True)
        ),
    }
    return Cohort(
        len(training["application_id"]),
        int(train_observed.sum()),
        valid_observed,
        labels,
        validation["role_family"],
    )


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _verify_file(path: Path, sha256: str) -> None:
    if (
        not path.resolve().is_relative_to(path.parent.resolve())
        or digest(path) != sha256
    ):
        raise ValueError(f"Changed fitted experiment artifact: {path.name}.")


def _verify_score(expected, scores, values, primary, scope):
    if (
        scores.shape != expected.shape
        or scores.ndim != 1
        or not np.isfinite(scores).all()
        or ((scores < 0) | (scores > 1)).any()
    ):
        raise ValueError(f"Invalid prediction values for {scope}.")
    known = np.isfinite(expected)
    count = int(known.sum())
    if (
        values["eligible_n"] != count
        or values["evaluated_n"] != count
        or values["prediction_coverage"] != (1.0 if count else None)
    ):
        raise ValueError(f"Incorrect outcome support for {scope}.")
    if primary == "brier":
        positives = int(expected[known].sum())
        if (values["positives"], values["negatives"]) != (positives, count - positives):
            raise ValueError(f"Incorrect binary class support for {scope}.")
    saved = values[primary]
    if count:
        error = scores[known].astype(np.float64) - expected[known]
        exact = float(np.mean(np.abs(error) if primary == "mae" else np.square(error)))
        if saved is None or not isclose(saved, exact, rel_tol=0, abs_tol=ATOL):
            raise ValueError(f"Stored {primary} does not reproduce for {scope}.")
    elif saved is not None:
        raise ValueError(f"A metric was recorded without outcomes for {scope}.")


def _verify_metrics(expected, scores, metrics, group_metrics, roles, primary, scope):
    _verify_score(expected, scores, metrics, primary, scope)
    families = {role.decode("ascii"): roles == role for role in np.unique(roles)}
    if set(group_metrics) != set(families):
        raise ValueError(f"Incomplete role metrics for {scope}.")
    for role, mask in families.items():
        _verify_score(
            expected[mask],
            scores[mask],
            group_metrics[role],
            primary,
            f"{scope}/{role}",
        )


def _verify_epochs(model, settings, name):
    records = model["records"]
    if (
        not 1 <= len(records) <= settings["max_epochs"]
        or [record["epoch"] for record in records] != list(range(1, len(records) + 1))
        or any(
            not isfinite(record[key]) or record[key] < 0
            for record in records
            for key in ("train_loss", "validation_loss", "seconds")
        )
    ):
        raise ValueError(f"Incomplete epoch history at {name}.")
    patience = settings["early_stopping_patience"]
    best = records[0]
    for record in records[1:]:
        if record["epoch"] - best["epoch"] > patience:
            raise ValueError(f"Epochs continued past early stopping at {name}.")
        if record["validation_loss"] < best["validation_loss"]:
            best = record
    remaining = len(records) - best["epoch"]
    if (
        best["epoch"] != model["best_epoch"]
        or best["validation_loss"] != model["best_validation_loss"]
        or (len(records) < settings["max_epochs"] and remaining != patience)
    ):
        raise ValueError(f"Saved checkpoint selection or early stop differs at {name}.")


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


def _classical(
    root: Path, protocol: dict, binding: dict, cohorts: dict
) -> tuple[dict, list]:
    results, pending = {}, []
    required = protocol["comparison"]["classical_trials_per_family_and_task"]
    seeds, search = protocol["seeds"], read_yaml(SEARCH)
    provenance = {
        **binding,
        "search_sha256": digest(SEARCH),
        "training_code_sha256": digest(Path(__file__).with_name("classical.py")),
    }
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
        cohort = cohorts[stage]
        actual = cohort.labels["potential"][target]
        task = f"{stage}/{target}/{family}"
        inputs = {
            **provenance,
            "task": task,
            "train_rows": cohort.training_rows,
            "validation_rows": len(actual),
        }
        if (
            any(model.get(key) != value for key, value in inputs.items())
            or _json(store / "inputs.json") != inputs
            or len(model["trials"]) != required
            or {trial["index"] for trial in model["trials"]} != set(range(required))
            or [trial["seed"] for trial in model["refits"]] != seeds
        ):
            raise ValueError(f"Incomplete or incompatible classical result at {name}.")
        schedule = _schedule(search[family], required, seeds[0], task)
        trials = model["trials"]
        if any(
            trial["parameters"] != schedule[trial["index"]]
            or not isfinite(trial["objective"])
            or not 0 <= trial["objective"] <= 1
            or not isfinite(trial["seconds"])
            or trial["seconds"] < 0
            for trial in trials
        ):
            raise ValueError(
                f"Trial history differs from the frozen schedule at {name}."
            )
        best = min(trials, key=lambda trial: trial["objective"])
        if (model["best_parameters"], model["best_objective"]) != (
            best["parameters"],
            best["objective"],
        ):
            raise ValueError(
                f"Stored study winner differs from the trial history at {name}."
            )
        metric = targets[target]["primary"]
        values, predictions = [], []
        for fit in model["refits"]:
            seed = fit["seed"]
            _verify_file(store / f"seed-{seed}.joblib", fit["artifact_sha256"])
            _verify_file(
                store / f"seed-{seed}-validation.npy",
                fit["validation_predictions_sha256"],
            )
            scores = np.load(store / f"seed-{seed}-validation.npy", allow_pickle=False)
            _verify_metrics(
                actual,
                scores,
                fit["metrics"],
                fit["by_role"],
                cohort.roles,
                metric,
                f"{name}/{seed}",
            )
            predictions.append(scores)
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


def _neural(
    root: Path, protocol: dict, binding: dict, cohorts: dict, config: dict
) -> tuple[dict, list, dict]:
    results, pending = {}, []
    groups = defaultdict(dict)
    devices = {}
    embedding_binding = None
    provenance = {
        **binding,
        "architecture_config_sha256": digest(MODEL_CONFIG),
        "architecture_code_sha256": digest(MODEL_CODE),
        "trainer_sha256": digest(TRAINER_CODE),
    }
    for origin, stage, family, target, seed in _neural_schedule(protocol):
        name = f"{origin}-{stage}-{family}-{target}-{seed}"
        directory = root / name
        path = directory / "manifest.json"
        if not path.exists():
            pending.append(name)
            continue
        model = _json(path)
        cohort = cohorts[stage]
        labels = cohort.labels[origin]
        task_heads = (
            config["primary_target_heads"]
            if family == "multitask_ft_transformer"
            else [target]
        )
        targets = set(task_heads) | {target}
        roles = (
            cohort.roles
            if origin == "potential"
            else cohort.roles[cohort.observed_validation]
        )
        expected = {
            **provenance,
            "label_origin": origin,
            "stage": stage,
            "family": family,
            "seed": seed,
            "targets": task_heads,
            "training_rows": cohort.training_rows
            if origin == "potential"
            else cohort.observed_training_rows,
            "validation_rows": len(roles),
        }
        receipt = _json(directory / "inputs.json")
        cache = (model["embedding_cache_sha256"], model["torch"])
        device = model["device"]
        group = (origin, stage, family)
        if embedding_binding is None:
            embedding_binding = cache
        if (
            any(
                model.get(key) != value or receipt.get(key) != value
                for key, value in expected.items()
            )
            or any(model.get(key) != value for key, value in receipt.items())
            or cache != embedding_binding
            or set(model["validation_metrics"]) != targets
            or device not in {"cpu", "mps"}
            or devices.setdefault(group, device) != device
        ):
            raise ValueError(f"Incompatible completed neural result in {name}.")
        _verify_epochs(model, config["training"], name)
        _verify_file(directory / "weights.pt", model["weights_sha256"])
        predictions = directory / "validation-predictions.npz"
        _verify_file(predictions, model["validation_predictions_sha256"])
        with np.load(predictions, allow_pickle=False) as archive:
            if set(archive.files) != targets:
                raise ValueError(f"Wrong prediction heads in {name}.")
            for head in sorted(targets):
                scores = archive[head]
                metric = protocol["application_targets"][head]["primary"]
                measured = model["validation_metrics"][head]
                _verify_metrics(
                    labels[head],
                    scores,
                    measured,
                    {role: values[head] for role, values in model["by_role"].items()},
                    roles,
                    metric,
                    f"{name}/{head}",
                )
                groups[f"{origin}/{stage}/{family}/{head}"][seed] = (
                    measured[metric],
                    scores,
                )
        results[name] = {
            "manifest_sha256": digest(path),
            "best_epoch": model["best_epoch"],
            "validation_metrics": model["validation_metrics"],
            "seed_group": f"{origin}/{stage}/{family}/{target}",
            "seed": seed,
            "device": device,
        }
    summaries = {}
    for name, group in groups.items():
        values = [value for value, _ in group.values()]
        known = [value for value in values if value is not None]
        summaries[name] = {
            "completed_seeds": len(values),
            "scored_seeds": len(known),
            "mean": float(np.mean(known)) if known else None,
            "standard_deviation": float(np.std(known, ddof=1))
            if len(known) > 1
            else None,
            "by_seed": {str(seed): value for seed, (value, _) in group.items()},
            "prediction_spread": _predictive_spread(
                [scores for _, scores in group.values()]
            ),
        }
    return results, pending, summaries


def inventory(data: Path, classical: Path, neural: Path) -> dict:
    protocol = read_yaml(PROTOCOL_FILE)
    config = read_yaml(MODEL_CONFIG)
    binding = {
        "stage_data_sha256": digest(data / "manifest.json"),
        "protocol_sha256": digest(PROTOCOL_FILE),
    }
    cohorts = {
        stage: _cohort(data, stage, config["primary_target_heads"])
        for stage in protocol["checkpoints"]
    }
    trees, trees_needed = _classical(classical, protocol, binding, cohorts)
    networks, networks_needed, seed_summaries = _neural(
        neural, protocol, binding, cohorts, config
    )
    return {
        **binding,
        "validation_fold": "validation_select",
        "classical": {"completed": trees, "pending": trees_needed},
        "neural": {"completed": networks, "pending": networks_needed},
        "neural_seed_summary": seed_summaries,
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
