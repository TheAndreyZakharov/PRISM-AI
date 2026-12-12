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


def run(matrices: Path, output: Path, *, label_origin: str = "potential") -> None:
    protocol = read_yaml(PROTOCOL_FILE)
    output.mkdir(parents=True, exist_ok=False)
    reports = {}
    start = perf_counter()
    for stage in protocol["checkpoints"]:
        training, metadata = load_stage(matrices, "train", stage)
        validation, validation_spec = load_stage(matrices, "validation_select", stage)
        if any(
            validation_spec[key] != metadata[key]
            for key in ("category_sizes", "target_columns")
        ):
            raise ValueError("Selection and training schemas differ.")
        train_outcomes, selection_outcomes = (
            fold[label_origin] for fold in (training, validation)
        )
        x_train = tabular_matrix(training, metadata["category_sizes"]).astype(
            np.float64
        )
        x_valid = tabular_matrix(validation, metadata["category_sizes"]).astype(
            np.float64
        )
        for target, rule in protocol["application_targets"].items():
            index = metadata["target_columns"].index(target)
            trained = train_outcomes[:, index]
            selected = selection_outcomes[:, index]
            known_train, known_select = np.isfinite(trained), np.isfinite(selected)
            train_inputs, validation_inputs = (
                x_train[known_train],
                x_valid[known_select],
            )
            for family in ("dummy", "linear"):
                estimator, model = fit_baseline(
                    train_inputs,
                    trained[known_train],
                    rule["kind"],
                    family,
                    protocol["baselines"],
                )
                predictions = portable_predict(model, validation_inputs)
                compared = reference_predict(estimator, rule["kind"], validation_inputs)
                np.testing.assert_allclose(predictions, compared, atol=1e-12, rtol=0)
                metrics = measure(rule["kind"], selected[known_select], predictions)
                artifact = output / f"{stage}-{target}-{family}.json"
                write_json(
                    artifact, {"stage": stage, "target": target, "parameters": model}
                )
                reports[f"{stage}/{target}/{family}"] = {
                    "metric": metrics,
                    "path": artifact.name,
                    "sha256": digest(artifact),
                    "train_rows": len(train_inputs),
                    "validation_rows": len(validation_inputs),
                }
        print(f"Completed {label_origin} development baselines at {stage}.", flush=True)
    write_json(
        output / "manifest.json",
        {
            "stage_data_sha256": digest(matrices / "manifest.json"),
            "protocol_sha256": digest(PROTOCOL_FILE),
            "label_origin": label_origin,
            "fit_seconds": perf_counter() - start,
            "results": reports,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--label-origin", choices=("potential", "observed"), default="potential"
    )
    args = parser.parse_args()
    data, output = args.data.resolve(), args.output.resolve()
    if any(not path.is_relative_to(ROOT / ".local" / "d3") for path in (data, output)):
        raise SystemExit("Use input and output paths under .local/d3.")
    run(data, output, label_origin=args.label_origin)


if __name__ == "__main__":
    main()
