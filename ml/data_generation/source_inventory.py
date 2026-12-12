"""Verify acquisition artifacts and inventory tabular structure without exporting records."""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any
from zipfile import ZipFile, ZipInfo

import yaml

from ml.data_generation.source_catalog import REGISTRY_PATH, Source, load_source_catalog

ROOT = REGISTRY_PATH.parents[2]
ACQUISITIONS = ROOT / "data/sources/acquisitions.yml"
INVENTORY = ROOT / "data/sources/inventory.json"
MAX_UNCOMPRESSED_BYTES = 2 * 1024**3


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def safe_relative(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or "\\" in name
        or any(part in {"", ".", ".."} for part in name.split("/"))
    ):
        raise ValueError(f"Unsafe relative path: {name!r}")
    return path


def inside(root: Path, name: str) -> Path:
    path = root.joinpath(*safe_relative(name).parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes its data directory: {name!r}")
    return path


def safe_members(archive: ZipFile) -> list[ZipInfo]:
    members = [info for info in archive.infolist() if not info.is_dir()]
    if (
        len(members) > 10_000
        or sum(info.file_size for info in members) > MAX_UNCOMPRESSED_BYTES
    ):
        raise ValueError("Archive exceeds inspection limits.")
    names: set[PurePosixPath] = set()
    for info in members:
        name = safe_relative(info.filename)
        if (
            name in names
            or stat.S_ISLNK(info.external_attr >> 16)
            or info.flag_bits & 1
        ):
            raise ValueError(f"Unsupported or duplicate ZIP entry: {info.filename!r}")
        names.add(name)
    return members


def materialize_member(archive: ZipFile, member: ZipInfo, raw_root: Path) -> Path:
    path = inside(raw_root, member.filename)
    if path.exists():
        with archive.open(member) as content:
            expected = hashlib.file_digest(content, "sha256").hexdigest()
        if sha256_file(path) != expected:
            raise ValueError(f"Existing raw file differs from the archive: {path.name}")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        archive.open(member) as content,
        tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".extract-", delete=False
        ) as staging,
    ):
        shutil.copyfileobj(content, staging)
    staging_path = Path(staging.name)
    try:
        os.link(staging_path, path)
    except FileExistsError:
        if sha256_file(path) != sha256_file(staging_path):
            raise ValueError(
                f"A different raw file already exists: {path.name}"
            ) from None
    staging_path.unlink()
    return path


def summarize_rows(header: list[str], rows: Iterable[Iterable[Any]]) -> dict[str, Any]:
    if not header:
        raise ValueError("A tabular source has an empty header.")
    count = width_mismatches = 0
    for row in rows:
        values = tuple(row)
        if not values or all(value is None for value in values):
            continue
        count += 1
        width_mismatches += len(values) != len(header)
    return {
        "rows": count,
        "column_count": len(header),
        "columns": header,
        "width_mismatches": width_mismatches,
    }


def inspect_csv(path: Path, encoding: str, delimiter: str) -> dict[str, Any]:
    previous_limit = csv.field_size_limit(20_000_000)
    try:
        with path.open(encoding=encoding, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter, strict=True)
            table = summarize_rows(next(reader, []), reader)
    finally:
        csv.field_size_limit(previous_limit)
    return {"encoding": encoding, "delimiter": delimiter, **table}


def inspect_workbook(path: Path) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    with ZipFile(path) as archive:
        safe_members(archive)
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        summaries = []
        for sheet in book.worksheets:
            rows = sheet.iter_rows(values_only=True)
            first = next(
                (row for row in rows if any(item is not None for item in row)), ()
            )
            headers = [str(value) if value is not None else "" for value in first]
            if headers:
                summaries.append(
                    {"sheet": sheet.title, **summarize_rows(headers, rows)}
                )
        return summaries
    finally:
        book.close()


def inspect_json(path: Path, mode: str) -> dict[str, Any]:
    if mode == "jsonl":
        columns: set[str] = set()
        count = 0
        with path.open(encoding="utf-8") as rows:
            for line in rows:
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(
                        f"Expected a record object in {path.name} at row {count + 1}"
                    )
                columns.update(row)
                count += 1
        return {"rows": count, "column_count": len(columns), "columns": sorted(columns)}
    document = json.loads(path.read_text(encoding="utf-8"))
    if mode == "esco":
        rows = document["_embedded"]["results"]
    else:
        rows = document
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Expected an array of record objects in {path.name}")
    columns = sorted(set().union(*(row.keys() for row in rows)))
    result = {"rows": len(rows), "column_count": len(columns), "columns": columns}
    if mode == "esco":
        result["provider_total"] = document["total"]
    return result


def table_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def inspect_artifact(
    root: Path, source: Source, item: dict[str, Any]
) -> dict[str, Any]:
    input_path = inside(root / "downloads", item["file"])
    relative = input_path.relative_to(root / "downloads")
    if relative.parts[:2] != (source.id, item["version"]):
        raise ValueError(
            f"Acquisition path must match its source ID and version: {relative}"
        )
    version = item["version"]
    if re.fullmatch(r"[0-9a-f]{40}", version):
        version = f"commit:{version}"
    record = {
        "source_id": source.id,
        "version": version,
        "obtained_on": item["obtained_on"],
        "url": item["url"],
        "file": table_path(input_path, root),
        "media": item["media"],
        "bytes": input_path.stat().st_size,
        "sha256": f"sha256:{sha256_file(input_path)}",
        "tables": [],
    }
    tables = record["tables"]
    if item["media"] == "zip-csv":
        raw_root = inside(root / "data/raw", f"{source.id}/{item['version']}")
        with ZipFile(input_path) as archive:
            members = safe_members(archive)
            for member in members:
                if PurePosixPath(member.filename).suffix.lower() != ".csv":
                    continue
                dest = materialize_member(archive, member, raw_root)
                table = inspect_csv(
                    dest, item.get("encoding", "utf-8-sig"), item.get("delimiter", ",")
                )
                tables.append(
                    {
                        "member": member.filename,
                        "file": table_path(dest, root),
                        "sha256": f"sha256:{sha256_file(dest)}",
                        "bytes": dest.stat().st_size,
                        **table,
                    }
                )
        if not tables:
            raise ValueError(f"No CSV entries found in {input_path.name}")
    elif item["media"] == "xlsx":
        tables.extend(inspect_workbook(input_path))
    elif item["media"] == "csv":
        tables.append(
            inspect_csv(
                input_path,
                item.get("encoding", "utf-8-sig"),
                item.get("delimiter", ","),
            )
        )
    elif item["media"] in {"json-records", "jsonl", "esco"}:
        tables.append(inspect_json(input_path, item["media"]))
    elif item["media"] != "html":
        raise ValueError(f"Unsupported source format: {item['media']}")
    return record


def compare_registry(
    sources: list[Source], artifacts: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    comparisons = []
    for source in sources:
        if source.acquisition["method"] != "kaggle_public_zip":
            continue
        records = [entry for entry in artifacts if entry["source_id"] == source.id]
        if not records:
            comparisons.append({"source_id": source.id, "status": "unavailable"})
            continue
        tables = [table for entry in records for table in entry["tables"]]
        fields = {
            name.strip().casefold() for table in tables for name in table["columns"]
        }
        names = {table["member"] for table in tables}
        actual_rows = sum(table["rows"] for table in tables)
        actual_bytes = sum(table["bytes"] for table in tables)
        expected_rows = source.expected_size.get("publisher_rows")
        expected_bytes = source.expected_size.get("publisher_bytes")
        comparisons.append(
            {
                "source_id": source.id,
                "missing_files": [
                    name for name in source.expected_files if name not in names
                ],
                "missing_expected_fields": [
                    name
                    for name in source.expected_fields
                    if name.strip().casefold() not in fields
                ],
                "publisher_rows_match": actual_rows == expected_rows
                if expected_rows is not None
                else None,
                "publisher_uncompressed_bytes_match": actual_bytes == expected_bytes
                if expected_bytes is not None
                else None,
            }
        )
    return comparisons


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare current inputs to the recorded inventory.",
    )
    args = parser.parse_args()
    catalog = load_source_catalog()
    by_id = {source.id: source for source in catalog.sources}
    config = yaml.safe_load(ACQUISITIONS.read_text(encoding="utf-8"))
    entries = [
        inspect_artifact(ROOT, by_id[item["source_id"]], item)
        for item in config["files"]
    ]
    seen = {entry["file"] for entry in entries}
    if len(seen) != len(entries):
        raise SystemExit("The same artifact is listed more than once.")
    output = {
        "schema_version": 1,
        "artifacts": entries,
        "registry_comparisons": compare_registry(catalog.sources, entries),
        "unavailable_or_deferred": config["unavailable_or_deferred"],
    }
    formatted = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    if args.check or INVENTORY.exists():
        if not INVENTORY.exists() or INVENTORY.read_text(encoding="utf-8") != formatted:
            raise SystemExit(
                "Source inventory differs from the acquired inputs. Review the version before replacing it."
            )
    else:
        INVENTORY.write_text(formatted, encoding="utf-8")
    print(
        f"Verified {len(entries)} artifacts across {len({r['source_id'] for r in entries})} sources."
    )


if __name__ == "__main__":
    main()
