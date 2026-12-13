"""Compute potential outcomes and observations at a confirmed evidence cutoff."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import fsum, isfinite
from zoneinfo import ZoneInfo

from ml.evaluation.definitions import (
    Fact,
    local_date,
    quality_definitions,
    utc,
    visible,
)


@dataclass(frozen=True)
class Quality:
    performance: float | None
    retention_12m: bool | None
    adaptation: bool | None
    ramp_up_speed: float | None
    total: float | None


@dataclass(frozen=True)
class PerformanceMeasurement:
    kpi_id: str
    source: str
    first_day: date
    last_day: date
    value: float
    report: Fact


@dataclass(frozen=True)
class Probation:
    passed: bool
    decision: Fact


@dataclass(frozen=True)
class Employment:
    start: Fact | None = None
    exit: Fact | None = None
    employment_coverage: Fact | None = None
    performance_coverage: Fact | None = None
    performance: PerformanceMeasurement | None = None
    probation: Probation | None = None
    first_attainment: Fact | None = None


@dataclass(frozen=True)
class Survival:
    days: int
    event: bool


@dataclass(frozen=True)
class EmploymentLabels:
    quality: Quality
    survival: Survival | None


def clip(value: float) -> float:
    return min(1.0, max(0.0, value))


def normalize_performance(value: float, kpi: Mapping[str, float | str]) -> float:
    lower, upper = kpi["lower_bound"], kpi["upper_bound"]
    if (
        not isfinite(value)
        or not isfinite(lower)
        or not isfinite(upper)
        or lower >= upper
    ):
        raise ValueError("A KPI needs finite values and distinct ordered bounds.")
    scaled = clip((value - lower) / (upper - lower))
    return scaled if kpi["direction"] == "increasing" else 1 - scaled


def normalize_ramp_up(days: int, kpi: Mapping[str, float | str]) -> float:
    lower, upper = kpi["d_min"], kpi["d_max"]
    if days < 0 or not 0 <= lower < upper:
        raise ValueError("Ramp-up requires nonnegative days and ordered bounds.")
    return 1 - clip((days - lower) / (upper - lower))


def aggregate_quality(
    performance,
    retention_12m,
    adaptation,
    ramp_up_speed,
    *,
    weight_set=None,
    definitions=None,
) -> Quality:
    config = definitions or quality_definitions()
    weights = (
        config[f"quality_weights_{config['version'].rsplit('_', 1)[-1]}"]
        if weight_set is None
        else config["sensitivity_weights"][weight_set]
    )
    values = (performance, retention_12m, adaptation, ramp_up_speed)
    if any(v is not None and not 0 <= v <= 1 for v in values):
        raise ValueError("Quality components must be in [0, 1].")
    keys = ("performance", "retention_12m", "adaptation", "ramp_up_speed")
    total = (
        fsum(weights[k] * v for k, v in zip(keys, values, strict=True))
        if None not in values
        else None
    )
    return Quality(*values, total)


def potential_quality(
    role_family: str,
    *,
    kpi_value: float,
    retained: bool,
    passed_probation: bool,
    days_to_attainment: int | None,
    weight_set: str | None = None,
    definitions=None,
) -> Quality:
    config = definitions or quality_definitions()
    kpi = config["role_kpis"][role_family]
    ramp = (
        0.0
        if days_to_attainment is None
        else normalize_ramp_up(days_to_attainment, kpi)
    )
    return aggregate_quality(
        normalize_performance(kpi_value, kpi),
        retained,
        passed_probation,
        ramp,
        weight_set=weight_set,
        definitions=config,
    )


def _day(
    fact: Fact | None, cutoff: datetime, zone: ZoneInfo, start: datetime
) -> date | None:
    instant = visible(fact, cutoff)
    if instant is None:
        return None
    if instant < start:
        raise ValueError("Employment evidence predates the confirmed start.")
    return local_date(instant, zone)


def _observed_performance(measure, cutoff, zone, first, last, last_active_day, kpi):
    if (
        measure is None
        or kpi is None
        or not measure.source.strip()
        or measure.kpi_id != kpi["id"]
    ):
        return None
    if (measure.first_day, measure.last_day) != (first, last):
        return None
    report_day = visible(measure.report, cutoff)
    if (
        report_day is None
        or local_date(report_day, zone) < last
        or last_active_day is not None
        and last_active_day < last
    ):
        return None
    return normalize_performance(measure.value, kpi)


def observed_quality(
    employment: Employment,
    role_family: str,
    cutoff: datetime,
    *,
    timezone: str | None = None,
    weight_set: str | None = None,
    definitions=None,
) -> EmploymentLabels:
    utc(cutoff)
    start = visible(employment.start, cutoff)
    if start is None:
        return EmploymentLabels(Quality(None, None, None, None, None), None)
    config = definitions or quality_definitions()
    zone = ZoneInfo(timezone or config["time_zone"])
    start_day = local_date(start, zone)
    exit_day = _day(employment.exit, cutoff, zone, start)
    last_active_day = exit_day - timedelta(days=1) if exit_day is not None else None
    coverage = _day(employment.employment_coverage, cutoff, zone, start)
    performance_coverage = _day(employment.performance_coverage, cutoff, zone, start)
    kpi = config["role_kpis"].get(role_family)

    checkpoint = start_day + timedelta(
        days=config["components"]["R12"]["checkpoint_day"]
    )
    if exit_day is not None:
        retained = exit_day > checkpoint
        survival = Survival((exit_day - start_day).days, True)
    else:
        retained = True if coverage is not None and coverage >= checkpoint else None
        survival = (
            Survival((coverage - start_day).days, False)
            if coverage is not None
            else None
        )

    window = config["components"]["P"]
    performance = _observed_performance(
        employment.performance,
        cutoff,
        zone,
        start_day + timedelta(days=window["window_start_day"]),
        start_day + timedelta(days=window["window_end_day"]),
        last_active_day,
        kpi,
    )
    probation = employment.probation
    adapted = (
        probation.passed
        if probation and _day(probation.decision, cutoff, zone, start) is not None
        else None
    )
    ramp = None
    if kpi is not None:
        attainment = _day(employment.first_attainment, cutoff, zone, start)
        if attainment is not None:
            if exit_day is not None and attainment >= exit_day:
                raise ValueError(
                    "An employee cannot attain a role KPI after the employment episode ends."
                )
            ramp = normalize_ramp_up((attainment - start_day).days, kpi)
        elif performance_coverage is not None:
            through = (
                min(performance_coverage, last_active_day)
                if last_active_day is not None
                else performance_coverage
            )
            if (through - start_day).days >= kpi["d_max"]:
                ramp = 0.0

    return EmploymentLabels(
        aggregate_quality(
            performance,
            retained,
            adapted,
            ramp,
            weight_set=weight_set,
            definitions=config,
        ),
        survival,
    )
