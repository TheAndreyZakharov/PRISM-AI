"""Deterministic serialization and checksums for artifacts."""

import json
from hashlib import file_digest
from pathlib import Path
from typing import Any


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def atomic_json(path: Path, value: Any) -> None:
    staging = path.with_suffix(".partial")
    write_json(staging, value)
    staging.replace(path)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return "sha256:" + file_digest(stream, "sha256").hexdigest()
