"""Verify and load a local model bundle from its manifest."""

import json
from pathlib import Path

from ml.artifact_io import digest
from ml.features.stages import stage_contract


def load_manifest(directory: Path, *, approved: bool = False) -> dict:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["feature_schema"] != stage_contract()["version"]:
        raise ValueError("Incompatible model feature schema.")
    if approved and manifest["status"] != "approved":
        raise ValueError("The local model bundle has not been approved.")
    root = directory.resolve()
    for name, checksum in manifest["files"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or digest(path) != checksum:
            raise ValueError(f"Invalid model bundle file {name}.")
    return manifest
