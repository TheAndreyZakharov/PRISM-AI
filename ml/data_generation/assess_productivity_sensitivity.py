"""Test the generator's productivity assumption on a fixed training sample."""

import argparse
import json
from datetime import datetime
from random import Random

import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import spearmanr

from ml.artifact_io import digest, write_json
from ml.data_generation.synthetic_outcomes import outcomes
from ml.features.release import DEFAULT_RELEASE, ROOT

OUTPUT = ROOT / "reports/evaluation/productivity-sensitivity-v1.json"
SAMPLE_SIZE = 10_000
NOISE_SEED = 20261213


def sensitivity() -> dict:
    manifest_path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(manifest_path.read_text(encoding="utf-8"))

    def train(table: str, columns: list[str]) -> pd.DataFrame:
        entry = release["files"]["train"][table]
        path = DEFAULT_RELEASE / entry["path"]
        if digest(path) != entry["sha256"]:
            raise ValueError(f"The training input has changed: {table}.")
        return pq.read_table(path, columns=columns).to_pandas()

    sample = (
        train("match_snapshots", ["application_id", "match_score"])
        .dropna()
        .sort_values("application_id")
        .head(SAMPLE_SIZE)
        .merge(
            train("applications", ["application_id", "vacancy_id"]),
            on="application_id",
            validate="1:1",
        )
        .merge(
            train("vacancies", ["vacancy_id", "role_family"]),
            on="vacancy_id",
            validate="m:1",
        )
        .merge(
            train(
                "training_labels",
                ["application_id", "generator_scenario", "latent_fit"],
            ),
            on="application_id",
            validate="1:1",
        )
        .sort_values("application_id")
    )
    if len(sample) != SAMPLE_SIZE:
        raise ValueError("The paired sensitivity sample could not be reconstructed.")
    as_of = datetime.fromisoformat(release["operation_as_of"])
    performance = release["settings"]["employment.performance"]
    reference = performance["ability_loading"]
    results = []
    for scenario, multiplier in (("weak", 0.4), ("reference", 1), ("strong", 1.7)):
        loading = round(reference * multiplier, 6)
        parameters = release["settings"] | {
            "employment.performance": performance | {"ability_loading": loading}
        }
        simulated = []
        for row in sample.itertuples(index=False):
            identity = row.application_id
            labels, _ = outcomes(
                identity,
                "train",
                row.role_family,
                row.generator_scenario,
                row.latent_fit,
                None,
                None,
                as_of,
                parameters,
                Random(f"productivity-sensitivity:{NOISE_SEED}:{identity}"),
            )
            simulated.append(
                {key: labels[key] for key in ("potential_P", "potential_Q")}
            )
        values = pd.DataFrame(simulated)
        results.append(
            {
                "scenario": scenario,
                "ability_loading": loading,
                "targets": {
                    column: {
                        "mean": values[column].mean(),
                        "p10": values[column].quantile(0.1, "linear"),
                        "p90": values[column].quantile(0.9, "linear"),
                        "spearman_with_early_match": float(
                            spearmanr(sample["match_score"], values[column]).statistic
                        ),
                    }
                    for column in values.columns
                },
            }
        )
    return {
        "dataset": release["dataset_version"],
        "dataset_manifest_sha256": digest(manifest_path),
        "partition": "train",
        "applications": SAMPLE_SIZE,
        "sample": "First nonmissing match scores in stable application ID order",
        "noise_seed": NOISE_SEED,
        "assumption": "Latent professional fit contributes to simulated productivity and the ramp time. The strength is a scenario assumption.",
        "comparison": "The same applications, match scores and noise are used across all three scenarios. P and Q are generated potential outcomes.",
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    report = sensitivity()
    if options.check or OUTPUT.exists():
        if json.loads(OUTPUT.read_text(encoding="utf-8")) != report:
            raise ValueError(
                "The published productivity sensitivity report has changed."
            )
    else:
        write_json(OUTPUT, report)
    print(
        f"Verified three paired productivity scenarios on {report['applications']} training applications."
    )


if __name__ == "__main__":
    main()
