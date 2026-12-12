"""Typed schema and structural validation for the synthetic recruitment release."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from ml.data_generation.engineering_profiles import ROOT, read_yaml

SCHEMA_PATH = ROOT / "data/config/analytical_schema_v1.yml"
TYPES = {
    "id": pa.string(),
    "string": pa.string(),
    "partition": pa.string(),
    "currency": pa.string(),
    "seniority": pa.string(),
    "stage": pa.string(),
    "strings": pa.list_(pa.field("element", pa.string(), nullable=False)),
    "int16": pa.int16(),
    "int32": pa.int32(),
    "int64": pa.int64(),
    "bool": pa.bool_(),
    "float64": pa.float64(),
    "score": pa.float64(),
    "timestamp": pa.timestamp("us", tz="UTC"),
    "date": pa.date32(),
}
UUID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[45][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


def load_schema(path: Path = SCHEMA_PATH) -> dict[str, Any]:
    spec = read_yaml(path)
    tables = spec["tables"]
    declared_roles = set(spec["column_roles"])
    stages = spec["event_stages"]
    if set(stages) != set(spec["dictionaries"]["event_types"]) or set(
        stages.values()
    ) - set(spec["dictionaries"]["stage"]):
        raise ValueError("Every event needs a declared workflow stage.")
    for checkpoint in spec["stage_checkpoints"].values():
        if (
            checkpoint["event"] not in stages
            or checkpoint["max_stage_role"] not in declared_roles
        ):
            raise ValueError("A feature checkpoint refers to an unknown event or role.")
    for name, table in tables.items():
        fields = table["fields"]
        for field, config in fields.items():
            if config["type"] not in TYPES or config["role"] not in declared_roles:
                raise ValueError(f"Invalid type or role for {name}.{field}.")
            if "enum" in config and config["enum"] not in spec["dictionaries"]:
                raise ValueError(f"Unknown dictionary for {name}.{field}.")
        pk = table["primary_key"]
        if not pk or any(fields[k].get("nullable", False) for k in pk):
            raise ValueError(f"Primary key is empty or nullable for {name}.")
        for ref in table.get("references", ()):
            parent = tables[ref["table"]]
            if (
                parent["primary_key"] != [ref["key"]]
                or fields[ref["field"]]["type"] != parent["fields"][ref["key"]]["type"]
            ):
                raise ValueError(f"Incompatible reference for {name}.{ref['field']}.")
        for before, after in table.get("ordered_fields", ()):
            if fields[before]["type"] != fields[after]["type"]:
                raise ValueError(
                    f"Incompatible comparison in {name}: {before}, {after}."
                )
        if table["visibility"] != "audit_only" and "partition" not in fields:
            raise ValueError(f"Missing split boundary for {name}.")
        if table["visibility"] == "model_source" and any(
            f["role"] in {"restricted_label", "audit_only"} for f in fields.values()
        ):
            raise ValueError(f"Restricted data are present in feature source {name}.")
    return spec


def arrow_schema(spec: Mapping[str, Any], table_name: str) -> pa.Schema:
    table = spec["tables"][table_name]
    return pa.schema(
        [
            pa.field(
                name,
                TYPES[field["type"]],
                nullable=field.get("nullable", False),
                metadata={"role": field["role"]},
            )
            for name, field in table["fields"].items()
        ],
        metadata={
            "schema_version": spec["version"],
            "table": table_name,
            "visibility": table["visibility"],
        },
    )


def from_records(spec, table_name: str, rows: Iterable[dict[str, Any]]) -> pa.Table:
    schema = arrow_schema(spec, table_name)
    fields = set(schema.names)
    timestamp_names = [
        field.name for field in schema if pa.types.is_timestamp(field.type)
    ]
    records = list(rows)
    for row in records:
        if unknown := row.keys() - fields:
            raise ValueError(f"Unknown {table_name} fields: {sorted(unknown)}.")
        for name in timestamp_names:
            value = row.get(name)
            if value is not None and (
                not isinstance(value, datetime) or value.utcoffset() is None
            ):
                raise ValueError(
                    f"Expected an explicit timezone for {table_name}.{name}."
                )
    table = pa.Table.from_pylist(records, schema=schema)
    validate_table(spec, table_name, table)
    return table


def _any_true(values) -> bool:
    return pc.any(values).as_py() is True


def _key_values(table, fields):
    return zip(*(table[field].to_pylist() for field in fields), strict=True)


def _allowed_values(spec, column):
    if column["type"] == "partition":
        return spec["partitions"]
    if column["type"] in {"stage", "seniority"}:
        return spec["dictionaries"][column["type"]]
    if column.get("enum"):
        return spec["dictionaries"][column["enum"]]
    return column.get("values")


def validate_table(spec, table_name: str, table: pa.Table) -> None:
    definition = spec["tables"][table_name]
    if not table.schema.equals(arrow_schema(spec, table_name), check_metadata=True):
        raise ValueError(f"Unexpected schema for {table_name}.")
    table.validate(full=True)
    for name, column in definition["fields"].items():
        values = table[name]
        location = f"{table_name}.{name}"
        if values.null_count and not column.get("nullable"):
            raise ValueError(f"Unexpected null in {location}.")
        if allowed := _allowed_values(spec, column):
            accepted = pc.is_in(values, value_set=pa.array(allowed), skip_nulls=True)
            if _any_true(pc.and_(pc.is_valid(values), pc.invert(accepted))):
                raise ValueError(f"Unknown category in {location}.")
        pattern = {"id": UUID, "currency": "^[A-Z]{3}$"}.get(column["type"])
        if pattern and _any_true(pc.invert(pc.match_substring_regex(values, pattern))):
            raise ValueError(f"Malformed value in {location}.")
        if pa.types.is_floating(values.type) and _any_true(
            pc.invert(pc.is_finite(values))
        ):
            raise ValueError(f"Nonfinite value in {location}.")
        lo, hi = (
            (0, 1)
            if column["type"] == "score"
            else (column.get("min"), column.get("max"))
        )
        for bound, comparison in (
            (lo, pc.less),
            (hi, pc.greater),
            (column.get("min_exclusive"), pc.less_equal),
        ):
            if bound is not None and _any_true(comparison(values, bound)):
                raise ValueError(f"Out-of-range value in {location}.")
    for key in [definition["primary_key"], *definition.get("unique", ())]:
        seen = set()
        for values in _key_values(table, key):
            if None not in values:
                if values in seen:
                    raise ValueError(f"Duplicate key {key} in {table_name}.")
                seen.add(values)
    for before, after in definition.get("ordered_fields", ()):
        if _any_true(pc.greater(table[before], table[after])):
            raise ValueError(f"Expected {before} <= {after} in {table_name}.")
    for fields in definition.get("one_of", ()):
        if any(
            sum(value is not None for value in row) != 1
            for row in _key_values(table, fields)
        ):
            raise ValueError(f"Exactly one owner is required in {table_name}.")


def validate_release(spec, tables: Mapping[str, pa.Table]) -> None:
    if tables.keys() != spec["tables"].keys():
        raise ValueError("The analytical release does not contain the declared tables.")
    for name, table in tables.items():
        validate_table(spec, name, table)
    indexes = {}
    for name, definition in spec["tables"].items():
        table = tables[name]
        for ref in definition.get("references", ()):
            target = ref["table"]
            if target not in indexes:
                indexes[target] = dict(
                    _key_values(tables[target], (ref["key"], "partition"))
                )
            for identity, partition in _key_values(table, (ref["field"], "partition")):
                if identity is not None and indexes[target].get(identity) != partition:
                    raise ValueError(
                        f"Missing or cross-partition reference {name}.{ref['field']}."
                    )
    application_ids = set(tables["applications"]["application_id"].to_pylist())
    for name in ("training_labels", "employment_outcomes"):
        if set(tables[name]["application_id"].to_pylist()) != application_ids:
            raise ValueError(f"Missing application coverage in {name}.")

    applications = {
        identity: (candidate, vacancy)
        for identity, candidate, vacancy in _key_values(
            tables["applications"], ("application_id", "candidate_id", "vacancy_id")
        )
    }
    documents = {
        identity: (candidate, vacancy, available)
        for identity, candidate, vacancy, available in _key_values(
            tables["documents"],
            ("document_id", "candidate_id", "vacancy_id", "available_at"),
        )
    }
    for application, resume, description, cutoff in _key_values(
        tables["match_snapshots"],
        ("application_id", "candidate_document_id", "vacancy_document_id", "cutoff_at"),
    ):
        owners = applications[application]
        for identity, expected in (
            (resume, (owners[0], None)),
            (description, (None, owners[1])),
        ):
            if identity is not None:
                candidate, vacancy, available = documents[identity]
                if (candidate, vacancy) != expected:
                    raise ValueError(
                        "A match snapshot refers to a different applicant's or role's document."
                    )
                if available > cutoff:
                    raise ValueError(
                        "A match snapshot uses a document confirmed after its cutoff."
                    )

    for vacancy, application in _key_values(
        tables["vacancy_cost_events"], ("vacancy_id", "application_id")
    ):
        if application and applications[application][1] != vacancy:
            raise ValueError("A cost's application belongs to another vacancy.")

    offers = dict(_key_values(tables["offers"], ("offer_id", "application_id")))
    for application, offer in _key_values(
        tables["employment_outcomes"], ("application_id", "accepted_offer_id")
    ):
        if offer and offers[offer] != application:
            raise ValueError(
                "Employment outcome refers to another application's offer."
            )

    stages = spec["event_stages"]
    for event, stage, state, score in _key_values(
        tables["application_events"], ("event_type", "stage", "score_state", "score")
    ):
        if stages[event] != stage or ((score is not None) != (state == "observed")):
            raise ValueError("An event has inconsistent stage or score availability.")
        if score is not None and event not in {"assessment_result", "interview_result"}:
            raise ValueError("An operation without a completed stage exposes a score.")

    observations = tables["employment_outcomes"]
    for start, *scores, quality in _key_values(
        observations,
        (
            "start_at",
            "observed_P",
            "observed_R12",
            "observed_A",
            "observed_V",
            "observed_Q",
        ),
    ):
        if start is None and any(value is not None for value in [*scores, quality]):
            raise ValueError(
                "An application without a start exposes a measured employment outcome."
            )
        if (quality is not None) != all(value is not None for value in scores):
            raise ValueError("Observed quality requires all four measured components.")
