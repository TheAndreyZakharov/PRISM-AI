"""Fit development-only generator comparisons and retain artifacts for evaluation."""

import argparse
import os
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_comparison_inputs import (
    comparison_protocol,
    development_data,
)
from ml.data_generation.generator_comparison_models import METHODS, generate
from ml.data_generation.generator_evidence import digest, write_json
from ml.data_generation.source_diagnostics import boosted


def fit_classifier(rows, config: dict, seed: int):
    target = config["target"]
    features = rows.drop(columns=[target])
    categories = [field for field in config["categorical_columns"] if field != target]
    return boosted(
        features, rows[target], categories, {"kind": "classification"}, seed, None
    )


def fit(destination: Path, method: str) -> None:
    config = comparison_protocol()
    os.environ.setdefault(
        "LOKY_MAX_CPU_COUNT", str(config["sdv_models"]["cpu_threads"])
    )
    train, _, receipt = development_data(config)
    destination.mkdir(parents=True, exist_ok=False)
    write_json(destination / "inputs.json", receipt)
    versions = {
        name: version(name)
        for name in ("catboost", "numpy", "pandas", "scipy", "sdv", "torch")
    }
    receipts = []
    for seed in config["seeds"]:
        start = perf_counter()
        if method == "source_baseline":
            rows, details = train, {}
        else:
            rows, details = generate(method, train, config, seed)
        generator_seconds = perf_counter() - start
        if rows.shape != (
            config["sample_rows"],
            len(train.columns),
        ) or not rows.columns.equals(train.columns):
            raise ValueError(f"Unexpected generated shape for {method}, seed {seed}.")
        artifacts = {}
        if method != "source_baseline":
            output = destination / f"{seed}.parquet"
            rows.to_parquet(output, compression="snappy", index=False)
            artifacts["samples"] = {"path": output.name, "sha256": digest(output)}
        class_counts = {
            str(label): int(count)
            for label, count in rows[config["target"]].value_counts().items()
        }
        if set(class_counts) == {"0", "1"}:
            model = fit_classifier(rows, config, seed)
            classifier = destination / f"{seed}.cbm"
            model.save_model(classifier)
            artifacts["classifier"] = {
                "path": classifier.name,
                "sha256": digest(classifier),
            }
        run = {
            "seed": seed,
            "rows": len(rows),
            "generator_seconds": generator_seconds,
            "class_counts": class_counts,
            "model": details,
            "artifacts": artifacts,
        }
        receipts.append(run)
        write_json(destination / f"{seed}.json", run)
        print(
            f"{method} seed {seed} fit and sampled in {generator_seconds:.3f} s",
            flush=True,
        )
    write_json(
        destination / "manifest.json",
        {"method": method, "toolchain": versions, "runs": receipts},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--method", required=True, choices=(*METHODS, "source_baseline")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    destination = args.output.resolve()
    if not destination.is_relative_to(ROOT / ".local" / "c5"):
        raise SystemExit(
            "Write comparison artifacts under the project .local/c5 directory."
        )
    fit(destination, args.method)


if __name__ == "__main__":
    main()
