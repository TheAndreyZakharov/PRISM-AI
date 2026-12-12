"""Resolve synthetic training references from facts available at exact cutoffs."""

from collections.abc import Iterable, Iterator
from datetime import datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

import numpy as np

from ml.evaluation.definitions import add_months, local_date, metric_definitions, utc
from ml.evaluation.recruiting import (
    Reference,
    Vacancy,
    VacancyMeasures,
    _reference_from_measures,
    vacancy_measures,
)


def _states(
    vacancy: Vacancy,
) -> Iterator[tuple[datetime, datetime | None, VacancyMeasures]]:
    coverage = vacancy.cost_coverage
    offers = [
        offer for application in vacancy.applications for offer in application.offers
    ]
    if coverage is None or not any(offer.acceptance is not None for offer in offers):
        return
    if any(expense.currency != "RUB" for expense in vacancy.expenses):
        raise ValueError("The synthetic history requires expenses recorded in RUB.")
    facts = [
        vacancy.opened,
        vacancy.closed,
        *(application.start for application in vacancy.applications),
        *(fact for offer in offers for fact in (offer.acceptance, offer.revocation)),
        *(expense.fact for expense in vacancy.expenses),
    ]
    visible_from = utc(coverage.available_at)
    changes = sorted(
        {
            visible_from,
            *(
                utc(fact.available_at)
                for fact in facts
                if fact is not None and fact.available_at > visible_from
            ),
        }
    )
    for start, end in pairwise([*changes, None]):
        values = vacancy_measures(vacancy, start)
        if values.cost_rub_minor is not None and values.time_to_fill_days is not None:
            yield start, end, values


class TrainingReference:
    """Index only usable valuation intervals from the synthetic training ledger."""

    def __init__(self, vacancies: Iterable[Vacancy]):
        definitions = metric_definitions()
        self.zone = ZoneInfo(definitions["calendar"]["synthetic_release_timezone"])
        self.lookback = definitions["efficiency"]["reference_lookback_calendar_months"]
        self.vacancy_ids: set[str] = set()
        self.entries: list[tuple[Vacancy, VacancyMeasures]] = []
        starts, ends, filled, fill_dates = [], [], [], []
        for vacancy in vacancies:
            if vacancy.partition != "train" or vacancy.vacancy_id in self.vacancy_ids:
                raise ValueError(
                    "Efficiency history requires distinct training vacancies."
                )
            self.vacancy_ids.add(vacancy.vacancy_id)
            for start, end, values in _states(vacancy):
                accepted = utc(values.first_effective_acceptance)
                starts.append(start.replace(tzinfo=None))
                ends.append(end.replace(tzinfo=None) if end else None)
                filled.append(accepted.replace(tzinfo=None))
                fill_dates.append(local_date(accepted, self.zone))
                self.entries.append((vacancy, values))
        self.starts = np.asarray(starts, dtype="datetime64[us]")
        self.ends = np.asarray(ends, dtype="datetime64[us]")
        self.filled = np.asarray(filled, dtype="datetime64[us]")
        self.fill_dates = np.asarray(fill_dates, dtype="datetime64[D]")

    def at(
        self, role_family: str, seniority: str, cutoff: datetime
    ) -> Reference | None:
        instant = np.datetime64(utc(cutoff).replace(tzinfo=None), "us")
        earliest = add_months(local_date(cutoff, self.zone), -self.lookback)
        indices = np.flatnonzero(
            (self.starts <= instant)
            & (np.isnat(self.ends) | (self.ends > instant))
            & (self.filled < instant)
            & (self.fill_dates >= np.datetime64(earliest, "D"))
        )
        return _reference_from_measures(
            [self.entries[index] for index in indices], role_family, seniority
        )
