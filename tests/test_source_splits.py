from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from ml.data_generation.source_inventory import sha256_file
from ml.data_generation.source_splits import TableInput, freeze_table
from ml.data_generation.split_assignment import (
    EXCLUDED,
    Groups,
    assign_groups,
    assign_published,
    count_active_overlaps,
    group_indexes,
    temporal_split,
)


def test_transitive_candidate_and_vacancy_groups_stay_together() -> None:
    grouping = Groups(
        [
            {"name": "candidate", "fields": ["candidate"]},
            {"name": "vacancy", "fields": ["vacancy"]},
        ]
    )
    for candidate, vacancy in [
        ("C1", "role a"),
        (" c1 ", "role b"),
        ("c2", "Role B"),
        ("", ""),
        ("none", " "),
    ]:
        grouping.observe({"candidate": candidate, "vacancy": vacancy})

    groups = grouping.stable_ids()
    assert groups == [1, 1, 1, 4, 5]
    partitions = {"train": 0.5, "test": 0.5}
    args = (group_indexes(groups), [None] * len(groups), partitions, 7)
    first = assign_groups(*args)
    assert assign_groups(*args) == first
    assert count_active_overlaps(groups, (first[g] for g in groups)) == 0


def test_published_test_is_untouched_and_clean_development_is_repartitioned() -> None:
    groups = [1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 1, 1]
    folds = ["train", "validation"] + ["train"] * 14 + ["test", "test"]
    membership = assign_published(groups, folds, 11)
    assert membership[:2] == [EXCLUDED, EXCLUDED]
    assert membership[-2:] == ["test", "test"]
    assert set(membership[2:-2]) == {
        "train",
        "validation_select",
        "validation_calibration",
    }
    assert count_active_overlaps(groups, membership) == 0


def test_published_dev_is_kept_when_it_has_enough_disjoint_groups() -> None:
    groups = [1, 2, 3, 4, 5, 6, 2]
    folds = ["train", "train", "validation", "validation", "validation", "test", "test"]
    membership = assign_published(groups, folds, 14)
    assert membership[:2] == ["train", EXCLUDED]
    assert set(membership[2:5]) == {"validation_select", "validation_calibration"}
    assert membership[5:] == ["test", "test"]


def test_temporal_split_keeps_day_ties_and_excludes_repeated_groups() -> None:
    days = [date(2026, 11, day) for day in [1, 1, 2, 3, 3, 4]]
    membership, boundary, status = temporal_split(
        days, [1, 2, 3, 1, 5, 6], ["train"] * 5 + ["test"], 0.2
    )
    assert status == "ready"
    assert boundary == date(2026, 11, 3)
    assert membership == [
        "excluded_repeat",
        "train",
        "train",
        "validation",
        "validation",
        "outside_development",
    ]


def test_split_manifest_counts_and_checksum_gate(tmp_path: Path) -> None:
    name = "downloads/source/v1/people.csv"
    data = tmp_path / name
    data.parent.mkdir(parents=True)
    data.write_text(
        "id,decision\n" + "".join(f"private{i},{i % 2}\n" for i in range(20))
    )
    artifact = {
        "file": name,
        "version": "v1",
        "media": "csv",
        "sha256": f"sha256:{sha256_file(data)}",
    }
    source = TableInput(
        "source", artifact, {"rows": 20, "encoding": "utf-8", "delimiter": ","}
    )
    table = {
        "id": "people",
        "source_id": "source",
        "groups": [{"name": "person", "fields": ["id"]}],
        "stratify": "decision",
        "limitation": "Synthetic test fixture.",
    }
    policy = {
        "seed": 2,
        "release": "v1",
        "fractions": {
            "train": 0.4,
            "validation_select": 0.2,
            "validation_calibration": 0.2,
            "test": 0.2,
        },
    }
    first = freeze_table(table, [source], policy, tmp_path, {}, check=False)
    assert first["status"] == "ready"
    assert Counter(first["counts"]) == Counter(
        {"train": 8, "validation_select": 4, "validation_calibration": 4, "test": 4}
    )
    assert "private" not in (tmp_path / first["membership_path"]).read_text()
    assert freeze_table(table, [source], policy, tmp_path, {}, check=True) == first
    data.write_text("id,decision\naltered,1\n")
    with pytest.raises(ValueError, match="Input checksum changed"):
        freeze_table(table, [source], policy, tmp_path, {}, check=True)
