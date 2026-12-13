"""Check that the analytical schema, label rules and metric definitions agree."""

import json
from math import isclose
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa

from ml.data_generation.analytical_schema import SCHEMA_PATH, arrow_schema, load_schema
from ml.data_generation.engineering_profiles import ROLE_CONFIG, ROOT, read_yaml
from ml.data_generation.generator_evidence import load_evidence, resolve_settings
from ml.data_generation.source_inventory import sha256_file

LABELS = ROOT / "data/config/quality_labels_v1.yml"
METRICS = ROOT / "data/config/metric_definitions.yml"


def _validate_weights(weights, keys):
    if (
        set(weights) != set(keys)
        or any(not 0 <= value <= 1 for value in weights.values())
        or not isclose(sum(weights.values()), 1)
    ):
        raise ValueError("Model weights need each named component and must sum to one.")


def check_contract(labels_path: Path = LABELS):
    schema = load_schema()
    labels_path = labels_path.resolve()
    if not labels_path.is_relative_to(ROOT):
        raise ValueError("Quality-label config must be inside the repository.")
    labels = read_yaml(labels_path)
    metrics = read_yaml(METRICS)
    keys = [
        "population.partition",
        "match.components",
        "experiment.quality",
        "employment.performance",
        "employment.retention",
        "economics.duration",
        "economics.references",
    ]
    evidence = resolve_settings(load_evidence(), keys)
    if schema["partitions"] != list(evidence["population.partition"]):
        raise ValueError("The analytical partitions differ from the approved quotas.")
    checks = (("potential", "training_labels"), ("observed", "employment_outcomes"))
    for namespace, table in checks:
        declared = set(labels["target_names"][namespace])
        expected = {
            field
            for field in schema["tables"][table]["fields"]
            if field.startswith(namespace + "_")
            and field.rsplit("_", 1)[1] in labels["components"]
        }
        if declared != expected or {
            value.rsplit("_", 1)[1] for value in declared
        } != set(labels["components"]):
            raise ValueError(
                f"The {namespace} labels do not match the analytical columns."
            )

    quality = labels[f"quality_weights_{labels['version'].rsplit('_', 1)[-1]}"]
    _validate_weights(
        quality, ("performance", "retention_12m", "adaptation", "ramp_up_speed")
    )
    _validate_weights(
        metrics["match"]["defaults"], ("skill", "experience", "qualification", "text")
    )
    for weights in labels["sensitivity_weights"].values():
        _validate_weights(weights, quality)
    if (
        quality != evidence["experiment.quality"]
        or metrics["match"]["defaults"] != evidence["match.components"]
    ):
        raise ValueError(
            "The initial model weights changed relative to the reviewed settings."
        )
    p, retention = labels["components"]["P"], labels["components"]["R12"]
    if [p["window_start_day"], p["window_end_day"]] != evidence[
        "employment.performance"
    ]["window_days"] or retention["checkpoint_day"] != evidence["employment.retention"][
        "horizon_days"
    ]:
        raise ValueError(
            "The implementation windows differ from the reviewed settings."
        )
    efficiency = metrics["efficiency"]
    refs = evidence["economics.references"]
    if (
        efficiency["reference_min_n"] != refs["minimum_n"]
        or efficiency["reference_lookback_calendar_months"] != refs["lookback_months"]
        or efficiency["reference_backoff"] != refs["backoff"]
    ):
        raise ValueError("The efficiency baseline differs from the reviewed settings.")
    if metrics["reporting"]["time_endpoints"] != evidence["economics.duration"]:
        raise ValueError("The duration endpoints differ from the reviewed settings.")
    if labels["time_zone"] != metrics["calendar"]["synthetic_release_timezone"]:
        raise ValueError("Conflicting calendar definitions.")
    ZoneInfo(labels["time_zone"])

    kpis = labels["role_kpis"]
    if set(kpis) != set(read_yaml(ROLE_CONFIG)["families"]):
        raise ValueError(
            "Each generated role family needs its own approved KPI limits."
        )
    for role, limits in kpis.items():
        lower, upper, threshold = (
            limits[k] for k in ("lower_bound", "upper_bound", "attainment_threshold")
        )
        if (
            not 0 <= lower < threshold < upper <= 1
            or not 0 <= limits["d_min"] < limits["d_max"]
        ):
            raise ValueError(f"Invalid KPI limits for {role}.")
        if limits["direction"] not in {"increasing", "decreasing"}:
            raise ValueError(f"Invalid KPI direction for {role}.")

    if not pa.Codec.is_available(schema["format"]["compression"]):
        raise ValueError(
            "The locked environment cannot write the required Snappy codec."
        )
    counts = {name: len(arrow_schema(schema, name)) for name in schema["tables"]}
    fingerprints = {
        path.relative_to(ROOT).as_posix(): "sha256:" + sha256_file(path)
        for path in (SCHEMA_PATH, labels_path, METRICS)
    }
    return {
        "schema": schema["version"],
        "labels": labels["version"],
        "metrics": metrics["version"],
        "tables": counts,
        "config_sha256": fingerprints,
    }


if __name__ == "__main__":
    print(json.dumps(check_contract(), ensure_ascii=False, sort_keys=True))
