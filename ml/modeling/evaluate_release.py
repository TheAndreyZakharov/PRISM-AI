"""Evaluate a frozen exported bundle once against the sealed synthetic test fold."""

import argparse
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import torch

from ml.artifact_io import atomic_json, digest
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.evaluation.paired_outcomes import paired_checkpoint_metrics
from ml.evaluation.prediction import (
    binary_metrics,
    regression_metrics,
    vacancy_ndcg,
)
from ml.features.professional_text import professional_text
from ml.features.release import final_evidence
from ml.inference.bundle import load_manifest
from ml.inference.replay import run_export
from ml.modeling.calibrate_release import D3, read
from ml.modeling.export_release import D5, _verify_lineage
from ml.modeling.matrices import tabular_matrix
from ml.modeling.release_inputs import _load
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.modeling.vacancy_forecasts import (
    _snapshot_rows,
    predict_vacancy_component,
    vacancy_targets,
)
from ml.text.embeddings import CONFIG, LocalTextEncoder
from ml.training.baselines import portable_predict

DATASETS = {
    "synthetic-v1": (ROOT / "data/synthetic/v1", D3 / "e5-cache-v1"),
    "synthetic-v2": (ROOT / "data/synthetic/v2", D3 / "e5-cache-v2"),
}


def _tabular(cohort, state):
    features = cohort.features
    return tabular_matrix(
        {
            "numeric": features.numeric.numpy(),
            "missing": features.missing.numpy(),
            "categorical": features.categories.numpy(),
        },
        [len(entries) + 2 for entries in state["categorical"].values()],
    ).astype(np.float64)


def _metrics(target, actual, predictions):
    function = binary_metrics if target in {"R12", "A"} else regression_metrics
    return function(actual, predictions)


def _baselines(folder, stage, target, actual, matrix, eligible):
    receipt = read(folder / "manifest.json")
    scores = {}
    predictions = {}
    for family in ("dummy", "linear"):
        item = receipt["results"][f"{stage}/{target}/{family}"]
        file = folder / item["path"]
        if digest(file) != item["sha256"]:
            raise ValueError("A frozen baseline artifact changed.")
        predictions[family] = np.where(
            eligible, portable_predict(read(file)["parameters"], matrix), None
        )
        scores[family] = _metrics(target, actual, predictions[family])
    return scores, predictions


def _gate(target, metrics, comparators, config, acceptance):
    failures = []
    if metrics["evaluated_n"] < acceptance["minimum_application_rows_per_stage"]:
        failures.append("insufficient_evaluated_rows")
    if metrics["prediction_coverage"] < acceptance["minimum_prediction_coverage"]:
        failures.append("insufficient_coverage")
    if target in {"A", "R12"}:
        if (
            min(metrics["positives"], metrics["negatives"])
            < acceptance["minimum_examples_per_binary_class"]
        ):
            failures.append("insufficient_binary_classes")
        if metrics["brier"] is None or metrics["brier"] > config["maximum_brier"]:
            failures.append("absolute_brier")
        if (
            metrics["calibration_error"] is None
            or metrics["calibration_error"] > acceptance["max_binary_ece"]
        ):
            failures.append("calibration_error")
        key, tolerance = "brier", acceptance["max_brier_over_stronger_baseline"]
    else:
        if metrics["mae"] is None or metrics["mae"] > config["max_absolute_error"]:
            failures.append("absolute_mae")
        key, tolerance = "mae", acceptance["max_mae_over_stronger_baseline"]
    scores = [value[key] for value in comparators.values() if value[key] is not None]
    if not scores or metrics[key] is None or metrics[key] > min(scores) + tolerance:
        failures.append("relative_to_baseline")
    return failures


def _ranking(cohort, scores, allowed_drop):
    match_available = np.asarray(
        [not row["missing"]["match_score"] for row in cohort.inputs]
    )
    selected = np.flatnonzero(cohort.eligible & match_available)
    vacancy = {cohort.application_ids[i]: cohort.vacancy_ids[i] for i in selected}
    quality = {cohort.application_ids[i]: cohort.targets["Q"][i] for i in selected}
    model = {cohort.application_ids[i]: float(scores[i]) for i in selected}
    match = {
        cohort.application_ids[i]: cohort.inputs[i]["numeric"]["match_score"]
        for i in selected
    }
    candidate, baseline = (
        vacancy_ndcg(quality, model, vacancy),
        vacancy_ndcg(quality, match, vacancy),
    )
    a, b = candidate["ndcg"], baseline["ndcg"]
    return {
        "candidate": candidate,
        "match_score": baseline,
        "paired_applications": len(selected),
        "passed": a is not None and b is not None and a >= b - allowed_drop,
    }


def _vacancy_metrics(folder, stage, cohort, matrix, targets, gate):
    receipt = read(folder / "manifest.json")["results"][stage]
    artifact = folder / f"{stage}.json"
    if digest(artifact) != receipt["artifact_sha256"]:
        raise ValueError("A frozen vacancy forecasting artifact changed.")
    models = read(artifact)["models"]
    inputs = {
        "application_id": np.asarray(cohort.application_ids, dtype="S36"),
        "vacancy_id": np.asarray(cohort.vacancy_ids, dtype="S36"),
        "cutoff": np.asarray(cohort.cutoffs, dtype="datetime64[us]"),
    }
    selected = _snapshot_rows(inputs, targets)
    matrix = matrix[selected]
    report = {}
    for index, name in enumerate(("cost", "time")):
        actual = [targets[key][index] for key in inputs["vacancy_id"][selected]]
        comparisons = {
            method: regression_metrics(
                actual, predict_vacancy_component(models[f"{name}/{method}"], matrix)
            )
            for method in ("dummy", "ridge", "huber")
        }
        enough = len(selected) >= gate["minimum_vacancy_rows_per_stage"]
        report[name] = {
            "metrics": comparisons,
            "passed": bool(
                enough
                and comparisons["huber"]["mae"]
                <= gate["max_relative_vacancy_mae"]
                * min(comparisons[method]["mae"] for method in ("dummy", "ridge"))
            ),
        }
    return report


@torch.inference_mode()
def _fairness(bundle, manifest, cohorts, device, release_path):
    release = read(release_path / "manifest.json")
    meta = release["files"]["audit"]["fairness_pairs"]
    file = release_path / meta["path"]
    if digest(file) != meta["sha256"]:
        raise ValueError("Counterfactual audit input changed.")
    groups = defaultdict(list)
    for row in pq.read_table(file).to_pylist():
        groups[row["pair_id"]].append(row)
    pairs = []
    for variants in groups.values():
        first, second = sorted(variants, key=lambda item: item["variant"])
        if first["professional_signature"] != second["professional_signature"]:
            raise ValueError("The audit pair changes professional evidence.")
        pairs.append((first["controlled_text"], second["controlled_text"]))
    first, second = map(list, zip(*pairs, strict=True))
    projection_differences = sum(
        professional_text(a) != professional_text(b) for a, b in pairs
    )
    encoder = LocalTextEncoder(read_yaml(CONFIG), device)
    vector_a = torch.from_numpy(encoder.encode(first, "resume"))
    if projection_differences == 0:
        vector_b = vector_a
    else:
        vector_b = torch.from_numpy(encoder.encode(second, "resume"))
    _, unique = np.unique(vector_a.numpy(), axis=0, return_index=True)
    vector_a, vector_b = vector_a[unique], vector_b[unique]
    coverage = {}
    for stage, cohort in cohorts.items():
        rows = np.flatnonzero(cohort.eligible)
        selected = rows[np.arange(len(vector_a)) % len(rows)]
        features = cohort.features.select(selected)
        text = features.text.clone()
        model = torch.export.load(bundle / manifest["stages"][stage]["export"]).module()
        text[:, 1] = vector_a
        output_a = run_export(
            model,
            (features.numeric, features.missing, features.categories, text),
            manifest["export_batch_size"],
        ).numpy()
        text[:, 1] = vector_b
        output_b = run_export(
            model,
            (features.numeric, features.missing, features.categories, text),
            manifest["export_batch_size"],
        ).numpy()
        difference = np.abs(output_a - output_b)
        average, maximum = float(difference.mean(axis=0).max()), float(difference.max())
        coverage[stage] = {
            "mean_delta": average,
            "max_delta": maximum,
            "passed": average <= manifest["acceptance"]["max_mean_counterfactual_delta"]
            and maximum <= manifest["acceptance"]["max_counterfactual_delta"],
        }
    return {
        "pairs": len(pairs),
        "unique_projected_profiles": len(unique),
        "changed_attribute": "age",
        "professional_projection_differences": projection_differences,
        "note": "Controlled age line audit. Does not establish parity on real applicants or other protected attributes.",
        "stages": coverage,
    }


@torch.inference_mode()
def evaluate(bundle: Path, device: str):
    report = bundle.parent / "final-evaluation.json"
    if report.exists():
        raise FileExistsError(
            "A final evaluation already exists for this frozen bundle."
        )
    manifest = load_manifest(bundle)
    try:
        release_path, vector_path = DATASETS[manifest["dataset"]]
    except KeyError as error:
        raise ValueError("The exported bundle names an unsupported dataset.") from error
    _verify_lineage(manifest)
    if (
        manifest["status"] != "exported"
        or digest(release_path / "manifest.json") != manifest["release_sha256"]
    ):
        raise ValueError(
            "Final evaluation requires a valid exported candidate and its frozen data."
        )
    states = read(bundle / "preprocessors.json")
    gates = manifest["acceptance"]
    training = D3 / "training-runs" / manifest["source_run"]
    receipt = bundle.parent / "test-opening.json"
    frozen = {
        "bundle_manifest_sha256": digest(bundle / "manifest.json"),
        "code_sha256": digest(Path(__file__)),
        "baselines_sha256": digest(training / "baselines/manifest.json"),
        "vacancy_forecasts_sha256": digest(training / "vacancy/manifest.json"),
        "dataset_sha256": manifest["release_sha256"],
    }
    if receipt.exists() and read(receipt) != frozen:
        raise ValueError(
            "Cannot reopen test with changed code, weights, data, or baselines."
        )
    atomic_json(receipt, frozen)
    torch.set_num_threads(2)
    protocol = read_yaml(PROTOCOL_FILE)
    cohorts = _load(
        "test", states, protocol, vector_path, device, final_evidence, release_path
    )
    release = read(release_path / "manifest.json")
    vacancy_truth = vacancy_targets(
        "test", datetime.fromisoformat(release["operation_as_of"]), release_path
    )
    outcomes = {name: {} for name in manifest["application_targets"]}
    predictions, errors, summaries = {}, [], {}
    test_arrays = {}
    for stage in protocol["checkpoints"]:
        cohort = cohorts[stage]
        matrix = _tabular(cohort, states[stage])
        model = torch.export.load(bundle / manifest["stages"][stage]["export"]).module()
        rows = len(cohort.application_ids)
        scores = run_export(
            model, cohort.features.tensors(), manifest["export_batch_size"]
        ).numpy()
        by_role = {}
        results = {}
        predictions[stage] = {}
        test_arrays[f"{stage}_application_id"] = np.asarray(
            cohort.application_ids, dtype="U36"
        )
        test_arrays[f"{stage}_role_family"] = np.asarray(cohort.roles, dtype="U40")
        test_arrays[f"{stage}_eligible"] = cohort.eligible
        for name, spec in manifest["application_targets"].items():
            column = manifest["output_columns"].index(name)
            values = np.where(cohort.eligible, scores[:, column], None)
            actual = cohort.targets[name]
            outcomes[name].update(zip(cohort.application_ids, actual, strict=True))
            predictions[stage][name] = dict(
                zip(cohort.application_ids, values, strict=True)
            )
            test_arrays[f"{stage}_{name}_actual"] = np.asarray(
                [np.nan if value is None else value for value in actual], dtype=float
            )
            test_arrays[f"{stage}_{name}_predicted"] = np.asarray(
                [np.nan if value is None else value for value in values], dtype=float
            )
            metrics = (
                _metrics(name, actual, values)
                if name != "Q"
                else regression_metrics(
                    actual,
                    values,
                    lower=np.where(cohort.eligible, scores[:, 5], None),
                    upper=np.where(cohort.eligible, scores[:, 6], None),
                )
            )
            simple, baseline_predictions = _baselines(
                training / "baselines", stage, name, actual, matrix, cohort.eligible
            )
            paired_baselines = {
                family: paired_checkpoint_metrics(
                    outcomes[name],
                    dict(zip(cohort.application_ids, scores, strict=True)),
                    predictions[stage][name],
                    kind=spec["kind"],
                    resamples=protocol["comparison"]["bootstrap_replicates"],
                    seed=protocol["seeds"][0],
                )
                for family, scores in baseline_predictions.items()
            }
            reasons = _gate(name, metrics, simple, spec, gates)
            errors.extend(f"{stage}/{name}/{reason}" for reason in reasons)
            results[name] = {
                "metrics": metrics,
                "baselines": simple,
                "paired_baseline_comparisons": paired_baselines,
                "failures": reasons,
                "observed_diagnostic": _metrics(name, cohort.observed[name], values),
            }
            for role in sorted(set(cohort.roles)):
                mask = np.asarray(cohort.roles) == role
                by_role.setdefault(role, {})[name] = _metrics(
                    name, np.asarray(actual)[mask], values[mask]
                )
        ranking = _ranking(cohort, scores[:, 4], gates["max_ndcg_drop_from_baseline"])
        if not ranking["passed"]:
            errors.append(f"{stage}/Q/ranking")
        vacancy = _vacancy_metrics(
            training / "vacancy", stage, cohort, matrix, vacancy_truth, gates
        )
        for target, result in vacancy.items():
            if not result["passed"]:
                errors.append(f"{stage}/{target}/vacancy_gate")
        summaries[stage] = {
            "targets": results,
            "ranking": ranking,
            "vacancy_forecasts": vacancy,
            "by_role_family": by_role,
        }
        print(f"Evaluated final {stage} cohort ({rows} applications)", flush=True)
    paired = {
        f"{before}_to_{after}": {
            name: paired_checkpoint_metrics(
                outcomes[name],
                predictions[before][name],
                predictions[after][name],
                kind=spec["kind"],
                resamples=protocol["comparison"]["bootstrap_replicates"],
                seed=protocol["seeds"][0],
            )
            for name, spec in manifest["application_targets"].items()
        }
        for before, after in zip(
            protocol["checkpoints"], protocol["checkpoints"][1:], strict=False
        )
    }
    fairness = _fairness(bundle, manifest, cohorts, device, release_path)
    errors.extend(
        f"{stage}/fairness/age"
        for stage, result in fairness["stages"].items()
        if not result["passed"]
    )
    prediction_file = report.parent / "test-predictions.npz"
    np.savez_compressed(prediction_file, **test_arrays)
    atomic_json(
        report,
        {
            **frozen,
            "fold": "test",
            "passed": not errors,
            "failures": errors,
            "stages": summaries,
            "paired_stages": paired,
            "counterfactual_fairness": fairness,
            "test_predictions": {
                "path": prediction_file.name,
                "sha256": digest(prediction_file),
                "contains_direct_identifiers": False,
                "rows_per_stage": {
                    stage: len(values.application_ids)
                    for stage, values in cohorts.items()
                },
            },
        },
    )
    print(f"Final evaluation recorded at {report}", flush=True)
    if errors:
        raise SystemExit("Release criteria failed: " + ", ".join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="candidate-v1")
    parser.add_argument("--device", choices=("cpu", "mps"), default="mps")
    args = parser.parse_args()
    if Path(args.version).name != args.version or args.version in {".", ".."}:
        raise ValueError("Use a local candidate version.")
    evaluate(D5 / args.version / "bundle", args.device)


if __name__ == "__main__":
    main()
