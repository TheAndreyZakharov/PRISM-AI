"""Versioned definitions shared by experiments and local recruitment calculations."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

CONFIG = Path(__file__).resolve().parents[2] / "data/config"


@cache
def metric_definitions():
    return yaml.safe_load(
        (CONFIG / "metric_definitions.yml").read_text(encoding="utf-8")
    )


@cache
def quality_definitions(path: str | Path | None = None):
    config_path = Path(path) if path is not None else CONFIG / "quality_labels_v1.yml"
    return yaml.safe_load(
        config_path.read_text(encoding="utf-8")
    )


def utc(instant: datetime) -> datetime:
    if instant.utcoffset() is None:
        raise ValueError("A time zone is required for an event or cutoff.")
    return instant.astimezone(UTC)


def local_date(instant: datetime, zone: ZoneInfo) -> date:
    return utc(instant).astimezone(zone).date()


def add_months(day: date, months: int) -> date:
    year, month0 = divmod(day.year * 12 + day.month - 1 + months, 12)
    month = month0 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


@dataclass(frozen=True)
class Fact:
    occurred_at: datetime
    available_at: datetime

    def __post_init__(self):
        if utc(self.available_at) < utc(self.occurred_at):
            raise ValueError("An event cannot be confirmed before it occurs.")

    def at(self, cutoff: datetime) -> datetime | None:
        if utc(self.available_at) <= utc(cutoff):
            return utc(self.occurred_at)
        return None


def visible(fact: Fact | None, cutoff: datetime) -> datetime | None:
    return fact.at(cutoff) if fact else None
