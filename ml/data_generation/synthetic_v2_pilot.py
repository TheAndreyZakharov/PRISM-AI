"""Run a small, multi-seed v2 signal pilot against the immutable v1 release."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    mean_absolute_error,
    r2_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ml.data_generation.build_dataset import build
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import digest, write_json
from ml.data_generation.synthetic_population import V2_CONFIG, load_generator

PILOT_DIR = ROOT / ".local/k1/synthetic-v2-final-signal-v3"
REPORT_DIR = ROOT / "reports/synthetic/v2/pilot"
PILOT_JSON = REPORT_DIR / "pilot-v2.json"
PILOT_MARKDOWN = REPORT_DIR / "pilot-v2.md"
SEEDS = (20261226, 20261227, 20261228)
NUMERIC = ("skill_score", "experience_score", "qualification_score")
CATEGORICAL = ("candidate_role_family", "vacancy_role_family", "seniority")
TARGETS = (
    "potential_P",
    "potential_R12",
    "potential_A",
    "potential_V",
    "potential_Q",
)
INITIAL_PILOT_OBSERVED_Q = {
    20261214: {
        "train": 249,
        "validation_select": 22,
        "validation_calibration": 25,
        "test": 49,
    },
    20261215: {
        "train": 199,
        "validation_select": 26,
        "validation_calibration": 23,
        "test": 34,
    },
    20261216: {
        "train": 225,
        "validation_select": 13,
        "validation_calibration": 27,
        "test": 36,
    },
}


def _partition(release: Path, name: str) -> pd.DataFrame:
    folder = release / name

    def read(table, columns):
        return pq.read_table(folder / f"{table}.parquet", columns=columns).to_pandas()

    applications = read(
        "applications", ["application_id", "candidate_id", "vacancy_id"]
    )
    snapshots = read(
        "match_snapshots",
        ["application_id", "skill_score", "experience_score", "qualification_score"],
    )
    candidates = read("candidates", ["candidate_id", "role_family", "seniority"])
    vacancies = read("vacancies", ["vacancy_id", "role_family"])
    labels = read("training_labels", ["application_id", *TARGETS])
    result = (
        applications.merge(snapshots, on="application_id", validate="one_to_one")
        .merge(candidates, on="candidate_id", validate="many_to_one")
        .merge(
            vacancies,
            on="vacancy_id",
            validate="many_to_one",
            suffixes=("_candidate", "_vacancy"),
        )
        .merge(labels, on="application_id", validate="one_to_one")
    )
    return result.rename(
        columns={
            "role_family_candidate": "candidate_role_family",
            "role_family_vacancy": "vacancy_role_family",
        }
    )


def _pipeline(model, numeric=NUMERIC, categorical=CATEGORICAL):
    transform = ColumnTransformer(
        [
            (
                "numeric",
                SimpleImputer(strategy="median", add_indicator=True),
                numeric,
            ),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                categorical,
            ),
        ],
        remainder="drop",
        sparse_threshold=0,
    )
    if isinstance(model, (Ridge, LogisticRegression)):
        return make_pipeline(transform, StandardScaler(), model)
    return make_pipeline(transform, model)


def _metric(task: str, y, prediction, threshold: float = 0.5) -> dict:
    if task == "regression":
        error = np.abs(np.asarray(y) - np.asarray(prediction))
        return {
            "mae": float(mean_absolute_error(y, prediction)),
            "r2": float(r2_score(y, prediction)),
            "within_0_10": float(np.mean(error <= 0.10)),
        }
    classified = np.asarray(prediction) >= threshold
    return {
        "roc_auc": float(roc_auc_score(y, prediction)),
        "pr_auc": float(average_precision_score(y, prediction)),
        "brier": float(brier_score_loss(y, prediction)),
        f"accuracy_at_{threshold:.3f}": float(np.mean(classified == np.asarray(y))),
        f"balanced_accuracy_at_{threshold:.3f}": float(
            balanced_accuracy_score(y, classified)
        ),
        "positive_rate": float(np.mean(y)),
    }


def _observed_coverage(release: Path, release_id: str) -> list[dict]:
    coverage = []
    for partition in ("train", "validation_select", "validation_calibration", "test"):
        path = release / partition / "employment_outcomes.parquet"
        table = pq.read_table(
            path,
            columns=[
                "observed_P",
                "observed_R12",
                "observed_A",
                "observed_V",
                "observed_Q",
            ],
        )
        rows = table.num_rows
        observed = table.to_pandas()
        coverage.append(
            {
                "release": release_id,
                "partition": partition,
                "applications": rows,
                "non_null": {
                    name: int(observed[name].notna().sum()) for name in observed.columns
                },
            }
        )
    return coverage


def evaluate(
    train: pd.DataFrame,
    valid: pd.DataFrame,
    seed: int,
    release: str,
    *,
    stage: str = "match",
    numeric=NUMERIC,
    categorical=CATEGORICAL,
    calibration: pd.DataFrame | None = None,
):
    features = [*numeric, *categorical]
    results = []
    for target in TARGETS:
        binary = target in {"potential_A", "potential_R12"}
        task = "classification" if binary else "regression"
        y_train = train[target].astype(int if binary else float)
        y_valid = valid[target].astype(int if binary else float)
        models = (
            {
                "dummy": DummyClassifier(strategy="prior"),
                "linear": LogisticRegression(max_iter=1000, alpha=1.0),
                "tabular": HistGradientBoostingClassifier(
                    max_iter=80, max_leaf_nodes=15, l2_regularization=2.0
                ),
            }
            if binary
            else {
                "dummy": DummyRegressor(strategy="median"),
                "linear": Ridge(alpha=1.0),
                "tabular": HistGradientBoostingRegressor(
                    max_iter=80, max_leaf_nodes=15, l2_regularization=2.0
                ),
            }
        )
        for name, estimator in models.items():
            fitted = _pipeline(estimator, numeric, categorical)
            fitted.fit(train[features], y_train)
            predictions = (
                fitted.predict_proba(valid[features])[:, 1]
                if binary
                else fitted.predict(valid[features])
            )
            threshold, calibration_balanced_accuracy = 0.5, None
            if binary and calibration is not None and name != "dummy":
                calibration_y = calibration[target].astype(int)
                calibration_scores = fitted.predict_proba(calibration[features])[:, 1]
                if calibration_y.nunique() == 2:
                    thresholds = np.linspace(0.05, 0.95, 181)
                    scores = [
                        balanced_accuracy_score(
                            calibration_y, calibration_scores >= candidate
                        )
                        for candidate in thresholds
                    ]
                    best = max(scores)
                    threshold = float(
                        min(
                            candidate
                            for candidate, score in zip(thresholds, scores)
                            if score == best
                        )
                    )
                    calibration_balanced_accuracy = float(best)
            results.append(
                {
                    "release": release,
                    "seed": seed,
                    "target": target,
                    "stage": stage,
                    "model": name,
                    "train_n": len(train),
                    "validation_n": len(valid),
                    "threshold": threshold if binary else None,
                    "calibration_balanced_accuracy": calibration_balanced_accuracy,
                    "metrics": _metric(task, y_valid, predictions, threshold),
                    "by_vacancy_role": {
                        role: {
                            "n": int(mask.sum()),
                            "metrics": _metric(
                                task, y_valid[mask], predictions[mask], threshold
                            )
                            if mask.sum()
                            and (not binary or y_valid[mask].nunique() == 2)
                            else None,
                        }
                        for role in sorted(valid["vacancy_role_family"].unique())
                        for mask in [valid["vacancy_role_family"].to_numpy() == role]
                    },
                }
            )
    return results


def main():
    PILOT_DIR.mkdir(parents=True, exist_ok=True)
    all_results = []
    for seed in SEEDS:
        release = PILOT_DIR / f"seed-{seed}"
        if not release.exists():
            config = load_generator(V2_CONFIG, seed_override=seed)
            print(f"Building v2 pilot seed {seed}", flush=True)
            build(config, "acceptance", release)
        all_results.extend(
            evaluate(
                _partition(release, "train"),
                _partition(release, "validation_select"),
                seed,
                "synthetic-v2-pilot-signal-v3",
                calibration=_partition(release, "validation_calibration"),
            )
        )
        print(f"Completed v2 pilot seed {seed}", flush=True)

    observed_coverage = [
        item
        for seed in SEEDS
        for item in _observed_coverage(
            PILOT_DIR / f"seed-{seed}", f"synthetic-v2-pilot-signal-v3-{seed}"
        )
    ]
    baseline_report = json.loads((REPORT_DIR / "pilot.json").read_text())
    baseline_results = [
        {
            **row,
            "release": "synthetic-v2-pilot-retention-0.55",
            "by_vacancy_role": None,
        }
        for row in baseline_report["results"]
        if row["release"] == "synthetic-v2-pilot"
    ]
    all_results.extend(baseline_results)
    observed_coverage.extend(
        {
            "release": f"synthetic-v2-pilot-retention-0.55-{seed}",
            "partition": partition,
            "applications": applications,
            "non_null": {"observed_Q": count},
        }
        for seed, counts in INITIAL_PILOT_OBSERVED_Q.items()
        for partition, count in counts.items()
        for applications in [
            {
                "train": 8400,
                "validation_select": 900,
                "validation_calibration": 900,
                "test": 1800,
            }[partition]
        ]
    )

    v1_train = _partition(ROOT / "data/synthetic/v1", "train")
    v1_valid = _partition(ROOT / "data/synthetic/v1", "validation_select")
    observed_coverage.extend(
        _observed_coverage(ROOT / "data/synthetic/v1", "synthetic-v1")
    )
    # Match the pilot's scale and keep the pilot comparison computationally bounded.
    v1_train = v1_train.sample(n=8400, random_state=SEEDS[0])
    v1_valid = v1_valid.sample(n=900, random_state=SEEDS[0])
    all_results.extend(
        evaluate(
            v1_train,
            v1_valid,
            SEEDS[0],
            "synthetic-v1-reference",
            calibration=_partition(
                ROOT / "data/synthetic/v1", "validation_calibration"
            ),
        )
    )

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "protocol": {
            "purpose": "Check whether application-stage professional evidence carries learnable signal into synthetic employment outcomes across independent seeds.",
            "features": [*NUMERIC, *CATEGORICAL],
            "excluded": [
                "latent_fit",
                "potential targets outside the selected target",
                "post-outcome fields",
            ],
            "fit_partition": "train",
            "selection_partition": "validation_select",
            "seeds": list(SEEDS),
            "selected_retention_ability_log_hazard_coefficient": -1.4,
            "initial_retention_ability_log_hazard_coefficient": -0.55,
            "selected_signal_settings": {
                "observed_evidence_loading": 1.5,
                "latent_ability_loading": 0.10,
                "residual_sd": 0.15,
                "performance_ability_loading": 1.20,
                "performance_residual_sd": 0.08,
                "adaptation_pass_probability": 0.74,
                "adaptation_ability_logit_coefficient": 1.8,
                "retention_ability_log_hazard_coefficient": -1.4,
                "ramp_residual_days_sd": 8,
                "ramp_no_attainment_share": 0.03,
            },
            "validation_notice": "Pilot-only validation results select the v2 simulation settings and do not replace the sealed release test.",
            "model_families": [
                "prior/median dummy",
                "linear logistic/ridge",
                "histogram gradient boosting",
            ],
            "reproduce_command": "./.venv/bin/python -m ml.data_generation.synthetic_v2_pilot",
        },
        "pilot_variants": {
            "earlier_signal_settings": baseline_report["input_fingerprints"][
                "generator_config"
            ],
            "selected_signal_v3": digest(V2_CONFIG),
        },
        "generator_source_fingerprints": json.loads(
            (PILOT_DIR / f"seed-{SEEDS[0]}" / "manifest.json").read_text()
        )["working_tree_generator_sources"],
        "input_fingerprints": {
            "generator_config": digest(V2_CONFIG),
            "quality_config": digest(ROOT / "data/config/quality_labels_v2.yml"),
            "v1_manifest": digest(ROOT / "data/synthetic/v1/manifest.json"),
            "pilot_analysis_code": digest(Path(__file__)),
        },
        "observed_outcome_coverage": observed_coverage,
        "results": all_results,
    }
    write_json(PILOT_JSON, summary)
    _write_markdown(summary, PILOT_MARKDOWN)
    print(f"Pilot report: {PILOT_MARKDOWN.relative_to(ROOT)}", flush=True)


def _write_markdown(summary: dict, path: Path):
    lines = [
        "# Synthetic-v2 generator signal pilot",
        "",
        "This small multi-seed pilot checks learnable associations under the synthetic scenario. It is not a real-world validity claim and its validation scores are not final model results.",
        "",
        "For binary targets, ROC AUC measures ranking quality. A classification threshold is selected only on `validation_calibration` to maximize balanced accuracy, then accuracy and balanced accuracy are reported on the separate `validation_select` cohort; this avoids using the test split for threshold tuning. Positive-class rate is included because the outcomes are imbalanced. For the continuous Q target, `within_0_10` is the share of predictions within 0.10 on the normalized 0–1 scale.",
        "",
        "| Release | Seed | Target | Model | Train n | Validation n | Metrics |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for row in summary["results"]:
        metrics = ", ".join(
            f"{key}={value:.4f}" for key, value in row["metrics"].items()
        )
        calibration = (
            f"threshold={row['threshold']:.3f}, calibration balanced accuracy="
            f"{row['calibration_balanced_accuracy']:.4f}; "
            if row.get("calibration_balanced_accuracy") is not None
            else ""
        )
        lines.append(
            f"| {row['release']} | {row['seed']} | {row['target']} | {row['model']} | {row['train_n']} | {row['validation_n']} | {calibration}{metrics} |"
        )
    lines.extend(
        [
            "",
            "Per-role validation metrics are recorded in `pilot-v2.json` by vacancy family. The compared inputs are match-stage skill, experience and qualification evidence plus candidate/vacancy role family and seniority. Latent fit and future outcomes are excluded from predictors. The v1 reference uses a fixed-size sample of its original train and validation-selection cohorts for a like-sized comparison.",
            "",
            "Observed post-hire outcome counts by partition and pilot seed are in `pilot-v2.json`; v2 uses a four-year synthetic recruitment window so more outcomes have enough follow-up, while outcomes still missing or censored at the cutoff remain unknown.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
