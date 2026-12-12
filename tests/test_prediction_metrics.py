import math
from random import Random

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ml.evaluation.prediction import (  # noqa: E402
    binary_metrics,
    paired_stage_comparison,
    predictive_spread,
    regression_metrics,
    vacancy_leader_changes,
    vacancy_ndcg,
)
from ml.evaluation.quality import Survival  # noqa: E402
from ml.evaluation.survival import survival_metrics  # noqa: E402


def test_regression_and_binary_report_coverage_and_unavailable_metrics():
    result = regression_metrics(
        [1, 2, 3, None],
        [1, 4, None, 0],
        lower=[1, 3, None, None],
        upper=[1, 5, None, None],
    )
    assert result["eligible_n"] == 3 and result["evaluated_n"] == 2
    assert result["prediction_coverage"] == pytest.approx(2 / 3)
    assert (result["mae"], result["rmse"], result["r2"]) == pytest.approx(
        (1, math.sqrt(2), -7)
    )
    assert result["interval_coverage"] == 0.5
    assert regression_metrics([1, 1], [1, 2])["r2"] is None

    classification = binary_metrics([0, 1, 1], [0.1, 0.9, None])
    assert classification["positives"] == classification["negatives"] == 1
    assert classification["brier"] == pytest.approx(0.01)
    assert (
        classification["roc_auc"]
        == classification["pr_auc"]
        == classification["average_precision"]
        == 1.0
    )
    assert classification["calibration_error"] == pytest.approx(0.1)
    assert binary_metrics([0, 0], [0.1, 0.3])["roc_auc"] is None
    with pytest.raises(ValueError, match="probabilities"):
        binary_metrics([0], [1.4])


def test_vacancy_ranking_and_paired_stage_changes():
    ranking = vacancy_ndcg(
        {"a": 2, "b": 0, "c": 1, "d": 0},
        {"a": 1, "b": 0, "c": 1},
        {"a": "v1", "b": "v1", "c": "v2", "d": "v2"},
    )
    assert ranking["ndcg"] == 1 and ranking["evaluated_vacancies"] == 1
    assert ranking["skipped"]["incomplete_predictions"] == 1
    ties = vacancy_ndcg({"a": 2, "b": 0}, {"a": 0.5, "b": 0.5}, {"a": "v", "b": "v"})
    assert 0 < ties["ndcg"] < 1

    outcomes = {"a": 0, "b": 1, "c": 1}
    previous = {"a": 1, "b": 0, "c": 0}
    current = {"b": 1, "a": 0}
    comparison = paired_stage_comparison(
        outcomes, previous, current, clusters={"a": "one", "b": "two"}, resamples=20
    )
    assert comparison["mae_delta"] == 1 and comparison["paired_n"] == 2
    assert comparison["current"]["prediction_coverage"] == pytest.approx(2 / 3)
    assert comparison["current_paired"]["prediction_coverage"] == 1
    assert comparison["interval_95"] == [1, 1]
    assert predictive_spread([{"a": i} for i in range(5)]) == {
        "a": pytest.approx(math.sqrt(2.5))
    }


def test_vacancy_leader_changes_handles_exact_ties_and_single_applications():
    # The first vacancy changes from a two-way tie to one of its previous leaders.
    reference = np.array([0.8, 0.8, 0.2, 0.9, 0.3, 0.5, 0.5, 0.9])
    candidate = np.array([0.7, 0.8, 0.3, 0.4, 0.9, 0.7, 0.7, 0.1])
    vacancies = np.array([1, 1, 1, 2, 2, 3, 3, 4])
    expected = {
        "compared_vacancies": 3,
        "single_application_vacancies": 1,
        "changed_leader_set": 2,
        "disjoint_leader_sets": 1,
        "changed_leader_set_fraction": 2 / 3,
    }
    assert vacancy_leader_changes(reference, candidate, vacancies) == expected
    assert (
        vacancy_leader_changes(reference[::-1], candidate[::-1], vacancies[::-1])
        == expected
    )
    assert (
        vacancy_leader_changes(reference[-1:], candidate[-1:], vacancies[-1:])[
            "changed_leader_set_fraction"
        ]
        is None
    )
    with pytest.raises(ValueError, match="aligned finite scores"):
        vacancy_leader_changes(np.array([np.nan]), candidate[-1:], vacancies[-1:])


def test_survival_support_counts_and_hand_computed_ipcw_brier():
    small = survival_metrics([Survival(2, True), Survival(8, False)], [1, 0])
    assert (
        small["concordance_index"] is None
        and small["reason"] == "insufficient_events_or_censoring"
    )
    outcomes = [Survival(2, True)] * 100 + [Survival(8, False)] * 100
    training = [
        Survival(2, True),
        Survival(4, False),
        Survival(8, True),
        Survival(10, False),
    ]
    curves = [[0.2, 0.1]] * 100 + [[0.8, 0.4]] * 100
    report = survival_metrics(
        outcomes,
        [1] * 100 + [0] * 100,
        training_history=training,
        horizons=[5, 9],
        survival_probabilities=curves,
    )
    assert report["concordance_index"] == 1 and report["comparable_pairs"] == 10_000
    assert report["time_dependent_brier"][0]["brier"] == pytest.approx(0.05)
    assert report["time_dependent_brier"][1]["reason"] == "outside_follow_up_support"


def test_survival_tied_times_and_risks_match_explicit_pairs():
    rng = Random(42)
    outcomes = [Survival(rng.randrange(9), i < 110) for i in range(220)]
    risks = [rng.randrange(6) / 10 for _ in outcomes]
    pairs = 0
    correct = 0
    for i, left in enumerate(outcomes):
        if left.event:
            for j, right in enumerate(outcomes):
                if left.days < right.days or (
                    left.days == right.days and not right.event
                ):
                    pairs += 1
                    correct += 0.5 if risks[i] == risks[j] else int(risks[i] > risks[j])
    value = survival_metrics(outcomes, risks)
    assert value["comparable_pairs"] == pairs
    assert value["concordance_index"] == pytest.approx(correct / pairs)
