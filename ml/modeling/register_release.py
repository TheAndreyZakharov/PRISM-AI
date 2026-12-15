"""Register an evaluated export and keep an auditable local rollback target."""

import argparse
import os
import shutil
import tempfile
from pathlib import Path

from ml.artifact_io import atomic_json, digest
from ml.data_generation.engineering_profiles import ROOT
from ml.inference.bundle import load_manifest
from ml.modeling.calibrate_release import D3, read

D5 = ROOT / ".local/d5"

REGISTRY = ROOT / "ml/artifacts"


def _version(value: str) -> str:
    if Path(value).name != value or value in {".", "..", "approved"}:
        raise ValueError("Use an immutable local model version ID.")
    return value


def _check_evaluation(manifest: dict, report: dict, evaluated_hash: str) -> None:
    if (
        report["bundle_manifest_sha256"] != evaluated_hash
        or report["fold"] != "test"
        or report["passed"] is not True
        or report["failures"]
    ):
        raise ValueError("The model must have passed its linked final evaluation.")
    if set(manifest["stages"]) != set(report["stages"]):
        raise ValueError("Final evaluation does not cover every model checkpoint.")


def _approved_export(directory: Path):
    bundle = directory / "bundle"
    manifest = load_manifest(bundle)
    evaluation_path = directory / "final-evaluation.json"
    report = read(evaluation_path)
    if manifest["status"] != "exported":
        raise ValueError("The model must be exported before registration.")
    _check_evaluation(manifest, report, digest(bundle / "manifest.json"))
    return bundle, manifest, evaluation_path, report


def _card(manifest, report) -> str:
    lines = [
        f"# PRISM AI model {manifest['version']}",
        "",
        "The model estimates synthetic potential recruitment outcomes by confirmed checkpoint.",
        "The hiring decision remains with the recruiter.",
        "Performance on actual applicants has not been established.",
        "",
        f"- Training release — {manifest['dataset']}",
        f"- Feature schema — {manifest['feature_schema']}",
        f"- Training comparison — {manifest['source_run']}",
        "- Final evaluation — synthetic held-out test",
        "- Context — supported engineering and technical roles with professional evidence",
        "- Explanation — local grouped Shapley values relative to a neutral reference",
        "",
        "| Stage | Seed | Q MAE | Q range coverage | A Brier | R12 Brier |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for stage, spec in manifest["stages"].items():
        scores = report["stages"][stage]["targets"]
        quality = scores["Q"]["metrics"]
        lines.append(
            f"| {stage} | {spec['seed']} | {quality['mae']:.4f} | "
            f"{quality['interval_coverage']:.1%} | {scores['A']['metrics']['brier']:.4f} | "
            f"{scores['R12']['metrics']['brier']:.4f} |"
        )
    return "\n".join(lines) + "\n"


def activate(version: str):
    version = _version(version)
    target = REGISTRY / version
    if target.resolve() != REGISTRY.resolve() / version or target.is_symlink():
        raise ValueError("The approved target must be a local version directory.")
    manifest = load_manifest(target, approved=True)
    if manifest["version"] != version:
        raise ValueError("Registry directory and version differ.")
    _check_evaluation(
        manifest,
        read(target / "final-evaluation.json"),
        manifest["evaluated_bundle_sha256"],
    )
    with tempfile.TemporaryDirectory(dir=REGISTRY, prefix="activate-") as staging:
        marker = Path(staging) / "approved"
        marker.symlink_to(version, target_is_directory=True)
        os.replace(marker, REGISTRY / "approved")


def register(
    version: str,
    *,
    activate_after: bool = True,
    source_version: str | None = None,
):
    version = _version(version)
    source_version = _version(source_version or version)
    bundle, manifest, evaluation_path, report = _approved_export(D5 / source_version)
    target = REGISTRY / version
    REGISTRY.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"Immutable model release already exists: {version}")
    with tempfile.TemporaryDirectory(dir=REGISTRY, prefix="register-") as staging:
        release = Path(staging) / version
        shutil.copytree(bundle, release)
        shutil.copyfile(evaluation_path, release / "final-evaluation.json")
        manifest["version"] = version
        training = D3 / "training-runs" / manifest["source_run"]
        vacancy_source = training / "vacancy"
        if vacancy_source.is_dir():
            vacancy_receipt = read(vacancy_source / "manifest.json")
            if vacancy_receipt.get("release_sha256") != report["dataset_sha256"]:
                raise ValueError("The vacancy forecasts use a different data release.")
            shutil.copytree(vacancy_source, release / "vacancy-cost-time")
            manifest["vacancy_artifact"] = "vacancy-cost-time"
            for path in (release / "vacancy-cost-time").rglob("*"):
                if path.is_file():
                    name = path.relative_to(release).as_posix()
                    manifest["files"][name] = digest(path)
        (release / "MODEL_CARD.md").write_text(
            _card(manifest, report), encoding="utf-8"
        )
        manifest["status"] = "approved"
        for name in ("final-evaluation.json", "MODEL_CARD.md"):
            manifest["files"][name] = digest(release / name)
        manifest["evaluated_bundle_sha256"] = report["bundle_manifest_sha256"]
        atomic_json(release / "manifest.json", manifest)
        load_manifest(release, approved=True)
        release.rename(target)
    if activate_after:
        activate(version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument(
        "--activate", action="store_true", help="Activate an existing approved version."
    )
    parser.add_argument(
        "--no-activate",
        action="store_true",
        help="Register the verified model while keeping the current approved alias active.",
    )
    parser.add_argument(
        "--source-version",
        help="D5 candidate version to register under this immutable registry version.",
    )
    args = parser.parse_args()
    if args.activate and args.no_activate:
        parser.error("Choose either --activate or --no-activate.")
    if args.activate:
        activate(args.version)
    else:
        register(
            args.version,
            activate_after=not args.no_activate,
            source_version=args.source_version,
        )


if __name__ == "__main__":
    main()
