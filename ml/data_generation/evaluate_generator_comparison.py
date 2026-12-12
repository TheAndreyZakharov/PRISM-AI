"""Score previously fitted comparison artifacts on development or sealed holdout."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier

from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_comparison_inputs import (
    PROTOCOL,
    comparison_protocol,
    development_data,
    holdout_data,
)
from ml.data_generation.generator_comparison_metrics import (
    UTILITY_METRICS,
    comparison_reference,
    describe,
    fidelity,
    predictive_utility,
    summarize,
)
from ml.data_generation.generator_comparison_models import METHODS
from ml.data_generation.generator_evidence import digest, write_json


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _evaluation_hashes() -> dict:
    paths = (
        Path(__file__),
        Path(__file__).with_name("generator_comparison_inputs.py"),
        Path(__file__).with_name("generator_comparison_metrics.py"),
    )
    return {path.name: digest(path) for path in paths}


def _committed_freeze(path: Path) -> dict:
    relative = path.relative_to(ROOT).as_posix()
    revision = subprocess.run(
        ["git", "show", f"HEAD:{relative}"], cwd=ROOT, check=False, capture_output=True
    )
    if revision.returncode != 0 or revision.stdout != path.read_bytes():
        raise ValueError(
            "Commit the exact development freeze receipt before evaluating test."
        )
    return _json(path)


def _artifact(base: Path, receipt: dict) -> Path:
    path = (base / receipt["path"]).resolve()
    if not path.is_relative_to(base) or digest(path) != receipt["sha256"]:
        raise ValueError(f"Invalid comparison artifact {path.name}.")
    return path


def _relationship_errors(actual, synthesized) -> dict:
    correlation = []
    for pair, item in actual["spearman"].items():
        a, b = item["rho"], synthesized["spearman"][pair]["rho"]
        if a is not None and b is not None:
            correlation.append(abs(a - b))
    rates, absent = [], 0
    for context, groups in actual["conditional_hiring"].items():
        for level, statistics in groups.items():
            comparison = synthesized["conditional_hiring"][context].get(level)
            if comparison is None:
                absent += 1
            else:
                rates.append(abs(statistics["rate"] - comparison["rate"]))
    return {
        "mean_abs_spearman_difference": float(np.mean(correlation))
        if correlation
        else None,
        "compared_correlation_pairs": len(correlation),
        "mean_abs_conditional_rate_difference": float(np.mean(rates))
        if rates
        else None,
        "compared_condition_groups": len(rates),
        "missing_condition_groups": absent,
    }


def _read_fits(artifact_root: Path, protocol: dict, inputs: dict) -> tuple[dict, dict]:
    manifests, hashes = {}, {}
    for method in (*METHODS, "source_baseline"):
        base = (artifact_root / method).resolve()
        if (
            not base.is_relative_to(artifact_root)
            or _json(base / "inputs.json") != inputs
        ):
            raise ValueError(f"Development input receipt differs for {method}.")
        path = base / "manifest.json"
        manifest = _json(path)
        if (
            manifest["method"] != method
            or [run["seed"] for run in manifest["runs"]] != protocol["seeds"]
        ):
            raise ValueError(f"Missing or invalid runs for {method}.")
        for run in manifest["runs"]:
            for artifact in run["artifacts"].values():
                _artifact(base, artifact)
        manifests[method] = manifest
        hashes[method] = digest(path)
    return manifests, hashes


def _evaluate_run(base, run, train, evaluation, config, reference, reference_profile):
    samples = run["artifacts"].get("samples")
    generated = pd.read_parquet(_artifact(base, samples)) if samples else train
    if len(generated) != config["sample_rows"] or not generated.columns.equals(
        train.columns
    ):
        raise ValueError("The evaluated table differs from the benchmark schema.")
    profile = describe(generated, config, reference)
    catboost = None
    classes = set(generated[config["target"]])
    classifier = run["artifacts"].get("classifier")
    if not classes <= {"0", "1"} or bool(classifier) != (len(classes) == 2):
        raise ValueError("The saved classifier does not match the generated target.")
    if classifier:
        model = CatBoostClassifier()
        model.load_model(_artifact(base, classifier))
        catboost = predictive_utility(model, evaluation, config["target"])
    return {
        "seed": run["seed"],
        "generator_seconds": run["generator_seconds"],
        "model": run["model"],
        "metrics": {
            **fidelity(evaluation, generated, config, reference),
            **_relationship_errors(reference_profile, profile),
        },
        "profile": profile,
        "catboost": catboost,
        "catboost_status": "evaluated" if catboost else "single_class_synthetic_target",
    }


def evaluate(artifact_root: Path, freeze: Path | None) -> dict:
    config = comparison_protocol()
    train, development, inputs = development_data(config)
    manifests, hashes = _read_fits(artifact_root, config, inputs)
    if freeze is None:
        source, fold = development, config["source_development_fold"]
    else:
        locked = _committed_freeze(freeze)
        if (
            locked["protocol_sha256"] != digest(PROTOCOL)
            or locked["fit_manifests"] != hashes
            or locked["evaluation_sources"] != _evaluation_hashes()
        ):
            raise ValueError(
                "Current comparison files differ from the holdout freeze receipt."
            )
        source, fold = holdout_data(config), config["source_holdout_fold"]
    reference = comparison_reference(train, config)
    source_profile = describe(source, config, reference)
    scores, summary = {}, {}
    for method, manifest in manifests.items():
        seed_results = [
            _evaluate_run(
                artifact_root / method,
                run,
                train,
                source,
                config,
                reference,
                source_profile,
            )
            for run in manifest["runs"]
        ]
        scores[method] = seed_results
        aggregates = {
            "generator_seconds": [item["generator_seconds"] for item in seed_results]
        }
        aggregates.update(
            {
                label: [item["metrics"][label] for item in seed_results]
                for label in ("average_ks", "average_js")
            }
        )
        aggregates.update(
            {
                label: [
                    item["catboost"][label] for item in seed_results if item["catboost"]
                ]
                for label in UTILITY_METRICS
            }
        )
        summary[method] = {
            key: summarize(vals, config) for key, vals in aggregates.items()
        }
    return {
        "protocol_sha256": digest(PROTOCOL),
        "evaluation_sources": _evaluation_hashes(),
        "fit_manifests": hashes,
        "fold": fold,
        "inputs": inputs,
        "source_profile": source_profile,
        "histogram_cutpoints": {
            k: v[1:-1].tolist() for k, v in reference["histogram_edges"].items()
        },
        "conditional_cutpoints": reference["conditional_edges"][1:-1].tolist(),
        "results": scores,
        "summary": summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frozen-receipt", type=Path)
    args = parser.parse_args()
    artifacts, output = args.artifacts.resolve(), args.output.resolve()
    if not artifacts.is_relative_to(ROOT / ".local" / "c5"):
        raise SystemExit("Use comparison artifacts under .local/c5 in this repository.")
    if not output.is_relative_to(ROOT) or output.exists():
        raise SystemExit("Use a new result path inside the repository.")
    freeze = args.frozen_receipt.resolve() if args.frozen_receipt else None
    if freeze and not freeze.is_relative_to(ROOT):
        raise SystemExit("Use a freeze receipt inside the repository.")
    results = evaluate(artifacts, freeze)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, results)
    print(
        f"Scored {len(results['results'])} methods and baseline on {results['fold']}."
    )


if __name__ == "__main__":
    main()
