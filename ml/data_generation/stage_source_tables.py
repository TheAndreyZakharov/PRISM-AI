"""Create repository-local typed tables from verified source partitions."""

import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import read_yaml
from ml.data_generation.profile_inputs import (
    PROFILE_FOLDS,
    ROOT,
    SPLIT_RELEASE,
    iter_records,
    verified_inputs,
)
from ml.data_generation.profile_statistics import prepare
from ml.data_generation.source_catalog import REGISTRY_PATH, load_source_catalog

POLICY = ROOT / "data/sources/profile_policy.yml"
STAGING_ROOT = ROOT / ".local/source-staging"
TRANSFER_FIELDS = {
    "screening-200k": {"experience_years"},
    "hrmd": {"Hire Date", "Join Date", "source_hire_to_join_days"},
}


def stage_table(entry, tables, rules, source, fold, output):
    source_rows = pd.DataFrame.from_records(iter_records(ROOT, entry, tables, fold))
    if len(source_rows) != entry["counts"][fold]:
        raise ValueError(f"Source row count mismatch for {entry['id']}/{fold}.")
    frame = prepare(source_rows, rules)
    blocked = {
        name
        for role in ("id", "protected/audit", "unknown")
        for name in rules["roles"].get(role, [])
    }
    blocked |= {f"{name}__words" for name in blocked}
    typed = pd.concat([frame.numeric, frame.categorical, frame.dates], axis=1)
    typed = typed.loc[:, ~typed.columns.duplicated()]
    typed = typed.drop(columns=sorted(blocked), errors="ignore")
    parquet = output / f"{entry['id']}.parquet"
    typed.to_parquet(parquet, index=False)
    transfer = TRANSFER_FIELDS.get(entry["id"], set())
    diagnostic = rules.get("diagnostic", {})
    features = set(diagnostic.get("features", ())) | {diagnostic.get("target")}
    fields = {}
    for name in sorted(set(source_rows.columns) | set(typed.columns)):
        if name in blocked:
            purpose = "excluded"
        elif name in transfer:
            purpose = "generator_parameter"
        elif name in features or f"{name}__words" in features:
            purpose = "diagnostic"
        elif name in typed:
            purpose = "external_reference"
        elif name in rules.get("lengths", ()):
            purpose = "text_corpus"
        else:
            purpose = "excluded"
        fields[name] = {
            "purpose": purpose,
            "materialized": name in typed,
            "canonical_name": rules.get("canonical", {}).get(name, name),
        }
    source_inputs = []
    for evidence in entry["inputs"]:
        (descriptor,) = (
            table
            for table in tables
            if table.source_id == entry["source_id"] and table.evidence() == evidence
        )
        source_inputs.append(
            evidence | {"acquired_on": descriptor.artifact["obtained_on"]}
        )
    return {
        "data_origin": source.data_origin,
        "label_origin": source.label_origin,
        "source_id": source.id,
        "source_url": str(source.url),
        "source_version": (
            f"commit:{source.version}"
            if re.fullmatch(r"[0-9a-f]{40}", source.version)
            else source.version
        ),
        "terms": source.terms,
        "limitations": [source.restrictions, entry.get("limitation")],
        "source_tables": source_inputs,
        "fields": fields,
        "fold": fold,
        "rows": len(typed),
        "file": parquet.name,
        "sha256": digest(parquet),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--fold", choices=sorted(PROFILE_FOLDS), default="train")
    parser.add_argument("--table", action="append", default=[])
    args = parser.parse_args()
    if (
        not args.run_id.isascii()
        or not args.run_id.replace("-", "").replace("_", "").isalnum()
    ):
        parser.error(
            "Use an ASCII run ID with letters, digits, hyphens and underscores."
        )
    release, tables = verified_inputs()
    entries = [
        entry
        for entry in release["tables"]
        if not args.table or entry["id"] in args.table
    ]
    if not entries or set(args.table) - {entry["id"] for entry in entries}:
        parser.error("Select IDs from the frozen source tables.")
    catalog = {source.id: source for source in load_source_catalog().sources}
    policy = read_yaml(POLICY)
    destination = STAGING_ROOT / args.run_id
    if destination.exists():
        parser.error("Use a new run ID.")
    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=STAGING_ROOT, prefix=".stage-") as workspace:
        output = Path(workspace) / args.run_id
        output.mkdir()
        staged = {
            entry["id"]: stage_table(
                entry,
                tables,
                policy["tables"][entry["id"]],
                catalog[entry["source_id"]],
                args.fold,
                output,
            )
            for entry in entries
        }
        write_json(
            output / "manifest.json",
            {
                "schema_version": 1,
                "source_registry_sha256": digest(REGISTRY_PATH),
                "split_manifest_sha256": digest(SPLIT_RELEASE),
                "policy_sha256": digest(POLICY),
                "split_seed": release["seed"],
                "tables": staged,
            },
        )
        output.rename(destination)
    print(f"Staged {len(staged)} verified tables in {destination.relative_to(ROOT)}.")


if __name__ == "__main__":
    main()
