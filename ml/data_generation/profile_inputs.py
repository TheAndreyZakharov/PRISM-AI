"""Read explicitly selected folds from the verified source split release."""

import csv
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ml.data_generation.source_inventory import INVENTORY, ROOT, inside, sha256_file
from ml.data_generation.source_splits import TableInput

SPLIT_RELEASE = ROOT / "data/processed/source_splits/v1/manifest.json"
PROFILE_FOLDS = frozenset(
    {"train", "validation_select", "validation_calibration", "test"}
)
MEMBERSHIP_FIELDS = ["file", "row_number", "group_id", "split", "temporal_split"]


def verified_inputs(
    release_path: Path = SPLIT_RELEASE,
    inventory_path: Path = INVENTORY,
) -> tuple[dict[str, Any], list[TableInput]]:
    release = json.loads(release_path.read_text(encoding="utf-8"))
    if release["source_inventory_sha256"] != f"sha256:{sha256_file(inventory_path)}":
        raise ValueError(
            "The split release was frozen against a different source inventory."
        )
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory_tables = [
        TableInput(artifact["source_id"], artifact, table)
        for artifact in inventory["artifacts"]
        for table in artifact["tables"]
    ]
    return release, inventory_tables


def read_memberships(root: Path, entry: dict[str, Any]) -> list[dict[str, str]]:
    path = inside(root, entry["membership_path"])
    if f"sha256:{sha256_file(path)}" != entry["membership_sha256"]:
        raise ValueError(f"Membership checksum changed: {entry['id']}")
    with path.open(encoding="utf-8", newline="") as stream:
        encoded = csv.DictReader(stream)
        if encoded.fieldnames != MEMBERSHIP_FIELDS:
            raise ValueError(f"Unexpected membership schema: {entry['id']}")
        memberships = list(encoded)
    if Counter(row["split"] for row in memberships) != Counter(entry["counts"]):
        raise ValueError(f"Membership count mismatch: {entry['id']}")
    return memberships


def iter_records(
    root: Path,
    entry: dict[str, Any],
    inventory_tables: list[TableInput],
    fold: str = "train",
    *,
    temporal: bool = False,
) -> Iterator[dict[str, Any]]:
    """Yield only the requested records; still verify the full input membership."""
    if temporal:
        time_manifest = entry.get("temporal") or {}
        if (
            fold not in {"train", "validation"}
            or time_manifest.get("status") != "ready"
        ):
            raise ValueError("Expected a verified temporal train or validation fold.")
    elif fold not in PROFILE_FOLDS:
        raise ValueError(f"Unsupported profiling fold: {fold}")
    memberships = iter(read_memberships(root, entry))
    for evidence in entry["inputs"]:
        matches = [
            table
            for table in inventory_tables
            if table.source_id == entry["source_id"] and table.evidence() == evidence
        ]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous verified table: {entry['id']}")
        table = matches[0]
        for ordinal, source_row in enumerate(table.read(root), start=1):
            member = next(memberships, None)
            if (
                member is None
                or member["file"] != table.relative_file
                or member["row_number"] != str(ordinal)
            ):
                raise ValueError(
                    f"Membership order changed: {entry['id']} row {ordinal}"
                )
            label = member["temporal_split"] if temporal else member["split"]
            if label == fold:
                yield source_row
    if next(memberships, None) is not None:
        raise ValueError(
            f"Membership has records beyond the verified source: {entry['id']}"
        )
