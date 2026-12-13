"""Check whether the available cohorts support time-to-event evaluation."""

import argparse
import json
from collections import Counter

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import read_yaml
from ml.data_generation.source_inventory import INVENTORY, ROOT
from ml.data_generation.source_splits import parse_date, select_inputs
from ml.evaluation.definitions import metric_definitions

SOURCE_POLICY = ROOT / "data/sources/profile_policy.yml"
SURVIVAL = ROOT / "reports/models/training/v1/survival-models.json"
OUTPUT = ROOT / "reports/evaluation/survival-support-v1.json"
SOURCES = (
    ("huebner-v13", "huebner", "filename", "HRDataset_v13.csv", "EmploymentStatus"),
    (
        "synthetic-employee-records",
        "employees",
        "member",
        "employee_data.csv",
        "EmployeeStatus",
    ),
    (
        "attrition-leadership",
        "attrition",
        "member",
        "hr analytics data - employees attrition and leadership impact.csv",
        "EmploymentStatus",
    ),
)
EXIT_STATES = {"terminated", "terminated for cause", "voluntarily terminated"}


def source_support(spec, artifacts: list[dict], policies: dict) -> dict:
    identifier, profile, selector, name, status_field = spec
    (table,) = select_inputs(
        {"id": profile, "source_id": identifier, selector: name}, artifacts
    )
    policy = policies[profile]
    start_field, end_field = policy["durations"]["observed_employment_days"]
    end_formats = [policy["dates"][end_field]]
    if profile == "huebner":
        end_formats.append("%m/%d/%y")
    counts = Counter()
    states = Counter()
    for row in table.read(ROOT):
        counts["rows"] += 1
        start = parse_date(row[start_field], policy["dates"][start_field])
        end = next(
            (
                parsed
                for pattern in end_formats
                if (parsed := parse_date(row[end_field], pattern)) is not None
            ),
            None,
        )
        state = row[status_field].strip().casefold()
        states[state] += 1
        if state in EXIT_STATES:
            counts["exit_status_rows"] += 1
            counts["valid_dated_exit_status_rows"] += bool(
                start and end and end >= start
            )
        elif end is not None:
            counts["exit_date_without_exit_status"] += 1
        elif start and state in {"active", "on leave", "leave of absence"}:
            counts["working_without_documented_censoring_date"] += 1
        counts["date_pairs_out_of_order"] += bool(start and end and end < start)
        counts["unparsed_nonblank_exit_dates"] += bool(
            end is None
            and row[end_field].strip().casefold() not in {"", "not provided"}
        )
    if counts["rows"] != table.table["rows"]:
        raise ValueError(f"Source row count differs for {identifier}.")
    return {
        "source_id": identifier,
        "table": table.evidence(),
        "role": "external dated status diagnostic",
        "available_fields": [start_field, end_field, status_field],
        "exit_date_formats": end_formats,
        "counts": dict(counts),
        "source_statuses": dict(states),
        "verified_observation_cutoff": None,
        "censored_n": None,
        "concordance_index": None,
        "time_dependent_brier": [],
        "reason": "A reliable end of observation is unavailable for records without observed exits.",
    }


def audit() -> dict:
    synthetic = json.loads(SURVIVAL.read_text(encoding="utf-8"))
    observed = metric_definitions()["model_assessment"]["survival"]
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    policies = read_yaml(SOURCE_POLICY)["tables"]
    return {
        "minimum_exit_events": observed["minimum_events"],
        "minimum_censored_observations": observed["minimum_censored"],
        "synthetic": {
            "dataset": "synthetic-v1",
            "fold": "validation_select",
            "report_sha256": digest(SURVIVAL),
            "dataset_manifest_sha256": synthetic["release_sha256"],
            "horizons_days": synthetic["horizons_days"],
            "checkpoints": {
                stage: row["metrics"] for stage, row in synthetic["results"].items()
            },
        },
        "external": [
            source_support(spec, inventory["artifacts"], policies) for spec in SOURCES
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = audit()
    if args.check or OUTPUT.exists():
        if json.loads(OUTPUT.read_text(encoding="utf-8")) != report:
            raise ValueError(
                "Published survival eligibility differs from the verified source tables."
            )
    else:
        write_json(OUTPUT, report)
    print(
        f"Verified survival support in {len(report['external'])} external tables and all synthetic checkpoints."
    )


if __name__ == "__main__":
    main()
