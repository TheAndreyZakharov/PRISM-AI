"""Calendar, cost and effectiveness measures from confirmed recruitment facts."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from math import exp, fsum, isfinite, log
from statistics import median, quantiles
from zoneinfo import ZoneInfo

from ml.evaluation.definitions import (
    Fact,
    add_months,
    local_date,
    metric_definitions,
    utc,
    visible,
)


@dataclass(frozen=True)
class Offer:
    offer_id: str
    acceptance: Fact | None = None
    revocation: Fact | None = None


@dataclass(frozen=True)
class QualityObservation:
    score: float
    available_at: datetime


@dataclass(frozen=True)
class ApplicationActivity:
    application_id: str
    contacts: tuple[Fact, ...] = ()
    offers: tuple[Offer, ...] = ()
    start: Fact | None = None
    starting_offer_id: str | None = None
    quality: QualityObservation | None = None


@dataclass(frozen=True)
class ExchangeRate:
    currency: str
    rub_per_unit: Decimal
    as_of_date: date
    source: str
    available_at: datetime


@dataclass(frozen=True)
class Expense:
    expense_id: str
    amount_minor: int
    currency: str
    fact: Fact
    fraction_digits: int = 2
    exchange_rate: ExchangeRate | None = None


@dataclass(frozen=True)
class Vacancy:
    vacancy_id: str
    role_family: str
    seniority: str
    opened: Fact
    closed: Fact | None = None
    applications: tuple[ApplicationActivity, ...] = ()
    expenses: tuple[Expense, ...] = ()
    cost_coverage: Fact | None = None
    partition: str | None = None


@dataclass(frozen=True)
class VacancyMeasures:
    vacancy_id: str
    time_to_fill_days: int | None
    first_effective_acceptance: datetime | None
    cost_rub_minor: int | None
    confirmed_starts: int
    quality: float | None
    quality_n: int
    times_to_hire: dict[str, int | None]


@dataclass(frozen=True)
class Summary:
    median: float | None
    mean: float | None
    p25: float | None
    p75: float | None
    n: int


@dataclass(frozen=True)
class CohortMeasures:
    closed_vacancy_count: int
    covered_vacancy_count: int
    confirmed_start_count: int
    covered_confirmed_start_count: int
    covered_cost_rub_minor: int
    cost_per_hire_rub: Decimal | None
    time_to_fill: Summary
    time_to_hire: Summary
    vacancy_cost_rub: Summary


@dataclass(frozen=True)
class Reference:
    cost_rub: Decimal
    days: float
    level: str
    n: int


@dataclass(frozen=True)
class Efficiency:
    score: float | None
    quality: float | None
    cost_rub: Decimal | None
    days: float | None
    reference: Reference | None
    reason: str | None = None


@dataclass(frozen=True)
class Scenario:
    segment: str
    period_start: date
    period_end: date
    currency: str
    hires: int
    cost_per_hire: Decimal | None
    duration_days: Decimal | None
    quality: Decimal | None


@dataclass(frozen=True)
class ScenarioComparison:
    cost_delta: Decimal | None
    duration_delta: Decimal | None
    quality_delta: Decimal | None
    cost_relative_pct: Decimal | None
    duration_relative_pct: Decimal | None
    quality_relative_pct: Decimal | None
    savings: Decimal | None
    roi_pct: Decimal | None


def _zone(timezone: str | None) -> ZoneInfo:
    return ZoneInfo(
        timezone or metric_definitions()["calendar"]["synthetic_release_timezone"]
    )


def _effective_acceptance(
    application: ApplicationActivity, cutoff: datetime
) -> datetime | None:
    candidates = []
    start = visible(application.start, cutoff)
    for offer in application.offers:
        accepted = visible(offer.acceptance, cutoff)
        revoked = visible(offer.revocation, cutoff)
        if accepted is None:
            continue
        start_for_offer = (
            start if application.starting_offer_id == offer.offer_id else None
        )
        if (
            revoked is None
            or start_for_offer is not None
            and start_for_offer <= revoked
        ):
            candidates.append(accepted)
    return min(candidates, default=None)


def _days(first: datetime | None, last: datetime | None, zone: ZoneInfo) -> int | None:
    if first is None or last is None or last < first:
        return None
    return (local_date(last, zone) - local_date(first, zone)).days


def _converted_rub_minor(
    expense: Expense, cutoff: datetime, zone: ZoneInfo
) -> int | None:
    if expense.amount_minor < 0 or expense.fraction_digits < 0:
        raise ValueError("Expense amount and currency precision must be nonnegative.")
    major = Decimal(expense.amount_minor).scaleb(-expense.fraction_digits)
    if expense.currency == "RUB":
        if expense.fraction_digits != 2:
            raise ValueError("RUB ledger entries must be represented in kopecks.")
        return expense.amount_minor
    rate = expense.exchange_rate
    if (
        rate is None
        or rate.currency != expense.currency
        or rate.as_of_date != local_date(cutoff, zone)
        or utc(rate.available_at) > utc(cutoff)
    ):
        return None
    if (
        not rate.source.strip()
        or not rate.rub_per_unit.is_finite()
        or rate.rub_per_unit <= 0
    ):
        raise ValueError(
            "A currency conversion needs a positive dated rate and its source."
        )
    return int(
        (major * rate.rub_per_unit * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    )


def _cost(
    vacancy: Vacancy, cutoff: datetime, through: datetime | None, zone: ZoneInfo
) -> int | None:
    coverage = visible(vacancy.cost_coverage, cutoff)
    if through is None or coverage is None or coverage < through:
        return None
    subtotal = 0
    for expense in vacancy.expenses:
        incurred = expense.fact.at(cutoff)
        if incurred is None:
            continue
        if incurred > coverage:
            return None
        amount = _converted_rub_minor(expense, cutoff, zone)
        if amount is None:
            return None
        subtotal += amount
    return subtotal


def vacancy_measures(
    vacancy: Vacancy, cutoff: datetime, *, timezone: str | None = None
) -> VacancyMeasures:
    utc(cutoff)
    zone = _zone(timezone)
    _require_unique((app.application_id for app in vacancy.applications), "application")
    _require_unique((expense.expense_id for expense in vacancy.expenses), "expense")
    _require_unique(
        (offer.offer_id for app in vacancy.applications for offer in app.offers),
        "offer",
    )
    opened = visible(vacancy.opened, cutoff)
    closed = visible(vacancy.closed, cutoff)
    acceptances = {
        app.application_id: _effective_acceptance(app, cutoff)
        for app in vacancy.applications
    }
    first = min(
        (
            at
            for at in acceptances.values()
            if at is not None and opened is not None and at >= opened
        ),
        default=None,
    )
    costs = _cost(vacancy, cutoff, closed or first, zone)
    qualities: list[float] = []
    starts = 0
    times = {}
    for app in vacancy.applications:
        contact = min(
            (at for f in app.contacts if (at := f.at(cutoff)) is not None), default=None
        )
        times[app.application_id] = _days(
            contact, acceptances[app.application_id], zone
        )
        start = visible(app.start, cutoff)
        if start is not None:
            starts += 1
            if app.quality is not None and start <= utc(
                app.quality.available_at
            ) <= utc(cutoff):
                if not 0 <= app.quality.score <= 1:
                    raise ValueError("Observed quality must be in [0, 1].")
                qualities.append(app.quality.score)
    return VacancyMeasures(
        vacancy.vacancy_id,
        _days(opened, first, zone),
        first,
        costs,
        starts,
        fsum(qualities) / len(qualities) if qualities else None,
        len(qualities),
        times,
    )


def _require_unique(values: Iterable[str], kind: str) -> None:
    seen = set()
    for value in values:
        if value in seen:
            raise ValueError(f"Duplicate {kind} {value} in recruitment records.")
        seen.add(value)


def summarize(values: Iterable[float]) -> Summary:
    sample = list(values)
    if not sample:
        return Summary(None, None, None, None, 0)
    first, _, third = (
        quantiles(sample, n=4, method="inclusive")
        if len(sample) > 1
        else [sample[0]] * 3
    )
    return Summary(
        median(sample), fsum(sample) / len(sample), first, third, len(sample)
    )


def closed_cohort(
    vacancies: Iterable[Vacancy],
    period_start: date,
    period_end: date,
    cutoff: datetime,
    *,
    timezone: str | None = None,
) -> CohortMeasures:
    if period_start >= period_end:
        raise ValueError("A reporting period must have a positive calendar duration.")
    utc(cutoff)
    zone = _zone(timezone)
    cohort = [
        v
        for v in vacancies
        if (close := visible(v.closed, cutoff)) is not None
        and period_start <= local_date(close, zone) < period_end
    ]
    _require_unique((v.vacancy_id for v in cohort), "vacancy")
    _require_unique(
        (app.application_id for v in cohort for app in v.applications), "application"
    )
    _require_unique(
        (expense.expense_id for v in cohort for expense in v.expenses), "expense"
    )
    present = [vacancy_measures(v, cutoff, timezone=zone.key) for v in cohort]
    covered = [row for row in present if row.cost_rub_minor is not None]
    subtotal = sum(row.cost_rub_minor for row in covered)
    hires = sum(row.confirmed_starts for row in covered)
    return CohortMeasures(
        len(cohort),
        len(covered),
        sum(row.confirmed_starts for row in present),
        hires,
        subtotal,
        Decimal(subtotal).scaleb(-2) / hires if hires else None,
        summarize(
            row.time_to_fill_days
            for row in present
            if row.time_to_fill_days is not None
        ),
        summarize(
            days
            for row in present
            for days in row.times_to_hire.values()
            if days is not None
        ),
        summarize(row.cost_rub_minor / 100 for row in covered),
    )


def efficiency_reference(
    vacancies: Iterable[Vacancy],
    role_family: str,
    seniority: str,
    cutoff: datetime,
    *,
    timezone: str | None = None,
    allowed_partitions: frozenset[str] | None = None,
    exclude_vacancy_id: str | None = None,
) -> Reference | None:
    utc(cutoff)
    spec = metric_definitions()["efficiency"]
    zone = _zone(timezone)
    earliest = add_months(
        local_date(cutoff, zone), -spec["reference_lookback_calendar_months"]
    )
    eligible = []
    considered = [
        v
        for v in vacancies
        if v.vacancy_id != exclude_vacancy_id
        and (allowed_partitions is None or v.partition in allowed_partitions)
    ]
    _require_unique((v.vacancy_id for v in considered), "vacancy")
    for vacancy in considered:
        measure = vacancy_measures(vacancy, cutoff, timezone=zone.key)
        if measure.cost_rub_minor is None or measure.time_to_fill_days is None:
            continue
        filled = measure.first_effective_acceptance
        if filled < utc(cutoff) and local_date(filled, zone) >= earliest:
            eligible.append((vacancy, measure))
    return _reference_from_measures(eligible, role_family, seniority)


def _reference_from_measures(
    eligible: list[tuple[Vacancy, VacancyMeasures]], role_family: str, seniority: str
) -> Reference | None:
    spec = metric_definitions()["efficiency"]
    subsets = {
        "family_level": [
            m
            for v, m in eligible
            if v.role_family == role_family and v.seniority == seniority
        ],
        "family": [m for v, m in eligible if v.role_family == role_family],
        "overall": [m for _, m in eligible],
    }
    for group in spec["reference_backoff"]:
        rows = subsets[group]
        if len(rows) >= spec["reference_min_n"]:
            return Reference(
                median(Decimal(m.cost_rub_minor).scaleb(-2) for m in rows),
                median(m.time_to_fill_days for m in rows),
                group,
                len(rows),
            )
    return None


def efficiency(
    quality: float | None,
    cost_rub: Decimal | None,
    days: float | None,
    reference: Reference | None,
) -> Efficiency:
    if quality is None or cost_rub is None or days is None:
        return Efficiency(None, quality, cost_rub, days, reference, "missing_component")
    if reference is None:
        return Efficiency(
            None, quality, cost_rub, days, reference, "insufficient_reference"
        )
    if (
        not 0 <= quality <= 1
        or not cost_rub.is_finite()
        or cost_rub < 0
        or not isfinite(days)
        or days < 0
        or not reference.cost_rub.is_finite()
        or reference.cost_rub < 0
        or not isfinite(reference.days)
        or reference.days < 0
    ):
        raise ValueError("Efficiency inputs must be finite and in range.")
    spec = metric_definitions()["efficiency"]
    cost_weight, day_weight = spec["beta_cost"], spec["beta_duration"]
    if (
        quality == 0
        or (cost_weight > 0 and reference.cost_rub == 0)
        or (day_weight > 0 and reference.days == 0)
    ):
        return Efficiency(0.0, quality, cost_rub, days, reference)
    log_raw = log(quality)
    if cost_weight:
        log_raw += cost_weight * float(
            reference.cost_rub.ln()
            - max(cost_rub, Decimal(spec["epsilon_currency_units"])).ln()
        )
    if day_weight:
        log_raw += day_weight * (
            log(reference.days) - log(max(days, spec["epsilon_days"]))
        )
    score = (
        1 / (1 + exp(-log_raw)) if log_raw >= 0 else exp(log_raw) / (1 + exp(log_raw))
    )
    return Efficiency(score, quality, cost_rub, days, reference)


def _relative(delta: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    return (
        delta / baseline * 100
        if delta is not None and baseline is not None and baseline != 0
        else None
    )


def compare_scenarios(
    baseline: Scenario, model: Scenario, *, system_cost: Decimal
) -> ScenarioComparison:
    def scope(scenario):
        return (
            scenario.segment,
            scenario.period_start,
            scenario.period_end,
            scenario.currency,
            scenario.hires,
        )

    if (
        scope(baseline) != scope(model)
        or baseline.hires <= 0
        or baseline.period_start >= baseline.period_end
    ):
        raise ValueError(
            "Scenario comparison requires the same segment, calendar period, currency and positive hire volume."
        )
    quantities = (
        system_cost,
        baseline.cost_per_hire,
        model.cost_per_hire,
        baseline.duration_days,
        model.duration_days,
    )
    if any(v is not None and (not v.is_finite() or v < 0) for v in quantities) or any(
        v is not None and (not v.is_finite() or not 0 <= v <= 1)
        for v in (baseline.quality, model.quality)
    ):
        raise ValueError("Scenario inputs must be finite and in range.")
    c = (
        baseline.cost_per_hire - model.cost_per_hire
        if baseline.cost_per_hire is not None and model.cost_per_hire is not None
        else None
    )
    t = (
        baseline.duration_days - model.duration_days
        if baseline.duration_days is not None and model.duration_days is not None
        else None
    )
    q = (
        model.quality - baseline.quality
        if baseline.quality is not None and model.quality is not None
        else None
    )
    savings = c * baseline.hires if c is not None else None
    roi = (
        (savings - system_cost) / system_cost * 100
        if savings is not None and system_cost > 0
        else None
    )
    return ScenarioComparison(
        c,
        t,
        q,
        _relative(c, baseline.cost_per_hire),
        _relative(t, baseline.duration_days),
        _relative(q, baseline.quality),
        savings,
        roi,
    )
