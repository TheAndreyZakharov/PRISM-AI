"""Verify the evidence and scope of the two source transfers into synthetic-v1."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ml.artifact_io import digest, write_json
from ml.data_generation.profile_inputs import ROOT, iter_records, verified_inputs
from ml.data_generation.source_probability_profiles import DESTINATION, profiles
from ml.data_generation.source_splits import parse_date

OUTPUT = ROOT / "reports/evaluation/source-transfer-support-v1.json"
REPORTS = ROOT / "reports/datasets"
SURVIVAL = ROOT / "reports/evaluation/survival-support-v1.json"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def reference(path: Path) -> dict:
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path)}


def audit() -> dict:
    release = profiles()
    probability_path = DESTINATION / release["dataset"] / "profiles.json"
    if read_json(probability_path) != release:
        raise ValueError("The published probability profiles differ from the replay.")
    experience = release["parameter_families"]["candidate"]["candidate.experience"][
        "source_probability"
    ]
    screening_path = REPORTS / "resume-screening-200k/b4-v4/screening-200k/profile.json"
    screening = read_json(screening_path)
    field = next(
        item for item in screening["fields"] if item["field"] == "experience_years"
    )
    support = {band: profile["sources"][0]["n"] for band, profile in experience.items()}
    observed = screening["numeric"]["experience_years"]["count"]
    if observed + field["missing"] + field["invalid_nonempty"] != screening["rows"]:
        raise ValueError("Screening experience completeness differs from the profile.")

    split, tables = verified_inputs()
    hrmd = next(item for item in split["tables"] if item["id"] == "hrmd")
    path = REPORTS / "hrmd-recruitment/b4-v4/hrmd/profile.json"
    profile = read_json(path)
    hire = []
    join = []
    gaps = Counter()
    for row in iter_records(ROOT, hrmd, tables):
        hire_day = parse_date(row["Hire Date"], "xlsx-date")
        join_day = parse_date(row["Join Date"], "xlsx-date")
        if hire_day is not None:
            hire.append(hire_day)
        if join_day is not None:
            join.append(join_day)
        if hire_day is not None and join_day is not None:
            gaps[(join_day - hire_day).days] += 1
    supported = profile["numeric"]["source_hire_to_join_days"]["count"]
    if sum(n for days, n in gaps.items() if days >= 0) != supported:
        raise ValueError("The pinned source and derived valid lag counts differ.")

    return {
        "dataset": release["dataset"],
        "probability_profiles": reference(probability_path),
        "transfers": {
            "candidate.experience": {
                "source": "resume-screening-200k",
                "profile": reference(screening_path),
                "fold": "train",
                "observation": "one source candidate record",
                "period": None,
                "source_field": "experience_years",
                "source_unit": field["unit"],
                "transfer_unit": "whole months",
                "rows": screening["rows"],
                "missing": field["missing"],
                "invalid_nonempty": field["invalid_nonempty"],
                "duplicate_complete_rows": screening["duplicate_rows"],
                "support_by_experience_band": support,
                "observed_outside_experience_bands": observed - sum(support.values()),
                "scope": "Synthetic experience distribution shape within declared bands. The undated source supplies no local occupation, company or applicant outcome estimates.",
            },
            "funnel.start_delay": {
                "source": "hrmd-recruitment",
                "profile": reference(path),
                "fold": "train",
                "observation": "one workbook row with both recorded dates, within a selected successful cohort",
                "fields": ["Hire Date", "Join Date"],
                "unit": "calendar days",
                "first_hire_date": min(hire).isoformat(),
                "last_join_date": max(join).isoformat(),
                "rows": profile["rows"],
                "missing_hire_dates": profile["rows"] - len(hire),
                "missing_join_dates": profile["rows"] - len(join),
                "reverse_date_pairs": sum(n for days, n in gaps.items() if days < 0),
                "duplicate_complete_rows": profile["duplicate_rows"],
                "usable_date_pairs": supported,
                "calendar_days_histogram": sorted(gaps.items()),
                "scope": "Shape of the recorded hire-to-join interval. The generator supplies its own time scale, and the selection has no complete stage, cost or local role denominator.",
            },
        },
        "retention": {
            "eligibility_audit": reference(SURVIVAL),
            "source_cutoffs": {
                item["source_id"]: item["verified_observation_cutoff"]
                for item in read_json(SURVIVAL)["external"]
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    report = json.loads(json.dumps(audit(), allow_nan=False))
    if options.check or OUTPUT.exists():
        if read_json(OUTPUT) != report:
            raise ValueError(
                "The published source transfer audit differs from the replay."
            )
    else:
        write_json(OUTPUT, report)
    print(
        f"Verified {len(report['transfers'])} source transfers into {report['dataset']}."
    )


if __name__ == "__main__":
    main()
