"""Materialize reproducible local row memberships and a shareable split manifest."""

import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from ml.data_generation.source_inventory import INVENTORY, ROOT, inside, sha256_file
from ml.data_generation.split_assignment import (
    EXCLUDED,
    Groups,
    assign_groups,
    assign_published,
    count_active_overlaps,
    group_indexes,
    normalized,
    temporal_split,
)

POLICY = ROOT / "data/sources/split_policy.yml"


@dataclass(frozen=True)
class TableInput:
    source_id: str
    artifact: dict[str, Any]
    table: dict[str, Any]

    @property
    def relative_file(self) -> str:
        return self.table.get("file", self.artifact["file"])

    @property
    def digest(self) -> str:
        return self.table.get("sha256", self.artifact["sha256"])

    @property
    def media(self) -> str:
        return "csv" if self.artifact["media"] == "zip-csv" else self.artifact["media"]

    @property
    def locator(self) -> str:
        return self.table.get(
            "member", self.table.get("sheet", Path(self.relative_file).name)
        )

    def evidence(self) -> dict[str, Any]:
        return {
            "version": self.artifact["version"],
            "file": self.relative_file,
            "table": self.locator,
            "sha256": self.digest,
            "rows": self.table["rows"],
        }

    def read(self, root: Path) -> Iterator[dict[str, Any]]:
        file = inside(root, self.relative_file)
        if f"sha256:{sha256_file(file)}" != self.digest:
            raise ValueError(f"Input checksum changed: {self.relative_file}")
        if self.media == "csv":
            previous_limit = csv.field_size_limit(20_000_000)
            try:
                with file.open(encoding=self.table["encoding"], newline="") as stream:
                    yield from csv.DictReader(
                        stream, delimiter=self.table["delimiter"], strict=True
                    )
            finally:
                csv.field_size_limit(previous_limit)
        elif self.media == "jsonl":
            with file.open(encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():
                        yield json.loads(line)
        elif self.media == "xlsx":
            from openpyxl import load_workbook

            book = load_workbook(file, read_only=True, data_only=True, keep_links=False)
            try:
                records = book[self.locator].values
                header = next(records)
                for values in records:
                    if any(value is not None for value in values):
                        yield dict(zip(header, values, strict=True))
            finally:
                book.close()
        else:
            raise ValueError(f"Unsupported partitioned table type: {self.media}")


def select_inputs(
    config: dict[str, Any], artifacts: list[dict[str, Any]]
) -> list[TableInput]:
    options = [
        TableInput(item["source_id"], item, table)
        for item in artifacts
        if item["source_id"] == config["source_id"]
        for table in item["tables"]
    ]
    selectors = [
        config[key] for key in ("member", "sheet", "filename") if key in config
    ]
    if "published" in config:
        selectors = list(config["published"])
    result = []
    for selector in selectors:
        matches = [item for item in options if item.locator == selector]
        if len(matches) != 1:
            raise ValueError(
                f"Expected exactly one inventory match for {config['id']} / {selector}"
            )
        result.append(matches[0])
    if not result:
        raise ValueError(f"No tables selected for {config['id']}")
    return result


def parse_date(value: Any, pattern: str) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip() or pattern == "xlsx-date":
        return None
    try:
        return datetime.strptime(value.strip(), pattern).date()
    except ValueError:
        return None


@dataclass
class Observations:
    groups: list[int]
    labels: list[str | None]
    dates: list[date | None]
    identities: list[str]
    publishers: list[str]
    files_and_rows: list[tuple[str, int]]
    group_key_coverage: dict[str, int]


def observe(
    config: dict[str, Any], inputs: list[TableInput], root: Path
) -> Observations:
    labels = []
    dates = []
    identities = []
    publishers = []
    files_and_rows = []
    grouping = Groups(config.get("groups", []))
    identity_field = config.get("identity") or config.get("inherit", {}).get("column")
    for table in inputs:
        count = 0
        for index, row in enumerate(table.read(root), start=1):
            grouping.observe(row)
            files_and_rows.append((table.relative_file, index))
            if "stratify" in config:
                labels.append(normalized(row[config["stratify"]]) or None)
            else:
                labels.append(None)
            if "temporal" in config:
                event = config["temporal"]
                dates.append(parse_date(row[event["field"]], event["format"]))
            else:
                dates.append(None)
            if identity_field:
                identities.append(normalized(row[identity_field]))
            if "published" in config:
                publishers.append(config["published"][table.locator])
            count = index
        if count != table.table["rows"]:
            raise ValueError(
                f"Row count changed relative to the inventory: {table.relative_file}"
            )
    return Observations(
        grouping.stable_ids(),
        labels,
        dates,
        identities,
        publishers,
        files_and_rows,
        dict(sorted(grouping.key_counts.items())),
    )


def compare_or_write(path: Path, content: str, *, check: bool) -> None:
    if path.exists():
        if path.read_text(encoding="utf-8") != content:
            raise ValueError(
                f"Existing split evidence differs: {path}. Use a new release to change membership."
            )
        return
    if check:
        raise ValueError(f"Missing split evidence: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=path.parent,
        prefix=".split-",
        delete=False,
    ) as staging:
        staging.write(content)
    staged = Path(staging.name)
    try:
        os.link(staged, path)
    except FileExistsError:
        if path.read_text(encoding="utf-8") != content:
            raise ValueError(f"Existing split evidence differs: {path}") from None
    finally:
        staged.unlink()


def freeze_table(
    table: dict[str, Any],
    inputs: list[TableInput],
    policy: dict[str, Any],
    root: Path,
    registry: dict[str, dict[str, tuple[int, str]]],
    *,
    check: bool,
) -> dict[str, Any]:
    observed = observe(table, inputs, root)
    if "inherit" in table:
        parent = registry[table["inherit"]["table"]]
        if not all(key and key in parent for key in observed.identities):
            raise ValueError(f"Unmatched inherited identity in {table['id']}")
        observed.groups = [parent[key][0] for key in observed.identities]
        splits = [parent[key][1] for key in observed.identities]
    elif observed.publishers:
        splits = assign_published(observed.groups, observed.publishers, policy["seed"])
        if any(
            (fold == "test") != (split == "test")
            for fold, split in zip(observed.publishers, splits, strict=True)
        ):
            raise ValueError(f"Published test membership changed in {table['id']}")
    else:
        groups = group_indexes(observed.groups)
        assignment = assign_groups(
            groups, observed.labels, policy["fractions"], policy["seed"]
        )
        splits = [assignment[group] for group in observed.groups]

    overlap = count_active_overlaps(observed.groups, splits)
    if overlap:
        raise ValueError(
            f"Found overlapping identities or duplicate groups in {table['id']}"
        )
    if "identity" in table:
        if not all(observed.identities):
            raise ValueError(f"Missing identity in {table['id']}")
        registry[table["id"]] = {
            identity: (group, split)
            for identity, group, split in zip(
                observed.identities, observed.groups, splits, strict=True
            )
        }
    temporal = None
    temporal_rows = [""] * len(splits)
    if "temporal" in table:
        temporal_rows, boundary, status = temporal_split(
            observed.dates, observed.groups, splits, policy["temporal_fraction"]
        )
        early_groups = {
            g
            for g, flag in zip(observed.groups, temporal_rows, strict=True)
            if flag == "train"
        }
        later_groups = {
            g
            for g, flag in zip(observed.groups, temporal_rows, strict=True)
            if flag == "validation"
        }
        if early_groups & later_groups:
            raise ValueError(f"Temporal group overlap in {table['id']}")
        temporal = {
            "event_field": table["temporal"]["field"],
            "date_format": table["temporal"]["format"],
            "status": status,
            "first_validation_day": boundary.isoformat() if boundary else None,
            "counts": dict(sorted(Counter(temporal_rows).items())),
            "overlap_groups": 0,
        }

    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("file", "row_number", "group_id", "split", "temporal_split"))
    writer.writerows(
        (file, row, group, split, temporal_group)
        for (file, row), group, split, temporal_group in zip(
            observed.files_and_rows, observed.groups, splits, temporal_rows, strict=True
        )
    )
    membership = output.getvalue()
    relative = f".local/source-splits/{policy['release']}/{table['id']}.csv"

    distribution: dict[str, Counter[str]] = {}
    for split, label in zip(splits, observed.labels, strict=True):
        if label is not None:
            distribution.setdefault(split, Counter())[label] += 1
    sizes = Counter(observed.groups)
    counts = Counter(splits)
    active = {k for k, v in counts.items() if v and k != EXCLUDED}
    status = (
        "ready"
        if {"train", "validation_select", "validation_calibration", "test"} <= active
        else "insufficient_disjoint_groups"
    )
    compare_or_write(inside(root, relative), membership, check=check)
    return {
        "id": table["id"],
        "source_id": table["source_id"],
        "inputs": [item.evidence() for item in inputs],
        "status": status,
        "counts": dict(sorted(counts.items())),
        "class_counts": {
            split: dict(sorted(cls.items()))
            for split, cls in sorted(distribution.items())
        },
        "stratification_field": table.get("stratify"),
        "group_counts": {
            "total": len(sizes),
            "largest": max(sizes.values()),
            "overlaps": overlap,
        },
        "group_key_coverage": observed.group_key_coverage,
        "publisher_fold_counts": dict(sorted(Counter(observed.publishers).items())),
        "inherited_from": table.get("inherit", {}).get("table"),
        "membership_path": relative,
        "membership_sha256": f"sha256:{hashlib.sha256(membership.encode()).hexdigest()}",
        "temporal": temporal,
        "limitation": table["limitation"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    path = inside(
        ROOT, f"data/processed/source_splits/{policy['release']}/manifest.json"
    )
    artifacts = inventory["artifacts"]
    registry: dict[str, dict[str, tuple[int, str]]] = {}
    outputs = []
    for table in policy["tables"]:
        inputs = select_inputs(table, artifacts)
        result = freeze_table(table, inputs, policy, ROOT, registry, check=args.check)
        outputs.append(result)
        print(result["id"], result["status"], result["counts"])
    manifest = {
        "schema_version": 1,
        "release": policy["release"],
        "policy": POLICY.relative_to(ROOT).as_posix(),
        "policy_sha256": f"sha256:{sha256_file(POLICY)}",
        "source_inventory_sha256": f"sha256:{sha256_file(INVENTORY)}",
        "seed": policy["seed"],
        "target_fractions": policy["fractions"],
        "tables": outputs,
        "references": policy["references"],
    }
    compare_or_write(
        path,
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        check=args.check,
    )


if __name__ == "__main__":
    main()
