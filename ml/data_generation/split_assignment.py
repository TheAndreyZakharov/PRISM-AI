"""Deterministic group and chronological partitions for source diagnostics."""

import hashlib
import json
import math
import random
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any

EXCLUDED = "excluded_overlap"


def normalized(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(part for item in value if (part := normalized(item)))
    if value is None:
        return ""
    text = " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())
    return "" if text in {"nan", "none", "null", "[]", "n/a", "<na>"} else text


class Groups:
    def __init__(self, rules: list[dict[str, Any]]) -> None:
        self.rules = rules
        self.parent: list[int] = []
        self.size: list[int] = []
        self.owners: dict[tuple[str, bytes], int] = {}
        self.key_counts: Counter[str] = Counter()

    def root(self, row: int) -> int:
        while self.parent[row] != row:
            self.parent[row] = self.parent[self.parent[row]]
            row = self.parent[row]
        return row

    def connect(self, first: int, second: int) -> None:
        first, second = self.root(first), self.root(second)
        if first == second:
            return
        if self.size[first] < self.size[second]:
            first, second = second, first
        self.parent[second] = first
        self.size[first] += self.size[second]

    def observe(self, row: Mapping[str, Any]) -> None:
        index = len(self.parent)
        self.parent.append(index)
        self.size.append(1)
        for rule in self.rules:
            fields = rule["fields"]
            values = [normalized(row[field]) for field in fields]
            if sum(bool(value) for value in values) < rule.get(
                "min_present", len(fields)
            ):
                continue
            digest = hashlib.blake2b(
                json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode(),
                digest_size=16,
            ).digest()
            self.key_counts[rule["name"]] += 1
            other = self.owners.setdefault((rule["name"], digest), index)
            self.connect(index, other)

    def stable_ids(self) -> list[int]:
        canonical: dict[int, int] = {}
        return [
            canonical.setdefault(self.root(index), index + 1)
            for index in range(len(self.parent))
        ]


def group_indexes(groups: Sequence[int]) -> dict[int, list[int]]:
    positions: dict[int, list[int]] = defaultdict(list)
    for index, group in enumerate(groups):
        positions[group].append(index)
    return positions


def assign_groups(
    groups: dict[int, list[int]],
    labels: Sequence[str | None],
    fractions: dict[str, float],
    seed: int,
) -> dict[int, str]:
    """Minimize the change in normalized size and class count error."""
    if (
        not fractions
        or any(value <= 0 for value in fractions.values())
        or not math.isclose(sum(fractions.values()), 1)
    ):
        raise ValueError("Split fractions must be positive and sum to 1.")
    total_size = sum(map(len, groups.values()))
    overall = Counter(
        labels[index]
        for group in groups.values()
        for index in group
        if labels[index] is not None
    )
    names = list(fractions)
    counts = {name: Counter() for name in names}
    sizes = dict.fromkeys(names, 0)
    order = sorted(groups)
    random.Random(seed).shuffle(order)
    order.sort(key=lambda group: len(groups[group]), reverse=True)
    assignments = {}
    scale = 1 / max(len(overall), 1)

    def delta(before: int, step: int, target: float) -> float:
        return (2 * (before - target) * step + step * step) / max(target, 1.0)

    for group in order:
        indices = groups[group]
        histogram = Counter(labels[i] for i in indices if labels[i] is not None)

        def cost(name: str) -> float:
            weight = fractions[name]
            size_change = delta(sizes[name], len(indices), total_size * weight)
            balance_change = sum(
                delta(counts[name][cls], amount, overall[cls] * weight)
                for cls, amount in histogram.items()
            )
            return size_change + scale * balance_change

        picked = min(names, key=cost)
        assignments[group] = picked
        sizes[picked] += len(indices)
        counts[picked].update(histogram)
    return assignments


def assign_published(
    groups: Sequence[int], publisher_folds: Sequence[str], seed: int
) -> list[str]:
    """Keep published test intact. Clear development overlap by precedence."""
    priority = {"train": 0, "validation": 1, "test": 2}
    group_positions = group_indexes(groups)
    assignments = [EXCLUDED] * len(groups)
    development = {}
    train_groups = {}
    for group, indices in group_positions.items():
        chosen = max((publisher_folds[i] for i in indices), key=priority.__getitem__)
        matching = [i for i in indices if publisher_folds[i] == chosen]
        if chosen == "validation":
            development[group] = matching
        else:
            for index in matching:
                assignments[index] = chosen
            if chosen == "train":
                train_groups[group] = matching
    if len(development) < 2:
        eligible = train_groups | development
        fallback = assign_groups(
            eligible,
            [None] * len(groups),
            {"train": 0.70, "validation_select": 0.15, "validation_calibration": 0.15},
            seed,
        )
        for group, members in eligible.items():
            for index in members:
                assignments[index] = fallback[group]
        return assignments
    chosen_dev = assign_groups(
        development,
        [None] * len(groups),
        {"validation_select": 0.5, "validation_calibration": 0.5},
        seed,
    )
    for group, members in development.items():
        for index in members:
            assignments[index] = chosen_dev[group]
    return assignments


def count_active_overlaps(groups: Iterable[int], assignments: Iterable[str]) -> int:
    by_group: dict[int, set[str]] = defaultdict(set)
    for group, split in zip(groups, assignments, strict=True):
        if split != EXCLUDED:
            by_group[group].add(split)
    return sum(len(splits) > 1 for splits in by_group.values())


def temporal_split(
    dates: Sequence[date | None],
    groups: Sequence[int],
    splits: Sequence[str],
    fraction: float,
) -> tuple[list[str], date | None, str]:
    if not 0 < fraction < 1:
        raise ValueError("Temporal holdout fraction must be between 0 and 1.")
    eligible = [
        (day, index)
        for index, (day, split) in enumerate(zip(dates, splits, strict=True))
        if day is not None and split not in {"test", EXCLUDED}
    ]
    diagnostics = [
        "outside_development" if split in {"test", EXCLUDED} else "missing_date"
        for split in splits
    ]
    if len({day for day, _ in eligible}) < 2:
        for _, index in eligible:
            diagnostics[index] = "insufficient_time_groups"
        return diagnostics, None, "insufficient_time_groups"
    eligible.sort()
    boundary = eligible[-math.ceil(len(eligible) * fraction)][0]
    later_groups = {groups[i] for day, i in eligible if day >= boundary}
    for day, i in eligible:
        if day >= boundary:
            diagnostics[i] = "validation"
        elif groups[i] in later_groups:
            diagnostics[i] = "excluded_repeat"
        else:
            diagnostics[i] = "train"
    return (
        diagnostics,
        boundary,
        "ready" if "train" in diagnostics else "no_disjoint_history",
    )
