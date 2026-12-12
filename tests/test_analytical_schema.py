from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

pytest.importorskip("pyarrow")

import pyarrow.parquet as pq  # noqa: E402

from ml.data_generation.analytical_contract import check_contract  # noqa: E402
from ml.data_generation.analytical_schema import (  # noqa: E402
    from_records,
    load_schema,
    validate_release,
)


def key(name):
    return str(uuid5(NAMESPACE_URL, f"prism-ai.example/{name}"))


def release_inputs():
    moment = datetime(2026, 1, 1, 6, tzinfo=UTC)
    candidate, first, second = map(key, ("candidate", "vacancy1", "vacancy2"))
    app1, app2 = map(key, ("application1", "application2"))
    cv = key("resume")
    train = {"partition": "train"}
    vacancy = dict(
        train,
        available_at=moment,
        opened_at=moment,
        role_profile_id="select-pumps-a",
        role_family="equipment_selection",
        role_track="pumps",
        seniority="associate",
        region="Санкт-Петербург",
        title="Инженер по подбору",
        headcount=1,
    )
    application = dict(
        train,
        candidate_id=candidate,
        applied_at=moment,
        available_at=moment,
        channel="inbound",
    )
    confirmed_app = dict(
        train,
        application_id=app1,
        start_at=moment + timedelta(days=7),
        start_available_at=moment + timedelta(days=8),
    )
    observed = dict(
        confirmed_app,
        as_of=moment + timedelta(days=500),
        observed_P=0.0,
        observed_R12=False,
        observed_A=True,
        observed_V=0.3,
        observed_Q=0.23,
    )
    potential = dict(
        train,
        as_of=moment + timedelta(days=500),
        generator_scenario="typical",
        latent_fit=0.2,
        potential_P=0.1,
        potential_R12=False,
        potential_A=True,
        potential_V=0.3,
        potential_Q=0.27,
        potential_exit_days=130,
    )
    result = {name: [] for name in load_schema()["tables"]}
    result.update(
        candidates=[
            dict(
                train,
                candidate_id=candidate,
                available_at=moment,
                role_family="equipment_selection",
                seniority="associate",
                region="Санкт-Петербург",
                total_experience_months=4,
                relevant_experience_months=0,
                qualification_codes=["pump_selection"],
            )
        ],
        vacancies=[dict(vacancy, vacancy_id=id_) for id_ in (first, second)],
        applications=[
            dict(application, application_id=id_, vacancy_id=v)
            for id_, v in ((app1, first), (app2, second))
        ],
        documents=[
            dict(
                train,
                document_id=cv,
                candidate_id=candidate,
                version=1,
                available_at=moment,
                document_type="resume",
                language="ru",
                text="Учебный пример",
                text_state="present",
            )
        ],
        application_events=[
            dict(
                train,
                event_id=key("assessment"),
                application_id=app1,
                sequence=1,
                event_type="assessment_skipped",
                stage="assessment",
                occurred_at=moment,
                available_at=moment,
                result="skipped",
                score_state="not_applicable",
            )
        ],
        match_snapshots=[
            dict(
                train,
                snapshot_id=key("match"),
                application_id=app1,
                candidate_document_id=cv,
                requirement_version=1,
                cutoff_at=moment,
                available_at=moment,
                skill_score=0.0,
                mandatory_evidence="mismatch",
            )
        ],
        training_labels=[
            dict(potential, application_id=app1, hire_decision=True),
            dict(potential, application_id=app2, hire_decision=False),
        ],
        employment_outcomes=[
            observed,
            dict(train, application_id=app2, as_of=moment + timedelta(days=500)),
        ],
    )
    return result


def as_tables(inputs):
    spec = load_schema()
    return spec, {name: from_records(spec, name, rows) for name, rows in inputs.items()}


def test_snappy_round_trip_preserves_roles_nulls_and_shared_candidate(tmp_path: Path):
    contract = check_contract()
    source = release_inputs()
    spec, tables = as_tables(source)
    validate_release(spec, tables)
    reloaded = {}
    assert len(tables) == len(contract["tables"]) == 12
    for name, table in tables.items():
        destination = tmp_path / f"{name}.parquet"
        pq.write_table(table, destination, compression=spec["format"]["compression"])
        reloaded[name] = pq.read_table(destination)
        assert table.equals(reloaded[name], check_metadata=True)
        meta = pq.read_metadata(destination)
        if meta.num_row_groups:
            assert meta.row_group(0).column(0).compression == "SNAPPY"
    validate_release(spec, reloaded)
    assert (
        reloaded["applications"]["candidate_id"].to_pylist() == [key("candidate")] * 2
    )
    assert reloaded["employment_outcomes"]["observed_P"].to_pylist() == [0.0, None]
    assert reloaded["employment_outcomes"]["observed_R12"].to_pylist() == [False, None]
    assert reloaded["training_labels"].schema.metadata[b"visibility"] == b"labels_only"
    assert reloaded["application_events"]["score_state"].to_pylist() == [
        "not_applicable"
    ]


def test_release_rejects_split_leakage_and_observation_without_a_start():
    inputs = release_inputs()
    inputs["vacancies"][1]["partition"] = "test"
    spec, tables = as_tables(inputs)
    with pytest.raises(
        ValueError, match="cross-partition reference applications.vacancy_id"
    ):
        validate_release(spec, tables)

    inputs = release_inputs()
    inputs["employment_outcomes"][1]["observed_P"] = 0.7
    spec, tables = as_tables(inputs)
    with pytest.raises(ValueError, match="without a start"):
        validate_release(spec, tables)

    inputs = release_inputs()
    inputs["documents"][0]["available_at"] += timedelta(days=1)
    spec, tables = as_tables(inputs)
    with pytest.raises(ValueError, match="confirmed after its cutoff"):
        validate_release(spec, tables)


def test_explicit_timezones_and_finite_fraction_bounds_are_required():
    inputs = release_inputs()
    inputs["applications"][0]["available_at"] = datetime(2026, 1, 1)
    with pytest.raises(ValueError, match="explicit timezone"):
        as_tables(inputs)
    inputs = release_inputs()
    inputs["match_snapshots"][0]["skill_score"] = float("nan")
    with pytest.raises(ValueError, match="Nonfinite value"):
        as_tables(inputs)
