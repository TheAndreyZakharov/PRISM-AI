"""One local aggregation path for reports, charts and export."""

from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import median
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request, Response
from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import or_, select

from ml.evaluation.definitions import Fact, metric_definitions
from ml.evaluation.recruiting import (
    ApplicationActivity,
    ExchangeRate,
    Expense,
    Offer,
    QualityObservation,
    Scenario,
    Vacancy,
    _converted_rub_minor,
    closed_cohort,
    compare_scenarios,
    efficiency,
    efficiency_reference,
    summarize,
    vacancy_measures,
)
from services.api.applications import Stage
from services.api.chart_export import csv_report, image_report
from services.api.costs import historical_expenses, minor_digits
from services.api.db.schema import (
    application,
    application_criterion_evidence,
    application_match_snapshot,
    candidate_interaction,
    company_profile,
    exchange_rate_snapshot,
    outcome,
    stage_event,
    vacancy,
    vacancy_cost_coverage,
    vacancy_requirements,
    vacancy_timing,
)
from services.api.forecasts import active_model, evaluation_report
from services.api.jobs import JobExecution, _queue
from services.api.local_store import LocalModel, engine_for, micros
from services.api.operations import ApiError, IdempotencyKey, now_micros
from services.api.outcomes import _datetime, measured_quality

router = APIRouter(prefix="/v1/analytics")
Metric = Literal[
    "overview",
    "funnel",
    "volume",
    "stage_duration",
    "time_to_fill",
    "time_to_hire",
    "cost_per_hire",
    "match_distribution",
    "skill_coverage",
    "vacancy_comparison",
    "outcomes",
    "efficiency",
    "model_quality",
    "scenario_effect",
]
STAGES = (
    "new",
    "screening",
    "assessment",
    "interview",
    "offer",
    "hired",
    "rejected",
    "withdrawn",
)
TERMINAL = {"hired", "rejected", "withdrawn"}
TRANSITIONS = {"created", "transition", "correction"}


class ScenarioValues(LocalModel):
    cost_per_hire: Decimal | None = Field(default=None, ge=0, le=1_000_000_000_000)
    duration_days: Decimal | None = Field(default=None, ge=0, le=3660)
    quality: Decimal | None = Field(default=None, ge=0, le=1)


class ScenarioInput(LocalModel):
    segment: str = Field(min_length=1, max_length=200)
    hires: int = Field(ge=1, le=100_000)
    system_cost_rub: Decimal = Field(ge=0, le=1_000_000_000_000)
    baseline: ScenarioValues
    comparison: ScenarioValues


class AnalyticsQuery(LocalModel):
    metric: Metric
    from_day: date = Field(alias="from")
    until: date
    cutoff_at: AwareDatetime
    vacancy_id: UUID | None = None
    role_family: str | None = None
    seniority: str | None = None
    stage: Stage | None = None
    source: str | None = None
    open_vacancies_only: bool = False
    model_version: str | None = None
    scenario: ScenarioInput | None = None


def _fact(row):
    return Fact(_datetime(row["occurred_at"]), _datetime(row["available_at"]))


def _group(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


def _latest(rows, key):
    items = {}
    for row in rows:
        items.setdefault(row[key], row)
    return items


def _active_events(rows):
    corrected = {
        row["corrects_sequence"] for row in rows if row["event_type"] == "correction"
    }
    return [row for row in rows if row["sequence"] not in corrected]


def _period(day, query):
    return query.from_day <= day < query.until


def _domestic_day(day, zone, at=time.min):
    return datetime.combine(day, at, zone)


class AnalyticsData:
    def __init__(self, db, query, *, all_roles=False):
        self.query = query
        self.cutoff = micros(query.cutoff_at)
        self.zone = ZoneInfo(
            db.execute(select(company_profile.c.timezone).limit(1)).scalar_one_or_none()
            or "Europe/Moscow"
        )
        self.as_of = query.cutoff_at.astimezone(self.zone).date()
        query_roles = select(vacancy).where(vacancy.c.created_at <= self.cutoff)
        if query.metric == "vacancy_comparison":
            query_roles = query_roles.where(
                or_(
                    vacancy.c.archived_at.is_(None), vacancy.c.archived_at > self.cutoff
                )
            )
            if query.open_vacancies_only:
                query_roles = query_roles.where(vacancy.c.status == "open")
        if not all_roles:
            if query.vacancy_id:
                query_roles = query_roles.where(vacancy.c.id == str(query.vacancy_id))
            if query.role_family:
                query_roles = query_roles.where(
                    vacancy.c.role_family == query.role_family
                )
            if query.seniority:
                query_roles = query_roles.where(vacancy.c.seniority == query.seniority)
        self.roles = {row["id"]: row for row in db.execute(query_roles).mappings()}
        self.apps = {
            row["id"]: row
            for row in db.execute(
                select(application).where(
                    application.c.vacancy_id.in_(self.roles),
                    application.c.applied_at <= self.cutoff,
                )
            ).mappings()
        }
        events = _group(
            db.execute(
                select(stage_event)
                .where(
                    stage_event.c.application_id.in_(self.apps),
                    stage_event.c.available_at <= self.cutoff,
                )
                .order_by(stage_event.c.sequence)
            ).mappings(),
            "application_id",
        )
        self.events = {key: _active_events(rows) for key, rows in events.items()}
        self.apps = {key: row for key, row in self.apps.items() if key in self.events}
        self.active = {
            key
            for key, row in self.apps.items()
            if row["archived_at"] is None or row["archived_at"] > self.cutoff
        }
        self.stages = {key: rows[-1]["to_stage"] for key, rows in self.events.items()}
        self.filtered = {
            key
            for key, row in self.apps.items()
            if (not query.stage or self.stages[key] == query.stage)
            and (not query.source or row["source"] == query.source)
        }
        self.cohort = {
            key
            for key in self.filtered
            if _period(self.day(self.apps[key]["applied_at"]), query)
        }

    def day(self, microseconds):
        return _datetime(microseconds).astimezone(self.zone).date()


def _series(key, value, records, **metadata):
    return {"key": key, "value": value, "records": records} | metadata


def _summary(name, values):
    return [
        _series(key, value, values.n, group=name)
        for key, value in asdict(values).items()
        if key != "n"
    ]


def _load_timing(db, data):
    return _group(
        db.execute(
            select(vacancy_timing)
            .where(
                vacancy_timing.c.vacancy_id.in_(data.roles),
                vacancy_timing.c.available_at <= data.cutoff,
            )
            .order_by(vacancy_timing.c.occurred_at, vacancy_timing.c.id)
        ).mappings(),
        "vacancy_id",
    )


def _administrative(rows):
    lifecycle = [row for row in rows if row["kind"] in {"opened", "closed"}]
    opening = next((row for row in lifecycle if row["kind"] == "opened"), None)
    closing = lifecycle[-1] if lifecycle and lifecycle[-1]["kind"] == "closed" else None
    return _fact(opening) if opening else None, _fact(closing) if closing else None


def _cost_inputs(db, data):
    rates = {
        row["currency"]: row
        for row in db.execute(
            select(exchange_rate_snapshot).where(
                exchange_rate_snapshot.c.snapshot_on == data.as_of,
            )
        ).mappings()
    }
    expenses = defaultdict(list)
    for row in historical_expenses(db, data.roles, data.cutoff):
        values = row["values"]
        day = date.fromisoformat(values["incurred_on"])
        happened = _domestic_day(day, data.zone)
        saved_at = _datetime(row["available_at"])
        currency = values["currency"]
        source = rates.get(currency)
        fx = (
            ExchangeRate(
                currency,
                Decimal(source["rub_per_unit"]),
                data.as_of,
                source["source"],
                _domestic_day(source["effective_on"], data.zone),
            )
            if source
            else None
        )
        expenses[row["vacancy_id"]].append(
            Expense(
                row["id"],
                values["amount_minor"],
                currency,
                Fact(happened, saved_at),
                fraction_digits=minor_digits(currency),
                exchange_rate=fx,
            )
        )
    coverage = _latest(
        db.execute(
            select(vacancy_cost_coverage)
            .where(
                vacancy_cost_coverage.c.vacancy_id.in_(data.roles),
                vacancy_cost_coverage.c.available_at <= data.cutoff,
            )
            .order_by(vacancy_cost_coverage.c.revision.desc())
        ).mappings(),
        "vacancy_id",
    )
    return expenses, coverage


def _role_activities(db, data, timing):
    facts = [item for records in timing.values() for item in records]
    by_event = {
        item["source_event_id"]: item for item in facts if item["source_event_id"]
    }
    outcomes = _latest(
        db.execute(
            select(outcome)
            .where(
                outcome.c.application_id.in_(data.apps),
                outcome.c.available_at <= data.cutoff,
            )
            .order_by(outcome.c.revision.desc())
        ).mappings(),
        "application_id",
    )
    contacts = _group(
        db.execute(
            select(candidate_interaction).where(
                candidate_interaction.c.application_id.in_(data.apps),
                candidate_interaction.c.available_at <= data.cutoff,
            )
        ).mappings(),
        "application_id",
    )
    by_role = defaultdict(list)
    starts, reports = {}, {}
    for key, app in data.apps.items():
        rows = [
            by_event[item["id"]] for item in data.events[key] if item["id"] in by_event
        ]
        offers = []
        started = None
        for row in rows:
            revocation = (
                Fact(_datetime(row["revoked_at"]), _datetime(row["revoked_at"]))
                if row["revoked_at"]
                else None
            )
            if row["kind"] == "offer_accepted":
                offers.append(Offer(row["id"], _fact(row), revocation))
            if row["kind"] == "started" and (
                not row["revoked_at"] or row["revoked_at"] > data.cutoff
            ):
                started = _fact(row)
                starts[key] = row
        role = data.roles[app["vacancy_id"]]
        observed = outcomes.get(key)
        quality = None
        if (
            observed
            and started
            and observed["started_on"]
            == started.occurred_at.astimezone(data.zone).date()
        ):
            measured = measured_quality(observed, role["role_family"])
            reports[key] = measured
            if measured["quality"] is not None:
                quality = QualityObservation(
                    measured["quality"], _datetime(observed["available_at"])
                )
        valid_offers = [
            offer.offer_id
            for offer in offers
            if not offer.revocation
            or offer.revocation.available_at > data.query.cutoff_at
        ]
        by_role[app["vacancy_id"]].append(
            ApplicationActivity(
                key,
                tuple(_fact(item) for item in contacts[key]),
                tuple(offers),
                started,
                valid_offers[-1] if started and valid_offers else None,
                quality,
            )
        )
    return by_role, starts, reports


def _vacancies(db, data, timing, activities):
    expenses, coverage = _cost_inputs(db, data)
    records = []
    for key, role in data.roles.items():
        opened, closed = _administrative(timing[key])
        bound = coverage.get(key)
        cover_fact = None
        if bound and bound["covered_through"]:
            when = _datetime(bound["available_at"])
            through = _domestic_day(bound["covered_through"], data.zone, time.max)
            cover_fact = Fact(min(through, when), when)
        records.append(
            Vacancy(
                key,
                role["role_family"],
                role["seniority"] or "",
                opened,
                closed,
                tuple(activities[key]),
                tuple(expenses[key]),
                cover_fact,
            )
        )
    return records


FUNNEL_OBSERVATIONS = "Этапы отдельных заявок"
VOLUME_OBSERVATIONS = "Отдельные отклики"
VOLUME_CLOSINGS = "Отдельные закрытия"


def _application_observations(data, metric):
    if not 0 < len(data.cohort) < 30:
        return []
    rows = []
    for key in sorted(
        data.cohort, key=lambda item: (data.apps[item]["applied_at"], item)
    ):
        if metric == "funnel":
            reached = {
                row["to_stage"]
                for row in data.events[key]
                if row["event_type"] in TRANSITIONS
            }
            rows.extend(
                _series(
                    stage,
                    1,
                    1,
                    group=FUNNEL_OBSERVATIONS,
                    stage=stage,
                    application_id=key,
                )
                for stage in STAGES
                if stage in reached
            )
        else:
            day = data.day(data.apps[key]["applied_at"]).isoformat()
            rows.append(
                _series(day, 1, 1, group=VOLUME_OBSERVATIONS, application_id=key)
            )
    return rows


def _funnel(db, data):
    entries = Counter()
    reached = Counter()
    eligible = Counter()
    advanced = Counter()
    optional = {"screening", "assessment", "interview"}
    versions = {
        (row["vacancy_id"], row["version"]): set(row["applicable_stages"])
        for row in db.execute(
            select(vacancy_requirements).where(
                vacancy_requirements.c.vacancy_id.in_(data.roles)
            )
        ).mappings()
    }
    stages = Counter(data.stages[key] for key in data.cohort & data.active)
    for key in data.cohort:
        landed = [
            row["to_stage"]
            for row in data.events[key]
            if row["event_type"] in TRANSITIONS
        ]
        reached.update(set(landed))
        entries.update(landed)
        row = data.events[key][-1]
        applicable = versions[(row["vacancy_id"], row["requirements_version"])]
        landed_set = set(landed)
        path = [
            stage
            for stage in STAGES[:6]
            if stage not in optional or stage in applicable or stage in landed_set
        ]
        for previous, next_stage in zip(path, path[1:], strict=False):
            if previous in landed_set:
                eligible[next_stage] += 1
                advanced[next_stage] += next_stage in landed_set
    count = len(data.cohort)
    return (
        [
            _series(stage, value, count, group=group, stage=stage)
            for group, values in (
                ("Достигли этапа", reached),
                ("Переходы", entries),
                ("На этапе на дату среза", stages),
            )
            for stage in STAGES
            for value in (values[stage],)
        ]
        + [
            _series(
                stage,
                reached[stage] / count if count else None,
                count,
                group="Доля от всех заявок",
                unit="share",
                stage=stage,
            )
            for stage in STAGES
        ]
        + [
            _series(
                stage,
                advanced[stage] / eligible[stage] if eligible[stage] else None,
                advanced[stage],
                denominator=eligible[stage],
                group="Конверсия с предыдущего применимого этапа",
                unit="share",
                stage=stage,
            )
            for stage in STAGES[1:6]
        ]
    )


def _volumes(data, timing):
    period_end = min(data.query.until, data.as_of + timedelta(days=1))
    days = max(0, (period_end - data.query.from_day).days)
    by_month = days > 93

    def bucket(day):
        return day.isoformat()[:7] if by_month else day.isoformat()

    applications = Counter(
        bucket(data.day(data.apps[key]["applied_at"])) for key in data.cohort
    )
    closing_events = sorted(
        (row["occurred_at"], vacancy_id)
        for vacancy_id, records in timing.items()
        for row in records
        if row["kind"] == "closed" and _period(data.day(row["occurred_at"]), data.query)
    )
    closings = Counter(bucket(data.day(when)) for when, _ in closing_events)
    if not applications and not closings:
        return []
    buckets = sorted(
        {bucket(data.query.from_day + timedelta(days=offset)) for offset in range(days)}
    )
    summary = [
        _series(key, values[key], values[key], group=group)
        for key in buckets
        for group, values in (
            ("Отклики", applications),
            ("Закрытия вакансий", closings),
        )
    ]
    if data.query.metric == "volume" and 0 < len(closing_events) < 30:
        summary.extend(
            _series(
                data.day(when).isoformat(),
                1,
                1,
                group=VOLUME_CLOSINGS,
                vacancy_id=key,
                vacancy_title=data.roles[key]["title"],
            )
            for when, key in closing_events
        )
    return summary


def _durations(data):
    grouped = defaultdict(list)
    rows = []
    cutoff = data.query.cutoff_at.astimezone(data.zone)
    for key in sorted(data.cohort):
        events = [row for row in data.events[key] if row["event_type"] in TRANSITIONS]
        for start, end in zip(events, events[1:], strict=False):
            days = (data.day(end["occurred_at"]) - data.day(start["occurred_at"])).days
            stage = start["to_stage"]
            if days >= 0 and stage not in TERMINAL:
                grouped[stage].append(days)
                rows.append(
                    _series(
                        key,
                        days,
                        1,
                        stage=stage,
                        group="Отдельные заявки",
                        application_id=key,
                    )
                )
        stage = data.stages[key]
        if key in data.active and stage not in TERMINAL and events:
            last = _datetime(events[-1]["occurred_at"]).astimezone(data.zone)
            elapsed = max(0.0, (cutoff - last).total_seconds() / 86_400)
            rows.append(
                _series(
                    key,
                    elapsed,
                    1,
                    stage=stage,
                    group="Текущие заявки",
                    application_id=key,
                    last_activity_at=last.isoformat(),
                )
            )
    return [
        value
        for stage in STAGES
        for value in _summary(stage, summarize(grouped[stage]))
    ] + rows


def _match_scores(db, data):
    snapshots = _latest(
        db.execute(
            select(application_match_snapshot)
            .where(
                application_match_snapshot.c.application_id.in_(
                    data.cohort & data.active
                ),
                application_match_snapshot.c.created_at <= data.cutoff,
            )
            .order_by(application_match_snapshot.c.created_at.desc())
        ).mappings(),
        "application_id",
    )
    scores = {}
    for key, row in snapshots.items():
        active_version = data.events[key][-1]["requirements_version"]
        score = row["result"]["score"]
        if active_version == row["requirements_version"] and score is not None:
            scores[key] = score
    return scores


def _matching(db, data):
    scores = _match_scores(db, data)
    bins = Counter(min(int(score * 5), 4) for score in scores.values())
    rows = [
        _series(
            f"{index * 20}–{(index + 1) * 20}%",
            bins[index],
            len(scores),
            group="Сохранённые сопоставления",
        )
        for index in range(5)
    ] + [
        _series(
            "Оценка отсутствует",
            len(data.cohort & data.active) - len(scores),
            len(data.cohort & data.active),
        )
    ]

    cohort = data.cohort & data.active
    if 0 < len(cohort) < 30:
        rows.extend(
            _series(
                "Сохранённая оценка",
                scores.get(key),
                int(key in scores),
                group="Наблюдения по заявкам",
                application_id=key,
                unit="share",
            )
            for key in sorted(cohort)
        )
    return rows


def _vacancy_comparison(db, data, timing, activities):
    applications = _group((data.apps[key] for key in data.cohort), "vacancy_id")
    active_stages = _group(
        (
            {"vacancy_id": data.apps[key]["vacancy_id"], "stage": data.stages[key]}
            for key in data.cohort & data.active
        ),
        "vacancy_id",
    )
    scores = _match_scores(db, data)
    matches = defaultdict(list)
    for key, score in scores.items():
        matches[data.apps[key]["vacancy_id"]].append(score)
    requirements = _latest(
        db.execute(
            select(vacancy_requirements)
            .where(
                vacancy_requirements.c.vacancy_id.in_(data.roles),
                vacancy_requirements.c.available_at <= data.cutoff,
            )
            .order_by(vacancy_requirements.c.version.desc())
        ).mappings(),
        "vacancy_id",
    )
    rows = []
    roles = sorted(
        _vacancies(db, data, timing, activities),
        key=lambda role: (
            -len(applications[role.vacancy_id]),
            data.roles[role.vacancy_id]["title"].casefold(),
            role.vacancy_id,
        ),
    )
    for vacancy_data in roles:
        key = vacancy_data.vacancy_id
        role = data.roles[key]
        criteria = requirements[key]["criteria"] if key in requirements else []
        experience = [
            item["minimum_months"]
            for item in criteria
            if item["kind"] == "experience"
            and item["mandatory"]
            and item.get("minimum_months") is not None
        ]
        measure = vacancy_measures(
            vacancy_data, data.query.cutoff_at, timezone=data.zone.key
        )
        salary_currency = role["salary_currency"]
        salary_factor = 10 ** minor_digits(salary_currency) if salary_currency else 1
        steps = Counter(item["stage"] for item in active_stages[key])
        metrics = [
            (
                "vacancy_responses",
                len(applications[key]),
                len(applications[key]),
                "count",
                "Отклики",
            ),
            *[
                (stage, steps[stage], sum(steps.values()), "count", "Текущие этапы")
                for stage in STAGES
            ],
            (
                "vacancy_match",
                median(matches[key]) if matches[key] else None,
                len(matches[key]),
                "share",
                "Соответствие",
            ),
            (
                "vacancy_required",
                sum(item["mandatory"] for item in criteria),
                len(criteria),
                "count",
                "Требования",
            ),
            (
                "vacancy_optional",
                sum(not item["mandatory"] for item in criteria),
                len(criteria),
                "count",
                "Требования",
            ),
            (
                "vacancy_experience",
                max(experience) / 12 if experience else None,
                len(experience),
                "years",
                "Требуемый опыт",
            ),
            (
                "vacancy_salary_min",
                None
                if role["salary_min_minor"] is None
                else role["salary_min_minor"] / salary_factor,
                int(role["salary_min_minor"] is not None),
                salary_currency or "money",
                "Оплата",
            ),
            (
                "vacancy_salary_max",
                None
                if role["salary_max_minor"] is None
                else role["salary_max_minor"] / salary_factor,
                int(role["salary_max_minor"] is not None),
                salary_currency or "money",
                "Оплата",
            ),
            (
                "vacancy_duration",
                measure.time_to_fill_days,
                int(measure.time_to_fill_days is not None),
                "days",
                "Срок заполнения",
            ),
            (
                "vacancy_cost",
                None
                if measure.cost_rub_minor is None
                else measure.cost_rub_minor / 100,
                int(measure.cost_rub_minor is not None),
                "RUB",
                "Учтённые затраты",
            ),
        ]
        rows.extend(
            _series(
                metric,
                value,
                n,
                group=group,
                unit=unit,
                vacancy_id=key,
                vacancy_title=role["title"],
            )
            for metric, value, n, unit, group in metrics
        )
    for vacancy_data in roles:
        key = vacancy_data.vacancy_id
        cohort = applications[key]
        if len(cohort) >= 30:
            continue
        rows.extend(
            _series(
                data.day(app["applied_at"]).isoformat(),
                scores.get(app["id"]),
                1,
                group="Заявки по вакансиям",
                unit="share",
                vacancy_id=key,
                vacancy_title=data.roles[key]["title"],
                application_id=app["id"],
                **(
                    {"stage": data.stages[app["id"]]}
                    if app["id"] in data.active
                    else {}
                ),
            )
            for app in sorted(cohort, key=lambda row: (row["applied_at"], row["id"]))
        )
    return rows


def _skills(db, data):
    by_version = {
        (row["vacancy_id"], row["version"]): row["criteria"]
        for row in db.execute(
            select(vacancy_requirements).where(
                vacancy_requirements.c.vacancy_id.in_(data.roles)
            )
        ).mappings()
    }
    proof = application_criterion_evidence
    rows = db.execute(
        select(proof)
        .where(
            proof.c.application_id.in_(data.cohort & data.active),
            proof.c.created_at <= data.cutoff,
        )
        .order_by(proof.c.created_at.desc(), proof.c.id.desc())
    ).mappings()
    evidence = {}
    for row in rows:
        evidence.setdefault(
            (row["application_id"], row["requirements_version"], row["criterion_key"]),
            row["status"],
        )
    counts = defaultdict(Counter)
    active = data.cohort & data.active
    observations = []
    status_labels = {
        "confirmed": "Подтверждено",
        "partial": "Частично",
        "unmet": "Не выполнено",
        "unknown": "Нужно проверить",
    }
    for key in sorted(active):
        role = data.apps[key]["vacancy_id"]
        version = data.events[key][-1]["requirements_version"]
        for criterion in by_version.get((role, version), ()):
            if criterion["kind"] == "skill":
                status = evidence.get((key, version, criterion["key"]), "unknown")
                counts[(role, criterion["label"])][status] += 1
                if len(active) < 30:
                    observations.append(
                        _series(
                            f"{criterion['label']} · {status_labels[status]}",
                            1,
                            1,
                            group="Навыки отдельных заявок",
                            application_id=key,
                            vacancy_id=role,
                            vacancy_title=data.roles[role]["title"],
                        )
                    )
    return [
        _series(
            label,
            values[status],
            sum(values.values()),
            group=status,
            vacancy_id=role,
            vacancy_title=data.roles[role]["title"],
        )
        for (role, label), values in sorted(counts.items())
        for status in ("confirmed", "partial", "unmet", "unknown")
    ] + observations


def _observed(data, starts, reports):
    cohort = {
        key
        for key, row in starts.items()
        if key in data.filtered and _period(data.day(row["occurred_at"]), data.query)
    }
    outcomes = (
        "quality",
        "performance",
        "retention_12m",
        "adaptation",
        "ramp_up_speed",
    )
    result = []
    for key in outcomes:
        values = [
            reports[app][key]
            for app in cohort
            if app in reports and reports[app][key] is not None
        ]
        result.append(
            _series(key, summarize(values).mean, len(values), denominator=len(cohort))
        )
    retained_observations = next(
        row["records"] for row in result if row["key"] == "retention_12m"
    )
    unobserved = len(cohort) - retained_observations
    if 0 < len(cohort) < 30:
        for app in sorted(cohort, key=lambda key: (starts[key]["occurred_at"], key)):
            observations = reports.get(app, {})
            result.extend(
                _series(
                    key,
                    observations.get(key),
                    int(observations.get(key) is not None),
                    group="Наблюдения по заявкам",
                    application_id=app,
                )
                for key in outcomes
            )
    result.append(
        _series(
            "retention_incomplete",
            unobserved / len(cohort) if cohort else None,
            unobserved,
            denominator=len(cohort),
        )
    )
    return result, len(cohort)


def _operations(db, data, timing, activities):
    q = data.query
    roles = _vacancies(db, data, timing, activities)
    cohort = [
        role
        for role in roles
        if role.closed
        and _period(role.closed.occurred_at.astimezone(data.zone).date(), q)
    ]
    quality = closed_cohort(
        roles, q.from_day, q.until, q.cutoff_at, timezone=data.zone.key
    )
    measures = [
        (role, vacancy_measures(role, q.cutoff_at, timezone=data.zone.key))
        for role in cohort
    ]
    if q.metric == "cost_per_hire":
        rows = [
            _series(
                "Стоимость найма",
                float(quality.cost_per_hire_rub)
                if quality.cost_per_hire_rub is not None
                else None,
                quality.covered_confirmed_start_count,
                denominator=quality.covered_confirmed_start_count,
            ),
            _series(
                "Учтённые расходы",
                quality.covered_cost_rub_minor / 100
                if quality.covered_vacancy_count
                else None,
                quality.covered_vacancy_count,
            ),
        ] + _summary("Расходы по вакансии", quality.vacancy_cost_rub)
        rows.extend(
            _series(
                data.roles[role.vacancy_id]["title"],
                measure.cost_rub_minor / 100
                if measure.cost_rub_minor is not None
                else None,
                measure.confirmed_starts,
                group="Закрытые вакансии",
                vacancy_id=role.vacancy_id,
            )
            for role, measure in measures
        )
        covered = {
            role.vacancy_id: role
            for role, measure in measures
            if measure.cost_rub_minor is not None
        }
        sources = {
            row["id"]: row["values"]["source"]
            for row in historical_expenses(db, covered, data.cutoff)
        }
        channel_totals = Counter()
        channel_lines = Counter()
        for role in covered.values():
            for expense in role.expenses:
                converted = _converted_rub_minor(expense, q.cutoff_at, data.zone)
                if converted is not None:
                    channel = sources[expense.expense_id]
                    channel_totals[channel] += converted
                    channel_lines[channel] += 1
        rows.extend(
            _series(
                channel,
                amount / 100,
                channel_lines[channel],
                group="Расходы по источникам",
            )
            for channel, amount in sorted(channel_totals.items())
        )
        return rows, "RUB", quality.covered_confirmed_start_count, len(cohort)
    if q.metric == "time_to_fill":
        rows = _summary("Срок заполнения", quality.time_to_fill)
        rows.extend(
            _series(
                data.roles[role.vacancy_id]["title"],
                measure.time_to_fill_days,
                int(measure.time_to_fill_days is not None),
                group="Закрытые вакансии",
                vacancy_id=role.vacancy_id,
            )
            for role, measure in measures
        )
        return rows, "days", quality.time_to_fill.n, len(cohort)
    selected = [
        (key, days)
        for _, measure in measures
        for key, days in measure.times_to_hire.items()
        if key in data.filtered
    ]
    stats = summarize(days for _, days in selected if days is not None)
    return (
        _summary("Срок найма", stats)
        + [
            _series(key, days, 1, group="Заявки", application_id=key)
            for key, days in selected
        ],
        "days",
        stats.n,
        len(selected),
    )


def staffing_reference(db, query, vacancy_id, role_family, seniority):
    history = AnalyticsData(db, query, all_roles=True)
    facts = _load_timing(db, history)
    staff, _, _ = _role_activities(db, history, facts)
    pool = _vacancies(db, history, facts, staff)
    return efficiency_reference(
        pool,
        role_family,
        seniority,
        query.cutoff_at,
        timezone=history.zone.key,
        exclude_vacancy_id=vacancy_id,
    )


def _efficiency(db, query, data, activities, timing):
    if not query.vacancy_id or str(query.vacancy_id) not in data.roles:
        return [_series("Выберите вакансию", None, 0)]
    (target,) = _vacancies(db, data, timing, activities)
    estimate = vacancy_measures(target, query.cutoff_at, timezone=data.zone.key)
    reference = staffing_reference(
        db, query, target.vacancy_id, target.role_family, target.seniority
    )
    computed = efficiency(
        estimate.quality,
        Decimal(estimate.cost_rub_minor).scaleb(-2)
        if estimate.cost_rub_minor is not None
        else None,
        estimate.time_to_fill_days,
        reference,
    )
    return [
        _series(
            "Индекс эффективности",
            computed.score,
            estimate.quality_n,
            group="E",
            unit="share",
            reason=computed.reason,
        ),
        _series(
            "Качество состоявшихся наймов",
            estimate.quality,
            estimate.quality_n,
            unit="share",
        ),
        _series(
            "Расходы",
            estimate.cost_rub_minor / 100
            if estimate.cost_rub_minor is not None
            else None,
            1,
            unit="RUB",
        ),
        _series(
            "Дни до первого принятого оффера",
            estimate.time_to_fill_days,
            1,
            unit="days",
        ),
        _series(
            "Медиана расходов базы",
            float(reference.cost_rub) if reference else None,
            reference.n if reference else 0,
            unit="RUB",
        ),
        _series(
            "Медиана срока базы",
            reference.days if reference else None,
            reference.n if reference else 0,
            unit="days",
        ),
    ]


def _scenarios(query: AnalyticsQuery):
    scenario = query.scenario
    scope = (scenario.segment, query.from_day, query.until, "RUB", scenario.hires)
    result = compare_scenarios(
        Scenario(*scope, **scenario.baseline.model_dump()),
        Scenario(*scope, **scenario.comparison.model_dump()),
        system_cost=scenario.system_cost_rub,
    )
    units = {
        "cost_delta": "RUB",
        "duration_delta": "days",
        "quality_delta": "share",
        "cost_relative_pct": "percent",
        "duration_relative_pct": "percent",
        "quality_relative_pct": "percent",
        "savings": "RUB",
        "roi_pct": "percent",
    }
    return [
        _series(
            key,
            float(value) if value is not None else None,
            scenario.hires,
            unit=units[key],
        )
        for key, value in asdict(result).items()
    ]


def _model_quality(query):
    directory, checksum, model, unavailable = active_model()
    if unavailable:
        return [], None, "Утверждённая оценка модели недоступна."
    if query.model_version and query.model_version != model["version"]:
        return [], model["dataset"], "Для выбранной версии нет утверждённой оценки."
    if query.vacancy_id or query.source or query.seniority:
        return (
            [],
            model["dataset"],
            "Итоговая оценка не содержит локальных вакансий и таких срезов.",
        )
    report = evaluation_report(directory, checksum)
    labels = {
        "match": "Сопоставление",
        "screening": "Первичный отбор",
        "assessment": "Тестирование",
        "interview": "Интервью",
        "offer": "Оффер",
    }
    selected_stage = "match" if query.stage == "new" else query.stage
    series = []
    for stage, label in labels.items():
        if selected_stage and selected_stage != stage:
            continue
        record = report["stages"][stage]
        if query.role_family:
            metrics = record["by_role_family"].get(query.role_family, {})
        else:
            metrics = {
                name: target["metrics"] for name, target in record["targets"].items()
            }
        for target, statistic, title in (
            ("P", "mae", "MAE результативности P"),
            ("V", "mae", "MAE скорости выхода на KPI V"),
            ("Q", "mae", "MAE качества Q"),
            ("Q", "interval_coverage", "Охват диапазона Q"),
            ("A", "brier", "Brier адаптации A"),
            ("A", "calibration_error", "ECE адаптации A"),
            ("R12", "brier", "Brier удержания R12"),
            ("R12", "calibration_error", "ECE удержания R12"),
        ):
            row = metrics.get(target)
            if row and row.get(statistic) is not None:
                series.append(
                    _series(
                        title,
                        row[statistic],
                        row["evaluated_n"],
                        group=label,
                        unit="share",
                    )
                )
    note = (
        f"Модель {model['version']} · набор {model['dataset']} · разбиение {report['fold']} · выпуск генератора {model['dataset']}. "
        "Период локального профиля не меняет состав тестовой выборки."
    )
    return series, model["dataset"], note


def _validate_period(query):
    if query.until <= query.from_day or (query.until - query.from_day).days > 3660:
        raise ApiError(
            422,
            "invalid_reporting_period",
            "Выберите период от одного дня до десяти лет.",
        )
    if micros(query.cutoff_at) > now_micros():
        raise ApiError(422, "invalid_cutoff", "Дата среза не может быть в будущем.")


def aggregate(db, query):
    _validate_period(query)
    data = AnalyticsData(db, query)
    timing = _load_timing(db, data)
    unit, denominator, records = "count", None, len(data.cohort)
    reason = None
    origin, dataset_version = "local", None
    if query.metric == "funnel":
        series, denominator = (
            _funnel(db, data) + _application_observations(data, "funnel"),
            records,
        )
    elif query.metric == "volume":
        series = _volumes(data, timing) + _application_observations(data, "volume")
    elif query.metric == "stage_duration":
        series, unit = _durations(data), "days"
    elif query.metric == "match_distribution":
        series = _matching(db, data)
    elif query.metric == "skill_coverage":
        series = _skills(db, data)
    elif query.metric == "vacancy_comparison":
        activities, _, _ = _role_activities(db, data, timing)
        series = _vacancy_comparison(db, data, timing, activities)
        unit = "mixed"
    elif query.metric == "model_quality":
        series, dataset_version, reason = _model_quality(query)
        unit, origin = "share", "synthetic"
        records = max((entry["records"] for entry in series), default=0)
    elif query.metric == "scenario_effect":
        origin, unit = "scenario", "mixed"
        if query.scenario:
            series, records = _scenarios(query), query.scenario.hires
            reason = "Сценарное сравнение на заданных исходных значениях."
        else:
            series, reason = [], "Для расчёта нужны два сопоставимых сценария."
    else:
        activities, starts, outcomes = _role_activities(db, data, timing)
        if query.metric == "overview":
            series = [
                _series("Заявки", records, records),
                _series(
                    "Уникальные кандидаты",
                    len({data.apps[key]["candidate_id"] for key in data.cohort}),
                    records,
                ),
                _series(
                    "Подтверждённые выходы",
                    sum(
                        key in data.filtered
                        and _period(data.day(row["occurred_at"]), query)
                        for key, row in starts.items()
                    ),
                    len(starts),
                ),
                _series(
                    "Закрытия вакансий",
                    sum(
                        row["value"]
                        for row in _volumes(data, timing)
                        if row["group"] == "Закрытия вакансий"
                    ),
                    len(data.roles),
                ),
            ]
        elif query.metric == "outcomes":
            series, denominator = _observed(data, starts, outcomes)
            records, unit = denominator, "share"
        elif query.metric == "efficiency":
            series, unit = _efficiency(db, query, data, activities, timing), "mixed"
        else:
            series, unit, denominator, records = _operations(
                db, data, timing, activities
            )
    return {
        "definition_version": metric_definitions()["version"],
        "query": query.model_dump(by_alias=True, mode="json", exclude_none=True),
        "unit": unit,
        "denominator": denominator,
        "records": records,
        "data_origin": origin,
        "dataset_version": dataset_version,
        "series": series,
        "timezone": data.zone.key,
        "reason": reason,
    }


@router.post("")
def query_analytics(request: Request, body: AnalyticsQuery):
    with engine_for(request).connect() as db:
        return aggregate(db, body)


@router.post("/jobs", status_code=202)
def enqueue_analytics(
    request: Request, body: AnalyticsQuery, idempotency_key: IdempotencyKey
):
    _validate_period(body)
    return _queue(request).enqueue(
        "analytics_report", idempotency_key, body.model_dump(by_alias=True, mode="json")
    )


def run_analytics_report(execution: JobExecution, inputs: dict):
    if not execution.progress(0, 1):
        return {}
    with execution.engine.connect() as db:
        report = aggregate(db, AnalyticsQuery.model_validate(inputs))
    if execution.progress(1, 1):
        execution.finish({"report": report})
    return {}


@router.get("/export")
def export_report(
    request: Request,
    format: Literal["csv", "png", "pdf"],
    query: Annotated[str, Query(max_length=8192)],
    title: Annotated[str, Query(min_length=1, max_length=120)] = "Подбор персонала",
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
    chart_group: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
):
    try:
        body = AnalyticsQuery.model_validate_json(query)
    except ValidationError:
        raise ApiError(422, "invalid_report", "Проверьте параметры отчёта.") from None
    with engine_for(request).connect() as db:
        result = aggregate(db, body)
    if chart_group is not None:
        rows = [row for row in result["series"] if row.get("group") == chart_group]
        if chart_group == "Динамика по датам" and body.metric == "volume":
            rows = [
                row
                for row in result["series"]
                if row["group"] in {"Отклики", "Закрытия вакансий"}
            ]
        elif (
            chart_group == "Распределение соответствия"
            and body.metric == "match_distribution"
        ):
            rows = [row for row in result["series"] if not row.get("application_id")]
        elif chart_group == "Медианы этапов" and body.metric == "stage_duration":
            rows = [row for row in result["series"] if row["key"] == "median"]
        aggregate_chart = chart_group == {
            "funnel": "Достигли этапа",
            "volume": "Динамика по датам",
            "match_distribution": "Распределение соответствия",
            "stage_duration": "Медианы этапов",
        }.get(body.metric)
        small_cohort_groups = {
            "funnel": FUNNEL_OBSERVATIONS,
            "volume": VOLUME_OBSERVATIONS,
            "stage_duration": "Отдельные заявки",
            "match_distribution": "Наблюдения по заявкам",
            "skill_coverage": "Навыки отдельных заявок",
            "outcomes": "Наблюдения по заявкам",
            "time_to_fill": "Закрытые вакансии",
            "time_to_hire": "Заявки",
            "cost_per_hire": "Закрытые вакансии",
        }
        if body.metric == "vacancy_comparison":
            pagination_rows = (
                (row for row in result["series"] if row["key"] == "vacancy_responses")
                if chart_group == "Заявки по вакансиям"
                else rows
            )
            ids = list(dict.fromkeys(row["vacancy_id"] for row in pagination_rows))
            selected = set(ids[page * 10 : (page + 1) * 10])
            selected_rows = [row for row in rows if row["vacancy_id"] in selected]
            if not selected_rows:
                raise ApiError(
                    422, "invalid_report", "Эта страница сравнения недоступна."
                )
            result = result | {
                "records": (
                    len(selected_rows)
                    if chart_group == "Заявки по вакансиям"
                    else len(selected)
                ),
                "series": selected_rows,
            }
        elif rows and page == 0 and aggregate_chart:
            result = result | {"series": rows}
        elif (
            rows
            and page == 0
            and (
                chart_group == small_cohort_groups.get(body.metric)
                or (body.metric == "stage_duration" and chart_group == "Текущие заявки")
                or (body.metric == "volume" and chart_group == VOLUME_CLOSINGS)
            )
            and (
                body.metric
                in {
                    "match_distribution",
                    "skill_coverage",
                    "outcomes",
                    "funnel",
                    "volume",
                }
                or (body.metric == "stage_duration" and chart_group == "Текущие заявки")
                or result["records"] < 30
            )
        ):
            result = result | {"series": rows}
        else:
            raise ApiError(422, "invalid_report", "Выбранный график недоступен.")
    data = (
        csv_report(result)
        if format == "csv"
        else image_report(
            result,
            title,
            format,
            0 if chart_group else page,
            whole_png=chart_group is not None,
            volume_trend=body.metric == "volume" and chart_group == "Динамика по датам",
        )
    )
    return Response(
        data,
        media_type={"csv": "text/csv", "pdf": "application/pdf", "png": "image/png"}[
            format
        ],
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f"attachment; filename=prism-report.{format}",
        },
    )
