"""Index each fitted D3 comparison variant without publishing individual predictions."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT

RUN = ROOT / ".local/d3/training-runs/fresh-v1"
DESTINATION = ROOT / "reports/models/training/v1/research-model-cards.json"
NEURAL = {"mlp", "ft_transformer", "multitask_ft_transformer"}


def cards(run: Path) -> dict:
    summary = json.loads((run / "summary.json").read_text(encoding="utf-8"))
    report = run / "report"
    manifest = json.loads((report / "manifest.json").read_text(encoding="utf-8"))
    comparison = report / "comparison.csv"
    if digest(comparison) != manifest["files"]["comparison.csv"]:
        raise ValueError("The comparison table has changed.")
    if summary["status"] != "completed" or any(manifest["pending"].values()):
        raise ValueError("The training run and report must both be complete.")
    variants = defaultdict(list)
    with comparison.open(encoding="utf-8", newline="") as table:
        for row in csv.DictReader(table):
            key = (
                row["family"],
                row["stage"],
                row["label_origin"],
                row["seed"],
                row["output"],
            )
            variants[key].append(
                {
                    "target": row["target"],
                    "metric": row["metric"],
                    "value": float(row["value"]),
                    "evaluated_n": int(row["evaluated_rows"]),
                }
            )
    entries = []
    for (family, stage, label, seed, artifact), metrics in variants.items():
        if label == "confirmed_fills":
            feature_scope = "vacancy features at the first eligible checkpoint before offer acceptance"
            limits = "Filled synthetic vacancies with reconciled costs and durations."
        elif family == "dummy":
            feature_scope = "target distribution from train"
            limits = "Reference baseline for the comparison cohort."
        else:
            feature_scope = (
                "checkpoint numeric and categorical features with missingness"
            )
            if family in NEURAL:
                feature_scope += "; frozen E5 text embeddings"
            limits = "Synthetic outcome associations. Risk is higher for rare job families and incomplete evidence."
        if label == "observed":
            limits += " Only observed outcomes contribute to the metric."
        entries.append(
            {
                "family": family,
                "stage": stage,
                "label_origin": label,
                "seed": int(seed) if seed else None,
                "feature_scope": feature_scope,
                "limitations": limits,
                "artifact_path_components": [
                    component.split("-") for component in artifact.split("/")
                ],
                "assessment": metrics,
            }
        )
    return {
        "run": summary["run_id"],
        "started_at": summary["started_at"],
        "finished_at": summary["finished_at"],
        "dataset": "synthetic-v1",
        "training_fold": "train",
        "validation_fold": manifest["validation_fold"],
        "comparison_sha256": digest(comparison),
        "feature_contract": "data/config/stage_features_v1.yml",
        "use": "Development comparison and model selection within the documented experimental cohorts.",
        "cards": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    existing = cards(RUN)
    if args.check or DESTINATION.exists():
        if json.loads(DESTINATION.read_text(encoding="utf-8")) != existing:
            raise ValueError(
                "Published research cards differ from the verified report."
            )
    else:
        write_json(DESTINATION, existing)
    print(f"Verified {len(existing['cards'])} fitted comparison variants.")


if __name__ == "__main__":
    main()
