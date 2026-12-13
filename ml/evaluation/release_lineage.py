"""Replay provenance links between the source registry, dataset and shipped models."""

import argparse
import json
from pathlib import Path

from ml.artifact_io import digest, write_json
from ml.data_generation.source_catalog import REGISTRY_PATH, load_source_catalog

ROOT = REGISTRY_PATH.parents[2]
DATA = ROOT / "data/synthetic/v1/manifest.json"
ARTIFACTS = ROOT / "ml/artifacts"
STAGING = ROOT / "reports/evaluation/source-staging-v1.json"
RECEIPT = ROOT / "reports/evaluation/release-lineage-v1.json"
OUTPUTS = ("candidate-v2", "vacancy-cost-time-v1")


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def lineage() -> dict:
    release = read(DATA)
    release_hash = digest(DATA)
    stage = read(STAGING)
    registry = {source.id: source for source in load_source_catalog().sources}
    if stage["source_registry_sha256"] != digest(REGISTRY_PATH):
        raise ValueError("The staging receipt references a different source registry.")
    sources = {}
    for source in release["sources"]:
        entry = registry[source["source_id"]]
        if not all(
            source[key]
            for key in ("url", "version", "date_obtained", "license_or_terms")
        ):
            raise ValueError(f"Incomplete source metadata: {entry.id}")
        sources[entry.id] = source | {
            "data_origin": entry.data_origin,
            "label_origin": entry.label_origin,
        }
    for name, expected in release["configuration"].items():
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or digest(path) != expected:
            raise ValueError(f"A frozen generator configuration changed: {name}")
    models = {}
    for name in OUTPUTS:
        path = ARTIFACTS / name / "manifest.json"
        model = read(path)
        if model["release_sha256"] != release_hash:
            raise ValueError(f"Model uses a different dataset release: {name}")
        models[name] = {
            "manifest": path.relative_to(ROOT).as_posix(),
            "sha256": digest(path),
            "dataset_manifest_sha256": release_hash,
        }
    return {
        "dataset": {
            "manifest": DATA.relative_to(ROOT).as_posix(),
            "sha256": release_hash,
            "version": release["dataset_version"],
            "data_origin": release["data_origin"],
            "label_origin": release["label_origin"],
            "generator_seed": release["seed"],
            "generator_configuration": release["configuration"],
            "sources": sources,
        },
        "staging": {
            "receipt": STAGING.relative_to(ROOT).as_posix(),
            "sha256": digest(STAGING),
            "tables": len(stage["tables"]),
        },
        "deployed_models": models,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = lineage()
    if args.check or RECEIPT.exists():
        if read(RECEIPT) != report:
            raise ValueError("The published lineage receipt differs from the replay.")
    else:
        write_json(RECEIPT, report)
    print(
        f"Verified dataset provenance and {len(report['deployed_models'])} shipped artifacts."
    )


if __name__ == "__main__":
    main()
