from dataclasses import replace

import pytest

pytest.importorskip("pyarrow")

from ml.data_generation.synthetic_population import (  # noqa: E402
    apportion,
    draw_experience,
    freeze_population,
    load_generator,
    seeded,
    verify_population,
)


def test_population_repeats_and_uses_only_development_profiles():
    config = load_generator()
    population = freeze_population(config, "acceptance")
    first = verify_population(config, population)
    second = verify_population(config, freeze_population(config, "acceptance"))
    assert first == second
    assert [row["counts"]["applications"] for row in first["partitions"].values()] == [
        1680,
        180,
        180,
        360,
    ]
    assert (
        sum(row["counts"]["candidates"] for row in first["partitions"].values()) == 900
    )
    assert (
        sum(row["counts"]["vacancies"] for row in first["partitions"].values()) == 360
    )
    assert first["fairness"]["pairs"] == 60
    for split in population.splits:
        assert all(
            member.profile.partition == "development"
            for member in (*split.candidates, *split.vacancies)
        )
        assert sum(
            first["partitions"][split.name]["applications_by_family"].values()
        ) == len(split.assignments)


def test_population_validator_rejects_cross_split_links():
    config = load_generator()
    population = freeze_population(config, "acceptance")
    train, distinct, *others = population.splits
    invalid = replace(
        train.assignments[0], candidate_id=distinct.candidates[0].identity
    )
    output = replace(
        population,
        splits=(
            replace(train, assignments=(invalid, *train.assignments[1:])),
            distinct,
            *others,
        ),
    )
    with pytest.raises(ValueError, match="crosses an entity partition"):
        verify_population(config, output)


def test_release_apportionment_and_frozen_experience_support():
    config = load_generator()
    assert apportion(75_000, config.split_weights) == {
        "train": 52_500,
        "validation_select": 5625,
        "validation_calibration": 5625,
        "test": 11_250,
    }
    assert apportion(30_000, config.split_weights) == {
        "train": 21_000,
        "validation_select": 2250,
        "validation_calibration": 2250,
        "test": 4500,
    }
    role = next(r for r in config.active_profiles if r.level == "senior")
    draw = draw_experience(
        config, role, seeded(config, "acceptance", "experience-test")
    )
    assert (
        60 <= draw.months <= 144
        and draw.support == 4951
        and draw.basis == "screening_train_seniority_band"
    )
    sparse = replace(
        config, experience={"bands": {"senior": {"histogram": [[90, 10]]}}}
    )
    draw = draw_experience(
        sparse, role, seeded(config, "acceptance", "experience-test")
    )
    assert (
        60 <= draw.months <= 144
        and draw.support == 10
        and draw.basis == "scenario_band_backoff"
    )
