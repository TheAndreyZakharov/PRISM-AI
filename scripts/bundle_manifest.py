"""Inventory the immutable files in a local arm64 acceptance application."""

import argparse
import json
import subprocess
from hashlib import file_digest
from pathlib import Path

from ml.artifact_io import digest
from ml.inference.bundle import load_manifest
from ml.inference.vacancy_projection import ARTIFACT, load_projections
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
    parser.add_argument(
        "--model-source",
        type=Path,
        default=Path("ml/artifacts/approved"),
        help="Registry folder whose approved artifact was embedded in the app.",
    )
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
    model_path = resources / "ml/artifacts/approved"
    model = load_manifest(model_path, approved=True) if model_path.is_dir() else None
    prediction_model = None
    if model:
        source = args.model_source / "manifest.json"
        embedded = model_path / "manifest.json"
        if digest(source) != digest(embedded):
            raise ValueError(
                "The packaged model manifest differs from the active approved artifact."
            )
        load_projections(model_path, model["files"]["final-evaluation.json"])
        prediction_model = {
            "version": model["version"],
            "dataset": model["dataset"],
            "feature_schema": model["feature_schema"],
            "manifest_sha256": digest(embedded),
            "evaluated_bundle_sha256": model["evaluated_bundle_sha256"],
            "vacancy_projection_sha256": digest(
                model_path
                / model.get("vacancy_artifact", f"../{ARTIFACT}")
                / "manifest.json"
            ),
        }
    value = {
        "variant": "local_release" if model else "independent_acceptance",
        "architecture": "arm64",
        "source_head": head,
        "database_revision": DATABASE_REVISION,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "prediction_model": prediction_model,
        "text_encoder_revision": encoder["revision"],
        "files": files,
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
