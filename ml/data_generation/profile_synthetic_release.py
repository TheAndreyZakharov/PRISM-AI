"""Profile a validated synthetic release without assessing predictors on its test fold."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import wasserstein_distance
from sklearn.metrics import roc_auc_score

from ml.data_generation.analytical_schema import load_schema
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import REPORT, digest, write_json
from ml.data_generation.profile_statistics import wilson

RELEASE = ROOT / "data/synthetic/v1"
INITIAL_FEATURES = (
    "skill_score",
    "experience_score",
    "qualification_score",
    "text_score",
    "match_score",
)
FUNNEL = {
    "confirmed_contact": ("first_contact", "application_received"),
    "screened": ("screening_result", "first_contact"),
    "assessed": ("assessment_result", "assessment_assigned"),
    "interview_result": ("interview_result", "interview_scheduled"),
    "offer_accepted": ("offer_accepted", "offer_sent"),
    "started": ("employment_started", "offer_accepted"),
}


def _read(folder: Path, name: str, columns: list[str]) -> pd.DataFrame:
    return pq.read_table(folder / (name + ".parquet"), columns=columns).to_pandas()


def experience_profile(candidates: pd.DataFrame, evidence: dict) -> dict:
    results = {}
    for name, profile in evidence["bands"].items():
        values = candidates.loc[
            candidates["seniority"] == name, "total_experience_months"
        ]
        actual = values.dropna().to_numpy()
        months, counts = np.array(profile["histogram"]).T
        month_min = min(int(actual.min()), int(months.min()))
        month_max = max(int(actual.max()), int(months.max()))
        edges = np.arange(month_min, month_max + 2)
        source = np.histogram(months, bins=edges, weights=counts)[0]
        synthetic = np.histogram(actual, bins=edges)[0]
        results[name] = {
            "months": edges[:-1].tolist(),
            "source_histogram": source.tolist(),
            "synthetic_histogram": synthetic.tolist(),
            "source_n": int(counts.sum()),
            "synthetic_n": len(actual),
            "missing_synthetic": int(values.isna().sum()),
            "ks": float(
                np.max(
                    np.abs(
                        np.cumsum(source) / source.sum()
                        - np.cumsum(synthetic) / synthetic.sum()
                    )
                )
            ),
            "wasserstein_months": float(
                wasserstein_distance(months, actual, u_weights=counts)
            ),
        }
    return results


def by_role_funnel(facts: pd.DataFrame, applications: pd.DataFrame) -> dict:
    events = facts[["application_id", "event_type"]].merge(
        applications[["application_id", "role_family"]], validate="many_to_one"
    )
    count = (
        events.groupby(["role_family", "event_type"], observed=True)
        .size()
        .unstack(fill_value=0)
    )
    return {
        family: {
            name: {
                "count": int(row[numerator]),
                "denominator": denominator,
                "denominator_count": int(row[denominator]),
                "fraction": float(row[numerator] / row[denominator]),
                "ci_95": list(wilson(int(row[numerator]), int(row[denominator]))),
            }
            for name, (numerator, denominator) in FUNNEL.items()
        }
        for family, row in count.iterrows()
    }


def _numeric_associations(frame: pd.DataFrame) -> dict:
    correlations = {}
    for index, first in enumerate(frame.columns):
        for second in frame.columns[index + 1 :]:
            pair = frame[[first, second]].dropna()
            estimate = float(pair[first].corr(pair[second], method="spearman"))
            if len(pair) <= 3 or not np.isfinite(estimate):
                correlations[f"{first} / {second}"] = {
                    "n": len(pair),
                    "rho": None,
                    "ci_95": None,
                }
                continue
            center = np.arctanh(np.clip(estimate, -1 + 1e-12, 1 - 1e-12))
            distance = 1.959963984540054 / np.sqrt(len(pair) - 3)
            correlations[f"{first} / {second}"] = {
                "n": len(pair),
                "rho": estimate,
                "ci_95": np.tanh([center - distance, center + distance]).tolist(),
            }
    return correlations


def _single_feature_controls(data: pd.DataFrame, target: pd.Series) -> dict:
    results = {}
    for name, values in data.items():
        valid = values.notna()
        auc = float(roc_auc_score(target[valid], values[valid]))
        results[name] = {
            "rows": int(valid.sum()),
            "positive": int(target[valid].sum()),
            "roc_auc": auc,
            "direction_free_auc": float(max(auc, 1 - auc)),
        }
    if max(item["direction_free_auc"] for item in results.values()) >= 0.95:
        raise ValueError(
            "A single initial match feature can almost determine the hiring label."
        )
    return results


def profile(release: Path) -> dict:
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    if manifest["population_profile"] != "release":
        raise ValueError("Expected production-scale synthetic release data.")
    folder = release / "train"
    candidates = _read(
        folder,
        "candidates",
        [
            "seniority",
            "total_experience_months",
            "relevant_experience_months",
            "qualification_codes",
            "salary_expectation_minor",
        ],
    )
    vacancies = _read(folder, "vacancies", ["vacancy_id", "role_family", "headcount"])
    applications = _read(folder, "applications", ["application_id", "vacancy_id"])
    applications = applications.merge(
        vacancies[["vacancy_id", "role_family"]], validate="many_to_one"
    )
    events = _read(
        folder, "application_events", ["application_id", "event_type", "score_state"]
    )
    created = _read(folder, "applications", ["application_id", "available_at"])
    match = _read(
        folder, "match_snapshots", ["application_id", "cutoff_at", *INITIAL_FEATURES]
    )
    labels = _read(
        folder, "training_labels", ["application_id", "hire_decision", "potential_Q"]
    )
    initial = created.merge(match, validate="one_to_one").merge(
        labels, validate="one_to_one"
    )
    fields = load_schema()["tables"]["match_snapshots"]["fields"]
    if not initial["available_at"].eq(initial["cutoff_at"]).all() or any(
        fields[name]["role"] != "match" for name in INITIAL_FEATURES
    ):
        raise ValueError(
            "Initial score fields must be available at the application checkpoint."
        )
    measures = initial[list(INITIAL_FEATURES)]
    outcomes = _read(
        folder,
        "employment_outcomes",
        [
            "application_id",
            "start_at",
            "observed_P",
            "observed_R12",
            "observed_A",
            "observed_V",
            "observed_Q",
        ],
    )
    starts = outcomes.loc[outcomes["start_at"].notna()].copy()
    offers = _read(folder, "offers", ["application_id", "accepted_at"])
    accepted = offers.merge(
        starts[["application_id", "start_at"]], validate="one_to_one"
    ).dropna()
    delay = (accepted["start_at"] - accepted["accepted_at"]).dt.total_seconds() / 86400
    source = json.loads((REPORT / "measurements.json").read_text(encoding="utf-8"))
    hrmd = source["hrmd_hire_to_join"]["stats"]["source_hire_to_join_days"]
    return {
        "dataset_version": manifest["dataset_version"],
        "release_manifest_sha256": digest(release / "manifest.json"),
        "profiled_partition": "train",
        "partitions": {
            name: {
                "counts": entry["counts"],
                "families": entry["applications_by_family"],
            }
            for name, entry in manifest["population"]["partitions"].items()
        },
        "sources": manifest["sources"],
        "source_reference": {
            "experience_shape_by_seniority": experience_profile(
                candidates, source["experience_months"]
            ),
            "hrmd_start_delay_shape_only": {
                "source_metric": "source_hire_to_join_days",
                "source": hrmd,
                "synthetic_metric": "accepted_offer_to_confirmed_start_days",
                "synthetic_n": len(delay),
                "synthetic_quantiles": {
                    key: float(delay.quantile(int(key) / 100))
                    for key in hrmd["quantiles"]
                },
            },
        },
        "funnel_by_role": by_role_funnel(events, applications),
        "stage_events": manifest["checks"]["train"]["stage_events"],
        "score_states_by_event": {
            name: {
                kind: int(count)
                for kind, count in group["score_state"].value_counts().items()
            }
            for name, group in events.groupby("event_type", observed=True)
        },
        "missingness": {
            field: {"missing": int(frame[field].isna().sum()), "rows": len(frame)}
            for frame, columns in (
                (
                    candidates,
                    [
                        "total_experience_months",
                        "relevant_experience_months",
                        "qualification_codes",
                        "salary_expectation_minor",
                    ],
                ),
                (measures, list(INITIAL_FEATURES)),
                (
                    starts,
                    [
                        "observed_P",
                        "observed_R12",
                        "observed_A",
                        "observed_V",
                        "observed_Q",
                    ],
                ),
            )
            for field in columns
        },
        "train_observed_retention": {
            "confirmed_retained": int(starts["observed_R12"].eq(True).sum()),
            "confirmed_early_exit": int(starts["observed_R12"].eq(False).sum()),
            "unknown": int(starts["observed_R12"].isna().sum()),
        },
        "train_correlations": _numeric_associations(
            measures.assign(potential_Q=initial["potential_Q"])
        ),
        "train_single_feature_controls": _single_feature_controls(
            measures, initial["hire_decision"]
        ),
        "fairness_pairs": manifest["checks"]["fairness"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise SystemExit("Use a new report path within the project.")
    results = profile(RELEASE)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, results)
    print(f"Profiled the training partition of {results['dataset_version']}.")


if __name__ == "__main__":
    main()
