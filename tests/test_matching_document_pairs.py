import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
pytest.importorskip("pyarrow")
pytest.importorskip("matplotlib")
pytest.importorskip("torch")

from ml.evaluation.model_charts import ranking_chart  # noqa: E402
from ml.evaluation.prediction import vacancy_ndcg, vacancy_ranking_curve  # noqa: E402
from ml.modeling import matching_pairs  # noqa: E402


def test_document_pair_selection_keeps_unresolved_requirements_out_of_the_negative_class(
    monkeypatch, tmp_path
):
    rows = {
        "categorical": np.array([[2], [4], [5], [3]]),
        "text_keys": np.array([[b"v", b"a"], [b"v", b"b"], [b"v", b"c"], [b"v", b""]]),
        "vacancy_id": np.array([b"v"] * 4),
        "role_family": np.array([b"installation"] * 4),
    }
    monkeypatch.setattr(
        matching_pairs,
        "load_stage",
        lambda *_: (rows, {"categorical_features": ["mandatory_evidence"]}),
    )
    config = {
        "checkpoint": "match",
        "evidence_relevance": {"confirmed": 1.0, "partial": 0.5, "mismatch": 0.0},
        "positive_evidence": "confirmed",
    }
    cohort = matching_pairs._cohort(
        tmp_path,
        "train",
        config,
        {"confirmed": 2, "mismatch": 3, "needs_verification": 4, "partial": 5},
    )
    np.testing.assert_array_equal(cohort.target, [1, 0])
    np.testing.assert_array_equal(cohort.relevance, [1.0, 0.5])
    assert cohort.coverage["complete_text_pairs"] == 3
    assert cohort.coverage["known_evidence"] == 3
    assert cohort.coverage["usable_pairs"] == 2


def test_batched_ranking_matches_per_vacancy_ranking_with_ties():
    y = np.array([1.0, 0.5, 0.0, 1.0, 0.0, 1.0])
    scores = np.array([0.3, 0.3, 0.2, 0.2, 0.3, 0.1])
    groups = np.array(["v1", "v1", "v2", "v2", "v2", "single"])
    curve = vacancy_ranking_curve(y, scores, groups, cutoffs=(1, 3, 5))
    for k in (1, 3, 5):
        legacy = vacancy_ndcg(
            dict(enumerate(y)), dict(enumerate(scores)), dict(enumerate(groups)), k=k
        )
        assert curve["ndcg"][str(k)] == pytest.approx(legacy["ndcg"], abs=1e-12)
        assert curve["evaluated_vacancies"] == legacy["evaluated_vacancies"]


def test_ranking_chart_keeps_numeric_cutoff_order_after_json_serialization(tmp_path):
    original = tmp_path / "original"
    restored = tmp_path / "restored"
    original.mkdir()
    restored.mkdir()
    scores = {"1": 0.5, "3": 0.7, "10": 0.8}
    ranking_chart(
        original / "ranking.svg",
        {"method": {"ndcg": scores, "evaluated_vacancies": 12}},
    )
    ranking_chart(
        restored / "ranking.svg",
        {"method": {"ndcg": dict(sorted(scores.items())), "evaluated_vacancies": 12}},
    )
    assert (original / "ranking.svg").read_bytes() == (
        restored / "ranking.svg"
    ).read_bytes()
