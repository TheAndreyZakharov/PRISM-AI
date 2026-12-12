from datetime import datetime, timedelta

import pytest

pytest.importorskip("pyarrow")

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from ml.data_generation.build_dataset import build, check  # noqa: E402
from ml.data_generation.generator_evidence import digest, write_json  # noqa: E402
from ml.data_generation.synthetic_population import load_generator  # noqa: E402
from ml.data_generation.synthetic_validation import (  # noqa: E402
    audit_fairness,
    audit_partition,
)


@pytest.fixture(scope="module")
def acceptance(tmp_path_factory):
    destination = tmp_path_factory.mktemp("synthetic") / "acceptance"
    manifest = build(load_generator(), "acceptance", destination)
    return destination, manifest


def test_acceptance_timeline_and_partition_membership(acceptance):
    destination, manifest = acceptance
    assert check(destination) == manifest
    partitions = {
        "train": 1680,
        "validation_select": 180,
        "validation_calibration": 180,
        "test": 360,
    }
    for split, count in partitions.items():
        evidence = manifest["checks"][split]
        assert evidence["unique_applications"] == count
        terminal = evidence["terminal_states"]
        assert sum(terminal.values()) == count
        assert terminal["application_rejected"] and terminal["in_progress"]
        assert 0 < evidence["observed_labels"]["Q"] < terminal["employment_started"]
        assert len(evidence["scenario_counts"]) == 7
    assert manifest["checks"]["fairness"]["pairs"] == 60
    assert manifest["checks"]["fairness"]["variants"] == 120


def test_check_rejects_reassigned_vacancy_even_with_updated_hash(acceptance, tmp_path):
    destination, manifest = acceptance
    split = "validation_select"
    replacement = tmp_path / "modified"
    for files in manifest["files"].values():
        for entry in files.values():
            target = replacement / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.hardlink_to(destination / entry["path"])
    entry = manifest["files"][split]["vacancies"]
    target = replacement / entry["path"]
    table = pq.read_table(target)
    roles = table["role_profile_id"].to_pylist()
    roles[0] = next(role for role in roles if role != roles[0])
    table = table.set_column(
        table.schema.get_field_index("role_profile_id"),
        table.schema.field("role_profile_id"),
        pa.array(roles),
    )
    modified = target.with_name("modified.parquet")
    pq.write_table(table, modified)
    modified.replace(target)
    updated = {
        **manifest,
        "files": {
            **manifest["files"],
            split: {
                **manifest["files"][split],
                "vacancies": {**entry, "sha256": digest(target)},
            },
        },
    }
    write_json(replacement / "manifest.json", updated)
    with pytest.raises(ValueError, match="Vacancy membership differs"):
        check(replacement)


def test_audit_rejects_future_evidence_and_professional_pair_changes(acceptance):
    destination, manifest = acceptance
    split = "validation_select"
    rows = {
        name: pq.read_table(destination / entry["path"]).to_pylist()
        for name, entry in manifest["files"][split].items()
    }
    cutoff = datetime.fromisoformat(manifest["operation_as_of"])
    event = next(
        event
        for event in rows["application_events"]
        if event["sequence"] == 2 and event["available_at"] < cutoff
    )
    first = next(
        fact
        for fact in rows["application_events"]
        if fact["application_id"] == event["application_id"] and fact["sequence"] == 1
    )
    first["available_at"] = event["occurred_at"] + timedelta(microseconds=1)
    with pytest.raises(ValueError, match="transition precedes its evidence"):
        audit_partition(rows, cutoff)

    audit = pq.read_table(destination / "fairness_pairs.parquet").to_pylist()
    audit[0]["controlled_text"] = (
        "Другой профессиональный опыт\n" + audit[0]["controlled_text"]
    )
    with pytest.raises(ValueError, match="matching professional facts"):
        audit_fairness(audit, 60)
