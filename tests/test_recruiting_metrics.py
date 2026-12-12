from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from ml.evaluation.definitions import Fact
from ml.evaluation.recruiting import (
    ApplicationActivity,
    ExchangeRate,
    Expense,
    Offer,
    QualityObservation,
    Reference,
    Scenario,
    Vacancy,
    closed_cohort,
    compare_scenarios,
    efficiency,
    efficiency_reference,
    vacancy_measures,
)

BASE = datetime(2026, 1, 1, 9, tzinfo=UTC)


def when(day):
    return BASE + timedelta(days=day)


def fact(day, confirmed=None):
    return Fact(when(day), when(day if confirmed is None else confirmed))


def hire(name, accepted, start, *, quality=None):
    return ApplicationActivity(
        name,
        (fact(1),),
        (Offer(name + "-offer", fact(accepted)),),
        fact(start),
        name + "-offer",
        quality,
    )


def vacancy(
    name, amount, applications=(), *, family="design", level="specialist", split="train"
):
    return Vacancy(
        name,
        family,
        level,
        fact(0),
        fact(20),
        applications,
        (Expense(name + "-invoice", 100 * amount, "RUB", fact(15)),),
        fact(20),
        split,
    )


def test_three_closed_vacancies_use_same_covered_cost_and_start_population():
    rows = [
        vacancy("a", 12000, (hire("x", 3, 6), hire("y", 5, 8))),
        vacancy("b", 6000),
        vacancy("c", 4000, (hire("z", 7, 11),)),
    ]
    cohort = closed_cohort(rows, date(2026, 1, 1), date(2026, 2, 1), when(30))
    assert cohort.closed_vacancy_count == cohort.covered_vacancy_count == 3
    assert cohort.confirmed_start_count == cohort.covered_confirmed_start_count == 3
    assert cohort.covered_cost_rub_minor == 2_200_000
    assert cohort.cost_per_hire_rub == Decimal(22000) / 3
    assert cohort.vacancy_cost_rub.median == 6000
    assert (cohort.vacancy_cost_rub.p25, cohort.vacancy_cost_rub.p75) == (5000, 9000)
    assert cohort.time_to_fill.n == 2 and cohort.time_to_fill.median == 5
    assert cohort.time_to_hire.n == 3 and cohort.time_to_hire.median == 4
    assert vacancy_measures(rows[1], when(30)).time_to_fill_days is None

    incomplete = replace(rows[2], cost_coverage=fact(19))
    cohort = closed_cohort(
        [*rows[:2], incomplete], date(2026, 1, 1), date(2026, 2, 1), when(30)
    )
    assert (
        cohort.covered_vacancy_count,
        cohort.confirmed_start_count,
        cohort.covered_confirmed_start_count,
    ) == (2, 3, 2)
    assert cohort.cost_per_hire_rub == Decimal(9000)
    none_hired = closed_cohort([rows[1]], date(2026, 1, 1), date(2026, 2, 1), when(30))
    assert (
        none_hired.covered_cost_rub_minor == 600_000
        and none_hired.cost_per_hire_rub is None
    )


def test_effective_offers_and_contact_are_as_of_facts_by_application():
    cancelled = ApplicationActivity(
        "first", (fact(1),), (Offer("retracted", fact(2), fact(4, 7)),)
    )
    valid = hire("second", 5, 8, quality=QualityObservation(0.7, when(37)))
    retained_offer = replace(valid.offers[0], revocation=fact(9))
    valid = replace(valid, contacts=(fact(1, 11), fact(2)), offers=(retained_offer,))
    waitlist = vacancy("reopened", 1000, (cancelled, valid))

    early = vacancy_measures(waitlist, when(6))
    assert early.time_to_fill_days == 2 and early.confirmed_starts == 0
    assert early.times_to_hire == {"first": 1, "second": 3}
    later = vacancy_measures(waitlist, when(10))
    assert later.time_to_fill_days == 5 and later.confirmed_starts == 1
    assert later.times_to_hire == {"first": None, "second": 3}
    assert later.quality is None and later.quality_n == 0
    after = vacancy_measures(waitlist, when(40))
    assert (
        after.time_to_fill_days == 5
        and after.quality == pytest.approx(0.7)
        and after.quality_n == 1
    )
    assert after.times_to_hire["second"] == 4


def test_local_calendar_and_dated_conversion():
    before_midnight_local = datetime(2026, 1, 1, 20, 59, tzinfo=UTC)
    after_midnight_local = datetime(2026, 1, 1, 21, 1, tzinfo=UTC)
    application = ApplicationActivity(
        "local",
        offers=(Offer("one", Fact(after_midnight_local, after_midnight_local)),),
    )
    slot = replace(
        vacancy("date", 0, (application,)),
        opened=Fact(before_midnight_local, before_midnight_local),
    )
    assert vacancy_measures(slot, when(20)).time_to_fill_days == 1
    assert vacancy_measures(slot, when(20), timezone="UTC").time_to_fill_days == 0

    rate = ExchangeRate(
        "JPY", Decimal("0.65"), date(2026, 1, 21), "fixture_official_rate", when(20)
    )
    expense = Expense("foreign", 1000, "JPY", fact(14), 0, rate)
    converted = replace(slot, expenses=(expense,))
    assert vacancy_measures(converted, when(20)).cost_rub_minor == 65_000
    assert vacancy_measures(converted, when(21)).cost_rub_minor is None
    later_cost = replace(slot, expenses=(Expense("late", 100, "RUB", fact(21)),))
    assert vacancy_measures(later_cost, when(21)).cost_rub_minor is None


def test_reference_backoff_and_no_future_or_other_partition():
    history = [
        vacancy(str(index), 100, (hire(f"candidate-{index}", 10, 15),))
        for index in range(29)
    ]
    different_level = vacancy(
        "different-level", 1000, (hire("different", 10, 15),), level="senior"
    )
    val = vacancy(
        "val", 8000, (hire("val-candidate", 2, 15),), split="validation_select"
    )
    refs = [*history, different_level, val]
    reference = efficiency_reference(
        refs, "design", "specialist", when(30), allowed_partitions=frozenset({"train"})
    )
    assert reference == Reference(Decimal(100), 10, "family", 30)
    assert (
        efficiency_reference(
            refs,
            "design",
            "specialist",
            when(9),
            allowed_partitions=frozenset({"train"}),
        )
        is None
    )
    assert (
        efficiency_reference(
            refs,
            "design",
            "specialist",
            when(30),
            allowed_partitions=frozenset({"train"}),
            exclude_vacancy_id="different-level",
        )
        is None
    )
    assert (
        efficiency_reference(
            refs,
            "design",
            "specialist",
            when(400),
            allowed_partitions=frozenset({"train"}),
        )
        is None
    )
    assert efficiency_reference(refs, "sales", "senior", when(30)).level == "overall"
    scored = efficiency(0.5, Decimal(25), 2.5, reference)
    assert scored.score == pytest.approx(2 / 3)
    assert scored.reference.level == "family" and scored.reference.n == 30
    assert efficiency(0.0, Decimal(0), 0, reference).score == 0
    assert efficiency(None, Decimal(25), 2.5, reference).reason == "missing_component"


def test_scenario_comparison_uses_equal_volume_and_agreed_direction():
    baseline = Scenario(
        "technical",
        date(2026, 1, 1),
        date(2026, 2, 1),
        "RUB",
        10,
        Decimal(8000),
        Decimal(40),
        Decimal("0.60"),
    )
    model = replace(
        baseline,
        cost_per_hire=Decimal(6000),
        duration_days=Decimal(30),
        quality=Decimal("0.75"),
    )
    result = compare_scenarios(baseline, model, system_cost=Decimal(10_000))
    assert (result.cost_delta, result.duration_delta, result.quality_delta) == (
        Decimal(2000),
        Decimal(10),
        Decimal("0.15"),
    )
    assert (
        result.cost_relative_pct,
        result.duration_relative_pct,
        result.quality_relative_pct,
    ) == (Decimal(25), Decimal(25), Decimal(25))
    assert result.savings == Decimal(20_000) and result.roi_pct == Decimal(100)
    assert (
        compare_scenarios(
            replace(baseline, cost_per_hire=Decimal(0)), model, system_cost=Decimal(0)
        ).cost_relative_pct
        is None
    )
    assert compare_scenarios(baseline, model, system_cost=Decimal(0)).roi_pct is None
    with pytest.raises(ValueError, match="same segment"):
        compare_scenarios(
            baseline, replace(model, hires=9), system_cost=Decimal(10_000)
        )
