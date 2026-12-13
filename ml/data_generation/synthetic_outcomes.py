"""Simulate potential employment outcomes and observations censored at the release date."""

from datetime import datetime, time, timedelta
from math import exp, log
from random import Random
from zoneinfo import ZoneInfo

from ml.data_generation.synthetic_people import probability
from ml.evaluation.definitions import Fact, local_date, quality_definitions, visible
from ml.evaluation.quality import (
    Employment,
    PerformanceMeasurement,
    Probation,
    clip,
    observed_quality,
    potential_quality,
)


def _confirmed(moment: datetime, rng: Random) -> Fact:
    return Fact(moment, moment + timedelta(hours=rng.randrange(24)))


def _quality_columns(prefix: str, quality) -> dict:
    return {
        f"{prefix}_P": quality.performance,
        f"{prefix}_R12": quality.retention_12m,
        f"{prefix}_A": quality.adaptation,
        f"{prefix}_V": quality.ramp_up_speed,
        f"{prefix}_Q": quality.total,
    }


def outcomes(
    application_id: str,
    partition: str,
    role_family: str,
    scenario: str,
    fit: float,
    start: Fact | None,
    accepted_offer_id: str | None,
    as_of: datetime,
    parameters: dict,
    rng: Random,
    quality_config: dict | None = None,
) -> tuple[dict, dict]:
    definitions = quality_config or quality_definitions()
    role_kpi = definitions["role_kpis"][role_family]
    performance = parameters["employment.performance"]
    retention = parameters["employment.retention"]
    adaptation = parameters["employment.adaptation"]
    ramp = parameters["employment.ramp"]
    observation = parameters["employment.observation"]
    lower, upper = role_kpi["lower_bound"], role_kpi["upper_bound"]
    p = clip(
        rng.gauss(
            performance["normalized_score_center"]
            + performance["ability_loading"] * fit,
            performance["residual_sd"],
        )
    )
    kpi = lower + (p if role_kpi["direction"] == "increasing" else 1 - p) * (
        upper - lower
    )
    hazard = -log(retention["reference_retention_day365"]) * exp(
        retention["ability_log_hazard_coefficient"] * fit
    )
    exit_day = max(
        1,
        round(
            retention["horizon_days"]
            * (rng.expovariate(1) / hazard) ** (1 / retention["exit_time_shape"])
        ),
    )
    pass_probation = rng.random() < probability(
        adaptation["base_pass_probability"],
        adaptation["ability_logit_coefficient"] * fit,
    )
    # Draw a nonnegative time from the scenario, with an explicit nonattainment state.
    attainment = (
        None
        if rng.random() < ramp["no_attainment_share"]
        else max(
            0,
            round(
                rng.gauss(
                    ramp["typical_days"]
                    - ramp["residual_days_sd"] * performance["ability_loading"] * fit,
                    ramp["residual_days_sd"],
                )
            ),
        )
    )
    # A terminated episode cannot reach its target after the exit day.
    if attainment is not None and attainment >= exit_day:
        attainment = None
    potential = potential_quality(
        role_family,
        kpi_value=kpi,
        retained=exit_day > retention["horizon_days"],
        passed_probation=pass_probation,
        days_to_attainment=attainment,
        definitions=definitions,
    )
    labels = {
        "application_id": application_id,
        "partition": partition,
        "generator_scenario": scenario,
        "latent_fit": fit,
        **_quality_columns("potential", potential),
        "potential_exit_days": exit_day,
        "potential_attainment_days": attainment,
        "hire_decision": start is not None,
        "as_of": as_of,
    }
    row = {
        "application_id": application_id,
        "partition": partition,
        "accepted_offer_id": accepted_offer_id,
        "as_of": as_of,
    }
    if start is None:
        return labels, row

    zone = ZoneInfo(definitions["time_zone"])
    start_day = local_date(start.occurred_at, zone)
    first_day, last_day = (
        start_day + timedelta(days=d) for d in performance["window_days"]
    )
    # Exit and productivity use business days anchored to the start's local wall clock.
    # Fact availability remains independent of the measurement's actual occurrence.
    exit_at = start.occurred_at + timedelta(days=exit_day)
    exit_fact = _confirmed(exit_at, rng) if exit_at <= as_of else None
    if exit_fact and visible(exit_fact, as_of) is None:
        exit_fact = None
    known_end = min(exit_at, as_of)
    # Use the last completed local calendar day when an unconfirmed exit is the endpoint.
    if exit_at <= as_of:
        end_day = local_date(known_end, zone) - timedelta(days=1)
        coverage_at = datetime.combine(end_day, time.max, zone)
    else:
        coverage_at = as_of
    coverage = (
        Fact(coverage_at, coverage_at) if coverage_at >= start.occurred_at else None
    )
    kpi_end = datetime.combine(last_day, time.max, zone)
    measurement = None
    if (
        kpi_end < exit_at
        and kpi_end <= as_of
        and rng.random() >= observation["incomplete_performance_record_share"]
    ):
        report = _confirmed(kpi_end, rng)
        if visible(report, as_of) is not None:
            measurement = PerformanceMeasurement(
                role_kpi["id"],
                "synthetic_observation",
                first_day,
                last_day,
                kpi,
                report,
            )
    decision_at = start.occurred_at + timedelta(
        days=rng.randint(*adaptation["resolution_days"])
    )
    probation = None
    if (
        decision_at < exit_at
        and decision_at <= as_of
        and rng.random() >= observation["incomplete_probation_record_share"]
    ):
        decision = _confirmed(decision_at, rng)
        if visible(decision, as_of) is not None:
            probation = Probation(pass_probation, decision)
    reached = None
    if attainment is not None:
        reached_at = start.occurred_at + timedelta(days=attainment)
        if reached_at <= as_of:
            fact = _confirmed(reached_at, rng)
            if visible(fact, as_of) is not None:
                reached = fact
            elif coverage and coverage.occurred_at >= reached_at:
                # Coverage beyond a pending confirmation must not imply a known zero.
                previous_day = local_date(reached_at, zone) - timedelta(days=1)
                observed_at = datetime.combine(previous_day, time.max, zone)
                performance_coverage = (
                    Fact(observed_at, observed_at)
                    if observed_at >= start.occurred_at
                    else None
                )
                observed = Employment(
                    start,
                    exit_fact,
                    coverage,
                    performance_coverage,
                    measurement,
                    probation,
                    None,
                )
                return labels, _observed_row(
                    row, role_family, as_of, observed, definitions
                )
    return labels, _observed_row(
        row,
        role_family,
        as_of,
        Employment(
            start, exit_fact, coverage, coverage, measurement, probation, reached
        ),
        definitions,
    )


def _observed_row(
    row: dict,
    role_family: str,
    as_of: datetime,
    record: Employment,
    definitions: dict,
) -> dict:
    result = observed_quality(record, role_family, as_of, definitions=definitions)
    survival = result.survival
    return dict(
        row,
        **_quality_columns("observed", result.quality),
        start_at=record.start.occurred_at,
        start_available_at=record.start.available_at,
        exit_at=record.exit.occurred_at if record.exit else None,
        exit_available_at=record.exit.available_at if record.exit else None,
        employment_observed_through=record.employment_coverage.occurred_at
        if record.employment_coverage
        else None,
        performance_observed_through=record.performance_coverage.occurred_at
        if record.performance_coverage
        else None,
        raw_kpi=record.performance.value if record.performance else None,
        kpi_available_at=record.performance.report.available_at
        if record.performance
        else None,
        probation_available_at=record.probation.decision.available_at
        if record.probation
        else None,
        attainment_at=record.first_attainment.occurred_at
        if record.first_attainment
        else None,
        attainment_available_at=record.first_attainment.available_at
        if record.first_attainment
        else None,
        survival_days=survival.days if survival else None,
        survival_event=survival.event if survival else None,
    )
