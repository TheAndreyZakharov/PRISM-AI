"""Compare matched development applications across fitted multitask stages."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.paired_outcomes import paired_checkpoint_metrics
from ml.evaluation.prediction import vacancy_ndcg
from ml.modeling.matrices import load_stage
from ml.modeling.stage_comparison import _mapping
from ml.modeling.stage_data import PROTOCOL_FILE

METHOD = "multitask_ft_transformer"


def _read_predictions(
    folder: Path,
    seed: int,
    stage: str,
    source_sha256: str,
    count: int,
    targets: tuple[str, ...],
) -> dict[str, np.ndarray]:
    run = folder / f"potential-{stage}-{METHOD}-Q-{seed}"
    data = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    prediction = run / "validation-predictions.npz"
    if (
        data["stage_data_sha256"] != source_sha256
        or data["validation_rows"] != count
        or data["family"] != METHOD
        or data["label_origin"] != "potential"
        or data.get("stage", stage) != stage
        or data.get("seed", seed) != seed
        or (len(targets) > 1 and not {"stage", "seed"} <= data.keys())
        or digest(prediction) != data["validation_predictions_sha256"]
    ):
        raise ValueError(
            f"Incompatible development multitask predictions at {stage}/{seed}."
        )
    with np.load(prediction, allow_pickle=False) as archive:
        if not set(targets) <= set(archive.files):
            raise ValueError(
                f"Incomplete multitask prediction heads at {stage}/{seed}."
            )
        predictions = {name: archive[name] for name in targets}
    for target, scores in predictions.items():
        if (
            scores.shape != (count,)
            or not np.isfinite(scores).all()
            or np.any((scores < 0) | (scores > 1))
        ):
            raise ValueError(f"Invalid {target} predictions at {stage}/{seed}.")
    return predictions


def _read_prediction(
    folder: Path, seed: int, stage: str, source_sha256: str, count: int
) -> np.ndarray:
    return _read_predictions(folder, seed, stage, source_sha256, count, ("Q",))["Q"]


def _labels(stored: dict, metadata: dict, targets: tuple[str, ...]) -> dict:
    return {
        target: _mapping(
            stored["application_id"],
            stored["potential"][:, metadata["target_columns"].index(target)],
        )
        for target in targets
    }


def compare(data: Path, neural: Path, pair: tuple[str, str] | None = None) -> dict:
    protocol = read_yaml(PROTOCOL_FILE)
    stage_data_sha256 = digest(data / "manifest.json")
    stages = protocol["checkpoints"]
    transitions = list(pairwise(stages))
    if pair is not None:
        if pair not in transitions:
            raise ValueError(
                "Choose a pair of neighboring protocol checkpoints in order."
            )
        stages, transitions = list(pair), [pair]

    targets = protocol["application_targets"]
    names = tuple(targets)
    match, match_spec = load_stage(data, "validation_select", "match")
    actual = _labels(match, match_spec, names)
    application_ids, quality, vacancy_groups = {}, {}, {}
    rankings = {stage: {} for stage in stages}
    pairs = {
        f"{previous}_to_{current}": {target: {} for target in names}
        for previous, current in transitions
    }
    for stage in stages:
        stored, spec = (
            (match, match_spec)
            if stage == "match"
            else load_stage(data, "validation_select", stage)
        )
        ids = application_ids[stage] = stored["application_id"]
        stage_labels = _labels(stored, spec, names)
        if any(
            len(labels) != len(ids)
            or any(actual[target].get(key) != label for key, label in labels.items())
            for target, labels in stage_labels.items()
        ):
            raise ValueError(
                f"The application cohort or an outcome changed at {stage}."
            )
        quality[stage] = stage_labels["Q"]
        vacancy_groups[stage] = {
            app.decode("ascii"): vacancy.decode("ascii")
            for app, vacancy in zip(
                ids,
                stored["vacancy_id"],
                strict=True,
            )
        }
    for seed in protocol["seeds"]:
        forecasts = {
            stage: _read_predictions(
                neural,
                seed,
                stage,
                stage_data_sha256,
                len(application_ids[stage]),
                names,
            )
            for stage in stages
        }
        for stage in stages:
            rankings[stage][str(seed)] = vacancy_ndcg(
                quality[stage],
                _mapping(application_ids[stage], forecasts[stage]["Q"]),
                vacancy_groups[stage],
            )
        for previous, current in transitions:
            key = f"{previous}_to_{current}"
            for target, rule in targets.items():
                pairs[key][target][str(seed)] = paired_checkpoint_metrics(
                    actual[target],
                    _mapping(application_ids[previous], forecasts[previous][target]),
                    _mapping(application_ids[current], forecasts[current][target]),
                    kind=rule["kind"],
                    resamples=protocol["comparison"]["bootstrap_replicates"],
                    seed=seed,
                )
    return {
        "stage_input_sha256": stage_data_sha256,
        "protocol_sha256": digest(PROTOCOL_FILE),
        "fold": "validation_select",
        "model": METHOD,
        "quality": "potential_Q",
        "binary_probability_state": "uncalibrated",
        "coverage_denominator": "Applications with a confirmed matching snapshot in validation_select",
        "paired_stages": {key: targets["Q"] for key, targets in pairs.items()},
        "paired_components": {
            key: {name: values for name, values in targets.items() if name != "Q"}
            for key, targets in pairs.items()
        },
        "prediction_manifest_sha256": {
            stage: {
                str(seed): digest(
                    neural / f"potential-{stage}-{METHOD}-Q-{seed}" / "manifest.json"
                )
                for seed in protocol["seeds"]
            }
            for stage in stages
        },
        "vacancy_ranking_by_stage": rankings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--neural", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pair", nargs=2, metavar=("PREVIOUS", "CURRENT"))
    parser.add_argument("--charts", type=Path)
    args = parser.parse_args()
    data, neural, output = (
        path.resolve() for path in (args.data, args.neural, args.output)
    )
    charts = args.charts.resolve() if args.charts else None
    allowed = ROOT / ".local" / "d3"
    if (
        any(not path.is_relative_to(allowed) for path in (data, neural, output))
        or output.exists()
        or (
            charts is not None
            and (not charts.is_relative_to(allowed) or charts.exists())
        )
    ):
        raise SystemExit("Use local D3 artifacts and a new output file.")
    results = compare(data, neural, tuple(args.pair) if args.pair else None)
    write_json(output, results)
    if charts is not None:
        from ml.evaluation.model_charts import paired_model_charts

        charts.mkdir(parents=True, exist_ok=False)
        paired_model_charts(charts, results)


if __name__ == "__main__":
    main()
