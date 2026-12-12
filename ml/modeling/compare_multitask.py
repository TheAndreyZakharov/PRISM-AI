"""Compare matched development applications across fitted multitask stages."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.prediction import paired_stage_comparison, vacancy_ndcg
from ml.modeling.matrices import load_stage
from ml.modeling.stage_comparison import _mapping
from ml.modeling.stage_data import PROTOCOL_FILE

METHOD = "multitask_ft_transformer"


def _read_prediction(
    folder: Path, seed: int, stage: str, source_sha256: str, count: int
):
    run = folder / f"potential-{stage}-{METHOD}-Q-{seed}"
    data = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    prediction = run / "validation-predictions.npz"
    if (
        data["stage_data_sha256"] != source_sha256
        or data["validation_rows"] != count
        or data["family"] != METHOD
        or data["label_origin"] != "potential"
        or digest(prediction) != data["validation_predictions_sha256"]
    ):
        raise ValueError(
            f"Incompatible development multitask predictions at {stage}/{seed}."
        )
    with np.load(prediction, allow_pickle=False) as archive:
        scores = archive["Q"].copy()
    if scores.shape != (count,) or not np.isfinite(scores).all():
        raise ValueError(f"Invalid quality predictions at {stage}/{seed}.")
    return scores


def compare(data: Path, neural: Path) -> dict:
    protocol = read_yaml(PROTOCOL_FILE)
    stage_data_sha256 = digest(data / "manifest.json")
    by_seed, actual = {}, {}
    pairs, rankings = {}, {}
    for stage in protocol["checkpoints"]:
        stored, meta = load_stage(data, "validation_select", stage)
        ids = stored["application_id"]
        outcome = stored["potential"][:, meta["target_columns"].index("Q")]
        actual.update(_mapping(ids, outcome))
        groups = {
            app.decode("ascii"): vacancy.decode("ascii")
            for app, vacancy in zip(
                ids,
                stored["vacancy_id"],
                strict=True,
            )
        }
        rankings[stage] = {}
        for seed in protocol["seeds"]:
            prediction = _read_prediction(
                neural, seed, stage, stage_data_sha256, len(ids)
            )
            predictions = _mapping(ids, prediction)
            by_seed.setdefault(seed, {})[stage] = predictions
            rankings[stage][str(seed)] = vacancy_ndcg(
                _mapping(ids, outcome), predictions, groups
            )
    for previous, current in pairwise(protocol["checkpoints"]):
        key = f"{previous}_to_{current}"
        pairs[key] = {
            str(seed): paired_stage_comparison(
                actual,
                by_seed[seed][previous],
                by_seed[seed][current],
                resamples=protocol["comparison"]["bootstrap_replicates"],
                seed=seed,
            )
            for seed in protocol["seeds"]
        }
    return {
        "stage_input_sha256": stage_data_sha256,
        "fold": "validation_select",
        "model": METHOD,
        "quality": "potential_Q",
        "paired_stages": pairs,
        "vacancy_ranking_by_stage": rankings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--neural", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, neural, output = (
        path.resolve() for path in (args.data, args.neural, args.output)
    )
    if (
        any(
            not path.is_relative_to(ROOT / ".local" / "d3")
            for path in (data, neural, output)
        )
        or output.exists()
    ):
        raise SystemExit("Use local D3 artifacts and a new output file.")
    results = compare(data, neural)
    write_json(output, results)


if __name__ == "__main__":
    main()
