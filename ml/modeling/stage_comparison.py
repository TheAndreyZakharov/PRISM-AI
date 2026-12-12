"""Compare paired development stages, vacancy ranking and quality weight variants."""

import argparse
import json
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.definitions import quality_definitions
from ml.evaluation.prediction import (
    paired_stage_comparison,
    vacancy_leader_changes,
    vacancy_ndcg,
    vacancy_ranking_curve,
)
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.training.baselines import fit_baseline, measure, portable_predict

COMPONENTS = ("P", "R12", "A", "V")
WEIGHT_FIELDS = ("performance", "retention_12m", "adaptation", "ramp_up_speed")


def _mapping(keys, values):
    return {
        key.decode("ascii"): float(value)
        for key, value in zip(keys, values, strict=True)
    }


def _ranking(inputs, metadata, actual, scores):
    field = metadata["numeric_features"].index("match_score")
    keep = ~inputs["missing"][:, field]
    identifiers = inputs["application_id"][keep]
    vacancy = {
        app.decode("ascii"): group.decode("ascii")
        for app, group in zip(
            identifiers,
            inputs["vacancy_id"][keep],
            strict=True,
        )
    }
    quality = _mapping(identifiers, actual[keep])
    return {
        "scored_applications": int(keep.sum()),
        "direct_quality": vacancy_ndcg(
            quality, _mapping(identifiers, scores[keep]), vacancy
        ),
        "match_score": vacancy_ndcg(
            quality, _mapping(identifiers, inputs["numeric"][keep, field]), vacancy
        ),
    }


def _sensitivity(
    train, validation, spec, x_train, x_valid, protocol, reference, output
):
    groups = quality_definitions()["sensitivity_weights"]
    positions = [spec["target_columns"].index(target) for target in COMPONENTS]
    identifiers = validation["application_id"]
    vacancies = validation["vacancy_id"]
    groups_by_application = {
        app.decode("ascii"): group.decode("ascii")
        for app, group in zip(identifiers, vacancies, strict=True)
    }
    canonical = validation["potential"][:, spec["target_columns"].index("Q")]
    canonical_relevance = _mapping(identifiers, canonical)
    output.mkdir(parents=True)
    reports = {}
    for name, weights in groups.items():
        numeric_weights = np.asarray([weights[key] for key in WEIGHT_FIELDS])
        earlier = train["potential"][:, positions] @ numeric_weights
        later = validation["potential"][:, positions] @ numeric_weights
        _, model = fit_baseline(
            x_train, earlier, "regression", "linear", protocol["baselines"]
        )
        prediction = portable_predict(model, x_valid)
        artifact = output / f"{name}.json"
        write_json(artifact, {"weights": weights, "parameters": model})
        reports[name] = {
            "weights": weights,
            "training_rows": len(earlier),
            "artifact": {
                "path": artifact.relative_to(output.parent.parent).as_posix(),
                "sha256": digest(artifact),
            },
            "own_target": measure("regression", later, prediction),
            "own_target_ranking": vacancy_ranking_curve(later, prediction, vacancies),
            "ranking_against_canonical_quality": vacancy_ndcg(
                canonical_relevance,
                _mapping(identifiers, prediction),
                groups_by_application,
            ),
            "leader_changes": vacancy_leader_changes(reference, prediction, vacancies),
        }
    return reports


def run(data: Path, baselines: Path, output: Path) -> None:
    protocol = read_yaml(PROTOCOL_FILE)
    receipt = json.loads((baselines / "manifest.json").read_text(encoding="utf-8"))
    if (
        receipt["stage_data_sha256"] != digest(data / "manifest.json")
        or receipt["protocol_sha256"] != digest(PROTOCOL_FILE)
        or receipt.get("label_origin", "potential") != "potential"
    ):
        raise ValueError("The full baselines were fitted on a different cohort.")
    output.mkdir(parents=True, exist_ok=False)
    scores, actual, results = {}, {}, {}
    for stage in protocol["checkpoints"]:
        train, metadata = load_stage(data, "train", stage)
        validation, _ = load_stage(data, "validation_select", stage)
        x_train = tabular_matrix(train, metadata["category_sizes"]).astype(np.float64)
        x_valid = tabular_matrix(validation, metadata["category_sizes"]).astype(
            np.float64
        )
        spec = receipt["results"][f"{stage}/Q/linear"]
        artifact = (baselines / spec["path"]).resolve()
        if not artifact.is_relative_to(baselines) or digest(artifact) != spec["sha256"]:
            raise ValueError(f"Changed Q baseline artifact at {stage}.")
        model = json.loads(artifact.read_text(encoding="utf-8"))["parameters"]
        prediction = portable_predict(model, x_valid)
        target_index = metadata["target_columns"].index("Q")
        y = validation["potential"][:, target_index]
        identifiers = validation["application_id"]
        scores[stage] = _mapping(identifiers, prediction)
        actual.update(_mapping(identifiers, y))
        results[stage] = {
            "ranking": _ranking(validation, metadata, y, prediction),
            "weight_sensitivity": _sensitivity(
                train,
                validation,
                metadata,
                x_train,
                x_valid,
                protocol,
                prediction,
                output / "sensitivity" / stage,
            ),
        }
        print(
            f"{stage}: ranking and three quality weight groups evaluated.", flush=True
        )
    stages = protocol["checkpoints"]
    paired = {
        f"{previous}_to_{current}": paired_stage_comparison(
            actual,
            scores[previous],
            scores[current],
            resamples=protocol["comparison"]["bootstrap_replicates"],
            seed=protocol["seeds"][0],
        )
        for previous, current in zip(stages, stages[1:], strict=False)
    }
    write_json(
        output / "manifest.json",
        {
            "stage_data_sha256": digest(data / "manifest.json"),
            "baseline_sha256": digest(baselines / "manifest.json"),
            "selection_fold": "validation_select",
            "kind": "ridge_diagnostic",
            "paired_stages": paired,
            "by_stage": results,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--baselines", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, baselines, output = (
        path.resolve() for path in (args.data, args.baselines, args.output)
    )
    if any(
        not path.is_relative_to(ROOT / ".local" / "d3")
        for path in (data, baselines, output)
    ):
        raise SystemExit("Use local D3 artifacts and a new local report directory.")
    run(data, baselines, output)


if __name__ == "__main__":
    main()
