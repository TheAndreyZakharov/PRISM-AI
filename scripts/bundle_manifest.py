"""Inventory the immutable files in a local arm64 acceptance application."""

import argparse
import json
import subprocess
from hashlib import file_digest
from pathlib import Path

from services.api.readiness import DATABASE_REVISION, FEATURE_SCHEMA_VERSION


def inventory(root: Path) -> dict:
    files = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            if not path.resolve().is_relative_to(root):
                raise ValueError(
                    f"Bundle resource points outside the application: {name}"
                )
            files[name] = {"symlink": path.readlink().as_posix()}
        elif path.is_file():
            with path.open("rb") as stream:
                files[name] = {
                    "bytes": path.stat().st_size,
                    "sha256": file_digest(stream, "sha256").hexdigest(),
                }
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.application.resolve(strict=True)
    if root.suffix != ".app":
        parser.error("Select a local app bundle.")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    files = inventory(root)
    resources = root / "Contents/Resources/runtime/_internal"
    required = (
        "alembic.ini",
        "data/config/metric_definitions.yml",
        "data/config/quality_labels_v1.yml",
        "data/config/stage_features_v1.yml",
        "data/config/text_embedding_v1.yml",
        "kernels/_internals/python_depends.json",
        "tessdata/eng.traineddata",
        "tessdata/rus.traineddata",
    )
    missing = [name for name in required if not (resources / name).is_file()]
    if missing:
        raise ValueError(f"Missing runtime data: {', '.join(missing)}")
    encoder = json.loads(
        (resources / ".local/d3/e5/acquisition.json").read_text(encoding="utf-8")
    )
    value = {
        "variant": "independent_acceptance",
        "architecture": "arm64",
        "source_head": head,
        "database_revision": DATABASE_REVISION,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "prediction_model": None,
        "text_encoder_revision": encoder["revision"],
        "files": files,
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
