"""Evaluate the composite efficiency forecast on confirmed development fills."""

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import median

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.definitions import CONFIG
from ml.evaluation.model_charts import predictions_chart
from ml.evaluation.prediction import regression_metrics
from ml.evaluation.recruiting import Reference, efficiency
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.compare_multitask import METHOD, _read_prediction
from ml.modeling.efficiency_history import TrainingReference
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_data import PROTOCOL_FILE, _release_inputs
from ml.modeling.vacancy_forecasts import (
    _rows,
    _snapshot_rows,
    covered_vacancies,
    predict_vacancy_component,
    vacancy_targets,
)
from ml.training.baselines import portable_predict

LOCAL = ROOT / ".local/d3"
FOLD = "validation_select"


@dataclass(frozen=True)
class FittedComponents:
    matrices: Path
    neural: Path
    baselines: Path
    vacancy: Path
    matrices_sha256: str
    baseline_manifest: dict
    vacancy_manifest: dict


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _verified(path: Path, sha256: str) -> dict:
    if digest(path) != sha256:
        raise ValueError(f"Changed fitted efficiency component at {path.name}.")
    return _read(path)


def _scores(
    quality, cost, days, references: list[Reference | None]
) -> list[float | None]:
    return [
        efficiency(
            float(q) if np.isfinite(q) else None,
            Decimal(str(amount)),
            float(duration),
            reference,
        ).score
        for q, amount, duration, reference in zip(
            quality, cost, days, references, strict=True
        )
    ]


def _stage(
    stage: str,
    seeds: list[int],
    fitted: FittedComponents,
    history: TrainingReference,
    outcomes: dict,
    profiles: dict,
):
    values, spec = load_stage(fitted.matrices, FOLD, stage)
    selected = _snapshot_rows(values, outcomes)
    forecast_receipt = fitted.vacancy_manifest["results"][stage]
    if len(selected) != forecast_receipt["selection_filled_vacancies"] or not len(
        selected
    ):
        raise ValueError(f"Changed confirmed vacancy cohort at {stage}.")
    references = []
    for index in selected:
        vacancy_id = values["vacancy_id"][index]
        role, seniority = profiles[vacancy_id]
        if (
            role != values["role_family"][index].decode("ascii")
            or vacancy_id.decode("ascii") in history.vacancy_ids
        ):
            raise ValueError(f"Changed vacancy role or overlapping history at {stage}.")
        cutoff = values["cutoff"][index].astype(datetime).replace(tzinfo=UTC)
        references.append(history.at(role, seniority, cutoff))

    target_index = spec["target_columns"].index("Q")
    cost, days = np.asarray(
        [outcomes[key][:2] for key in values["vacancy_id"][selected]]
    ).T
    expected = {
        origin: _scores(values[origin][selected, target_index], cost, days, references)
        for origin in ("potential", "observed")
    }
    features = tabular_matrix(values, spec["category_sizes"])[selected].astype(
        np.float64
    )
    receipt = fitted.baseline_manifest["results"][f"{stage}/Q/linear"]
    baseline_path = (fitted.baselines / receipt["path"]).resolve()
    if not baseline_path.is_relative_to(fitted.baselines) or receipt[
        "validation_rows"
    ] != len(values["application_id"]):
        raise ValueError(f"Changed quality baseline cohort at {stage}.")
    ridge = portable_predict(
        _verified(baseline_path, receipt["sha256"])["parameters"], features
    )
    artifact = _verified(
        fitted.vacancy / f"{stage}.json", forecast_receipt["artifact_sha256"]
    )
    if artifact["stage"] != stage:
        raise ValueError(f"Wrong vacancy forecasting snapshot at {stage}.")
    predictions = {
        family: [
            predict_vacancy_component(
                artifact["models"][f"{target}/{family}"], features
            )
            for target in ("cost", "time")
        ]
        for family in ("ridge", "huber")
    }
    quality = {
        "Ridge Q + Ridge": (ridge, "ridge", None),
        "Ridge Q + Huber": (ridge, "huber", None),
    }
    seed_runs = {}
    for seed in seeds:
        run = fitted.neural / f"potential-{stage}-{METHOD}-Q-{seed}"
        manifest = run / "manifest.json"
        if manifest.exists():
            scores = _read_prediction(
                fitted.neural,
                seed,
                stage,
                fitted.matrices_sha256,
                len(values["application_id"]),
            )
            seed_runs[seed] = digest(manifest)
            quality[f"MTL {seed} + Huber"] = (scores[selected], "huber", seed)

    metrics, diagnostics = {}, {origin: [] for origin in expected}
    neural_scores = []
    for name, (scores, family, seed) in quality.items():
        cost_forecast, days_forecast = predictions[family]
        predicted = _scores(scores, cost_forecast, days_forecast, references)
        if seed is not None:
            neural_scores.append(np.asarray(predicted, dtype=float))
        metrics[name] = {
            "seed": seed,
            "component_medians": {
                "quality": float(np.median(scores)),
                "cost_rub": float(np.median(cost_forecast)),
                "fill_days": float(np.median(days_forecast)),
            },
            "efficiency": {
                origin: regression_metrics(actual, predicted)
                for origin, actual in expected.items()
            },
        }
        for origin, actual in expected.items():
            diagnostics[origin].append(
                (
                    name,
                    "regression",
                    np.asarray(actual, dtype=float),
                    np.asarray(predicted, dtype=float),
                )
            )
    spread = None
    if len(neural_scores) == len(seeds):
        runs = np.stack(neural_scores)
        eligible = np.isfinite(runs).all(axis=0)
        if eligible.any():
            uncertainty = runs[:, eligible].std(axis=0, ddof=1)
            spread = {
                "vacancies": len(uncertainty),
                "mean_sd": float(uncertainty.mean()),
                "p95_sd": float(np.quantile(uncertainty, 0.95)),
            }
    available = [ref for ref in references if ref is not None]
    result = {
        "selected_vacancies": len(selected),
        "reference_coverage": len(available) / len(selected),
        "reference_levels": dict(
            Counter(
                ref.level if ref else "insufficient_reference" for ref in references
            )
        ),
        "reference_counts": sorted(Counter(ref.n for ref in available).items()),
        "reference_medians": {
            "cost_rub": float(median(ref.cost_rub for ref in available)),
            "fill_days": float(median(ref.days for ref in available)),
        }
        if available
        else None,
        "known_observed_quality": int(
            np.isfinite(values["observed"][selected, target_index]).sum()
        ),
        "vacancy_model_sha256": forecast_receipt["artifact_sha256"],
        "ridge_quality_sha256": receipt["sha256"],
        "mtl_seed_runs": seed_runs,
        "mtl_prediction_spread": spread,
        "models": metrics,
    }
    return result, diagnostics


def render(
    data: Path,
    neural: Path,
    baselines: Path,
    vacancy: Path,
    output: Path,
    stages: list[str],
    *,
    require_all: bool = False,
) -> dict:
    protocol = read_yaml(PROTOCOL_FILE)
    if len(stages) != len(set(stages)) or not set(stages) <= set(
        protocol["checkpoints"]
    ):
        raise ValueError("Efficiency diagnostics require distinct frozen stages.")
    if require_all and any(
        not (
            neural / f"potential-{stage}-{METHOD}-Q-{seed}" / "manifest.json"
        ).is_file()
        for stage in stages
        for seed in protocol["seeds"]
    ):
        raise ValueError(
            "The efficiency comparison requires every neural seed for the selected stages."
        )
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = _read(release_path)
    release_hash, data_hash = digest(release_path), digest(data / "manifest.json")
    reference, cost_time = (
        _read(path / "manifest.json") for path in (baselines, vacancy)
    )
    if (
        _read(data / "manifest.json")["release_sha256"] != release_hash
        or reference["stage_data_sha256"] != data_hash
        or reference["protocol_sha256"] != digest(PROTOCOL_FILE)
        or cost_time["stage_matrices_sha256"] != data_hash
        or cost_time["release_sha256"] != release_hash
    ):
        raise ValueError(
            "Efficiency forecasts must share the frozen development inputs."
        )
    for split in ("train", FOLD):
        _release_inputs(release, split)
    history = TrainingReference(covered_vacancies("train"))
    outcomes = vacancy_targets(FOLD, datetime.fromisoformat(release["operation_as_of"]))
    profiles = {
        row["vacancy_id"].encode("ascii"): (row["role_family"], row["seniority"])
        for row in _rows(FOLD, "vacancies", "vacancy_id role_family seniority")
    }
    fitted = FittedComponents(
        data, neural, baselines, vacancy, data_hash, reference, cost_time
    )
    output.mkdir(parents=True, exist_ok=False)
    summary = {}
    for stage in stages:
        result, diagnostics = _stage(
            stage, protocol["seeds"], fitted, history, outcomes, profiles
        )
        if require_all and set(result["mtl_seed_runs"]) != set(protocol["seeds"]):
            raise ValueError(
                f"The efficiency comparison requires every neural seed at {stage}."
            )
        summary[stage] = result
        for origin, rows in diagnostics.items():
            predictions_chart(output / f"{stage}-{origin}.svg", rows)
        print(
            f"{stage}: efficiency evaluated on {result['selected_vacancies']} confirmed fills.",
            flush=True,
        )
    evidence = {
        "fold": FOLD,
        "stage_data_sha256": data_hash,
        "release_sha256": release_hash,
        "metric_definitions_sha256": digest(CONFIG / "metric_definitions.yml"),
        "reference_partition": "train",
        "vacancies_in_reference_ledger": len(history.vacancy_ids),
        "cohort": "First confirmed snapshot of each filled vacancy per stage",
        "quality": "Pre-calibration application Q at the same snapshot as forecast cost and time",
        "ground_truth": {
            "potential": "Synthetic potential Q for the selected application with realized vacancy cost and time",
            "observed": "Observed Q for the same application when its outcome was measured, with realized vacancy cost and time",
        },
        "results": summary,
    }
    write_json(output / "metrics.json", evidence)
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--stage", action="append", choices=read_yaml(PROTOCOL_FILE)["checkpoints"]
    )
    parser.add_argument("--require-all", action="store_true")
    for name, default in (
        ("data", "stage-data-v1"),
        ("neural", "neural-v1"),
        ("baselines", "full-baselines-v1"),
        ("vacancy", "vacancy-models-v1"),
    ):
        parser.add_argument(f"--{name}", type=Path, default=LOCAL / default)
    args = parser.parse_args()
    paths = [
        getattr(args, name).resolve()
        for name in ("data", "neural", "baselines", "vacancy", "output")
    ]
    if any(not path.is_relative_to(LOCAL) for path in paths):
        raise SystemExit("Use local D3 experiment input and output paths.")
    render(
        *paths,
        args.stage or read_yaml(PROTOCOL_FILE)["checkpoints"],
        require_all=args.require_all,
    )


if __name__ == "__main__":
    main()
