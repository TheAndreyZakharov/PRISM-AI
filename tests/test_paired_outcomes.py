import pytest

pytest.importorskip("sklearn")

from ml.evaluation.paired_outcomes import paired_checkpoint_metrics  # noqa: E402
from ml.evaluation.prediction import paired_stage_comparison  # noqa: E402


def test_binary_transition_keeps_coverage_distinct_and_bootstraps_the_pair():
    actual = {"a": 0, "b": 1, "c": 1, "unobserved": None}
    previous = {"a": 0.9, "b": 0.1, "unobserved": 0.4}
    current = {"a": 0.1, "b": 0.9, "c": 0.3, "unobserved": 0.5}
    result = paired_checkpoint_metrics(
        actual, previous, current, kind="binary", resamples=100, seed=3
    )
    assert result["previous"]["prediction_coverage"] == pytest.approx(2 / 3)
    assert result["current"]["prediction_coverage"] == 1
    assert result["paired_n"] == 2
    assert result["previous_paired"]["brier"] == pytest.approx(0.81)
    assert result["current_paired"]["brier"] == pytest.approx(0.01)
    changes = result["improvements"]
    for metric in ("brier", "calibration_error"):
        assert changes[metric]["delta"] == pytest.approx(0.8)
        assert changes[metric]["interval_95"] == pytest.approx([0.8, 0.8])
        assert changes[metric]["valid_bootstrap_draws"] == 100
    assert changes["pr_auc"]["delta"] == pytest.approx(0.75)
    assert changes["pr_auc"]["direction"] == "current_minus_previous"
    assert 1 < changes["pr_auc"]["valid_bootstrap_draws"] < 100


def test_single_class_keeps_probability_errors_and_leaves_pr_auc_unavailable():
    result = paired_checkpoint_metrics(
        {"a": 0, "b": 0},
        {"a": 0.4, "b": 0.4},
        {"a": 0.2, "b": 0.2},
        kind="binary",
        resamples=30,
        seed=7,
    )
    assert result["improvements"]["brier"]["delta"] == pytest.approx(0.12)
    assert result["improvements"]["pr_auc"]["delta"] is None
    assert result["improvements"]["pr_auc"]["valid_bootstrap_draws"] == 0


def test_regression_transition_preserves_mae_and_compares_matched_rmse():
    actual = {"a": 0, "b": 1, "c": 0.5}
    previous = {"a": 0.4, "b": 0.6}
    current = {"a": 0.0, "b": 0.8, "c": 0.8}
    legacy = paired_stage_comparison(actual, previous, current, resamples=40, seed=8)
    result = paired_checkpoint_metrics(
        actual, previous, current, kind="regression", resamples=40, seed=8
    )
    assert result["improvements"]["mae"]["delta"] == legacy["mae_delta"]
    assert result["improvements"]["mae"]["interval_95"] == legacy["interval_95"]
    difference = 0.4 - (0.2**2 / 2) ** 0.5
    assert result["improvements"]["rmse"]["delta"] == pytest.approx(difference)
    assert result["improvements"]["rmse"]["interval_95"][0] <= difference
    assert result["improvements"]["rmse"]["interval_95"][1] >= difference
