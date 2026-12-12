from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

pytest.importorskip("numpy")

from ml.evaluation.definitions import Fact  # noqa: E402
from ml.evaluation.recruiting import (  # noqa: E402
    ApplicationActivity,
    Expense,
    Offer,
    Vacancy,
    efficiency_reference,
)
from ml.modeling.efficiency_history import TrainingReference  # noqa: E402


def _day(offset):
    return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=offset)


def _fact(happened, confirmed=None):
    return Fact(_day(happened), _day(happened if confirmed is None else confirmed))


def _vacancy(index, cost):
    return Vacancy(
        str(index),
        "installation",
        "senior",
        _fact(0),
        _fact(3),
        (
            ApplicationActivity(
                f"app-{index}", offers=(Offer(f"offer-{index}", _fact(1)),)
            ),
        ),
        (Expense(f"cost-{index}", cost, "RUB", _fact(2)),),
        _fact(3),
        "train",
    )


def test_history_matches_the_canonical_reference_at_delayed_event_boundaries():
    ordinary = [_vacancy(i, 10000 if i < 15 else 20000) for i in range(30)]
    changed = _vacancy(30, 15000)
    app = changed.applications[0]
    offer = replace(app.offers[0], revocation=_fact(8, 9))
    changed = replace(
        changed,
        applications=(
            replace(
                app,
                offers=(offer,),
                start=_fact(6, 10),
                starting_offer_id=offer.offer_id,
            ),
        ),
        expenses=(*changed.expenses, Expense("late-cost", 15000, "RUB", _fact(2, 7))),
    )
    ledger = [*ordinary, changed]
    history = TrainingReference(ledger)
    observed = []
    for day in (2, 3, 6, 7, 8, 9, 10, 365, 367):
        args = ("installation", "senior", _day(day))
        result = history.at(*args)
        assert result == efficiency_reference(
            ledger, *args, allowed_partitions=frozenset({"train"})
        )
        observed.append((result.cost_rub, result.n) if result else None)
    assert observed == [
        None,
        (Decimal(150), 31),
        (Decimal(150), 31),
        (Decimal(200), 31),
        (Decimal(200), 31),
        (Decimal(150), 30),
        (Decimal(200), 31),
        (Decimal(200), 31),
        None,
    ]


def test_history_rejects_other_partitions():
    with pytest.raises(ValueError, match="training vacancies"):
        TrainingReference([replace(_vacancy(0, 10000), partition="validation_select")])
