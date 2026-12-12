"""Fit full-cohort development baselines before tuning the comparison models."""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.training.baselines import (
    fit_baseline,
    measure,
    portable_predict,
    reference_predict,
)


def run(matrices: Path, output: Path) -> None:
    protocol = read_yaml(PROTOCOL_FILE)
    output.mkdir(parents=True, exist_ok=False)
    reports = {}
    start = perf_counter()
    for stage in protocol["checkpoints"]:
        training, metadata = load_stage(matrices, "train", stage)
        validation, validation_spec = load_stage(matrices, "validation_select", stage)
        if validation_spec["category_sizes"] != metadata["category_sizes"]:
            raise ValueError("Selection and training categorical schema differs.")
        x_train = tabular_matrix(training, metadata["category_sizes"]).astype(
            np.float64
        )
        x_valid = tabular_matrix(validation, metadata["category_sizes"]).astype(
            np.float64
        )
        for index, (target, rule) in enumerate(protocol["application_targets"].items()):
            for family in ("dummy", "linear"):
                estimator, model = fit_baseline(
                    x_train,
                    training["potential"][:, index],
                    rule["kind"],
                    family,
                    protocol["baselines"],
                )
                predictions = portable_predict(model, x_valid)
                compared = reference_predict(estimator, rule["kind"], x_valid)
                np.testing.assert_allclose(predictions, compared, atol=1e-12, rtol=0)
                metrics = measure(
                    rule["kind"], validation["potential"][:, index], predictions
                )
                artifact = output / f"{stage}-{target}-{family}.json"
                write_json(
                    artifact, {"stage": stage, "target": target, "parameters": model}
                )
                reports[f"{stage}/{target}/{family}"] = {
                    "metric": metrics,
                    "path": artifact.name,
                    "sha256": digest(artifact),
                    "train_rows": len(x_train),
                    "validation_rows": len(x_valid),
                }
        print(f"Completed full development baselines at {stage}.", flush=True)
    write_json(
        output / "manifest.json",
        {
            "stage_data_sha256": digest(matrices / "manifest.json"),
            "protocol_sha256": digest(PROTOCOL_FILE),
            "fit_seconds": perf_counter() - start,
            "results": reports,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    if any(not path.is_relative_to(ROOT / ".local" / "d3") for path in (data, output)):
        raise SystemExit("Use input and output paths under .local/d3.")
    run(data, output)


if __name__ == "__main__":
    main()
