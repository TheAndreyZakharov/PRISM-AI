"""Publish verifiable probability profiles for the frozen synthetic release."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.generator_evidence import REPORT, load_evidence
from ml.features.release import DEFAULT_RELEASE

DESTINATION = ROOT / "data/processed/source_probability_profiles"
MASS_CONSTANT = 500


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def source_weights(profiles: list[dict]) -> list[dict]:
    masses = []
    for profile in profiles:
        n = profile["n"]
        provenance = profile["provenance"]
        compatibility = profile["compatibility"]
        if (
            type(n) is not int
            or n < 0
            or provenance not in (0.5, 1)
            or compatibility not in (0, 0.5, 1)
        ):
            raise ValueError("Invalid probability profile support or credibility.")
        masses.append(provenance * compatibility * n / (n + MASS_CONSTANT))
    total = sum(masses)
    return [
        profile | {"mass": mass, "weight": mass / total if total else 0}
        for profile, mass in zip(profiles, masses, strict=True)
    ]


def _experience(bands: dict, settings: dict) -> dict:
    return {
        level: {
            "range_months": band["range_months"],
            "minimum_support": settings["experiment.smoothing"]["minimum_support"],
            "per_role_range_filter": "data/config/role_profiles.yml",
            "zero_weight_or_low_support": "uniform inclusive integer draw over role experience range",
            "sources": source_weights(
                [
                    {
                        "source_id": "resume-screening-200k",
                        "fold": "train",
                        "field": "experience_years",
                        "provenance": 0.5,
                        "compatibility": 1,
                        "n": band["n"],
                        "month_counts": band["histogram"],
                    }
                ]
            ),
        }
        for level, band in bands.items()
    }


def _start_delay(measurements: dict, setting: dict) -> dict:
    sample = measurements["stats"][setting["source_field"]]
    return {
        "rescale_to_median_days": setting["simulation_median_days"],
        "cap_days": setting["simulation_max_days"],
        "sampling": "piecewise linear inverse CDF with nearest-day rounding",
        "sources": source_weights(
            [
                {
                    "source_id": measurements["source_id"],
                    "fold": measurements["fold"],
                    "field": setting["source_field"],
                    "provenance": 0.5,
                    "compatibility": 0.5,
                    "n": sample["n"],
                    "quantiles_days": sample["quantiles"],
                }
            ]
        ),
    }


def profiles() -> dict:
    evidence_path = REPORT / "manifest.json"
    measurement_path = REPORT / "measurements.json"
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = _read(release_path)
    evidence = _read(evidence_path)
    if release["configuration"][evidence_path.relative_to(ROOT).as_posix()] != digest(
        evidence_path
    ) or evidence["files"][measurement_path.name] != digest(measurement_path):
        raise ValueError("The source measurements do not match the frozen release.")
    policy = load_evidence()
    measurements = _read(measurement_path)
    settings = release["settings"]
    transferred = {
        "candidate.experience": _experience(
            measurements["experience_months"]["bands"], settings
        ),
        "funnel.start_delay": _start_delay(
            measurements["hrmd_hire_to_join"], settings["funnel.start_delay"]
        ),
    }
    if transferred.keys() != {
        key
        for key, entry in policy["parameters"].items()
        if entry["kind"] == "profile_shape"
    }:
        raise ValueError("Every source shape needs an explicit transfer profile.")
    families = {
        group: {
            name: {
                "origin": policy["parameters"][name]["kind"],
                "unit": policy["parameters"][name]["unit"],
                "setting": settings[name],
                "source_probability": transferred.get(name),
            }
            for name in keys
        }
        for group, keys in policy["parameter_groups"].items()
    }
    return {
        "dataset": release["dataset_version"],
        "seed": release["seed"],
        "dataset_manifest_sha256": digest(release_path),
        "source_evidence_sha256": digest(evidence_path),
        "sample_size_regularization": MASS_CONSTANT,
        "source_dispositions": policy["source_decisions"],
        "parameter_families": families,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = profiles()
    directory = DESTINATION / payload["dataset"]
    output = directory / "profiles.json"
    if args.check or directory.exists():
        if _read(output) != payload:
            raise ValueError(
                "Published probability profiles differ from the frozen evidence."
            )
    else:
        DESTINATION.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=DESTINATION, prefix=".staging-") as staging:
            candidate = Path(staging) / "profile"
            candidate.mkdir()
            write_json(candidate / output.name, payload)
            candidate.rename(directory)
    print(
        f"Verified {len(payload['parameter_families'])} parameter families for {payload['dataset']}."
    )


if __name__ == "__main__":
    main()
