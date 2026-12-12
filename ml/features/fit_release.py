"""Fit stage preprocessors on train and check coverage on development folds."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from ml.data_generation.analytical_schema import load_schema
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import digest, encode, write_json
from ml.features.preprocessing import contract_sha256, fit_preprocessor, transform
from ml.features.release import (
    DEFAULT_RELEASE,
    DEVELOPMENT,
    development_applications,
    development_snapshots,
    verify_release,
)
from ml.features.stages import stage_contract
from ml.features.temporal import temporal_partition


def fit_release(destination: Path) -> dict:
    manifest = verify_release()
    schema = load_schema()
    contract = stage_contract()
    checkpoints = {
        name: item["event"] for name, item in schema["stage_checkpoints"].items()
    }
    if schema["version"] != contract["analytical_schema"] or checkpoints != {
        name: item["event"] for name, item in contract["checkpoints"].items()
    }:
        raise ValueError("Feature and analytical stage contracts disagree.")
    cutoff = datetime.fromisoformat(manifest["operation_as_of"])
    training = defaultdict(list)
    for snapshot in development_snapshots(DEFAULT_RELEASE, "train", cutoff):
        training[snapshot.stage].append(snapshot)
    stages = list(stage_contract()["checkpoints"])
    preprocessors = {
        stage: fit_preprocessor(stage, training[stage]) for stage in stages
    }
    coverage = {"train": {stage: len(training[stage]) for stage in stages}}
    del training
    for partition in DEVELOPMENT[1:]:
        counts = Counter()
        for snapshot in development_snapshots(DEFAULT_RELEASE, partition, cutoff):
            transform(snapshot, preprocessors[snapshot.stage])
            counts[snapshot.stage] += 1
        coverage[partition] = {stage: counts[stage] for stage in stages}
    temporal = temporal_partition(development_applications(DEFAULT_RELEASE, "train"))
    if not temporal["train"] or not temporal["validation"]:
        raise ValueError("Temporal grouping leaves insufficient development data.")
    destination.mkdir(parents=True, exist_ok=False)
    weights = destination / "preprocessors.json"
    write_json(weights, preprocessors)
    summary = {
        "source_release": manifest["dataset_version"],
        "release_manifest_sha256": digest(DEFAULT_RELEASE / "manifest.json"),
        "frozen_membership_sha256": manifest["split_membership_sha256"],
        "feature_contract_sha256": contract_sha256(),
        "source_sha256": {
            path.name: digest(path)
            for path in sorted(Path(__file__).parent.glob("*.py"))
        },
        "preprocessors_sha256": digest(weights),
        "coverage": coverage,
        "temporal_train_split": {
            "cutoff": temporal["cutoff"].isoformat(),
            **{
                key: len(temporal[key])
                for key in ("train", "validation", "excluded_overlap")
            },
        },
    }
    write_json(destination / "manifest.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    destination = args.output.resolve()
    if not destination.is_relative_to(ROOT / ".local" / "d1") or destination.exists():
        raise SystemExit("Use a new output directory under .local/d1.")
    print(encode(fit_release(destination)))


if __name__ == "__main__":
    main()
