import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ml.data_generation.generator_evidence import load_evidence, resolve_settings  # noqa: E402
from ml.data_generation.generator_source_review import source_calibration  # noqa: E402
from ml.data_generation.source_probability_profiles import source_weights  # noqa: E402


def test_generator_settings_must_have_reviewed_evidence():
    evidence = load_evidence()
    settings = resolve_settings(
        evidence, ["population.release", "population.partition", "role.family"]
    )
    assert (
        sum(settings["population.partition"].values())
        == settings["population.release"]["applications"]
    )
    assert sum(settings["role.family"]["weights"].values()) == pytest.approx(1)
    with pytest.raises(ValueError, match="Unregistered generator inputs"):
        resolve_settings(evidence, ["funnel.invented_transition"])


def test_probability_weights_discount_sample_size_and_exclude_incompatible_inputs():
    profiles = [
        {"provenance": 1, "compatibility": 1, "n": 500},
        {"provenance": 0.5, "compatibility": 0.5, "n": 1500},
        {"provenance": 1, "compatibility": 0, "n": 100000},
    ]
    weights = source_weights(profiles)
    assert [row["weight"] for row in weights] == pytest.approx([8 / 11, 3 / 11, 0])
    assert source_weights(profiles[-1:])[0]["weight"] == 0


def test_source_calibration_uses_class_support_and_train_fallback():
    labels = np.asarray([0, 0, 1, 1])
    logits = np.asarray([-2.0, -0.5, 0.5, 2.0])
    evaluations = np.asarray([-1.0, 1.0])
    isotonic, p = source_calibration(labels, logits, evaluations, labels, 2)
    assert isotonic == "isotonic"
    assert 0 <= p[0] < p[1] <= 1
    platt, p = source_calibration(labels, logits, evaluations, labels, 3)
    assert platt == "platt"
    assert 0 < p[0] < p[1] < 1
    fallback, p = source_calibration(
        np.zeros(4, dtype=int), logits, evaluations, labels, 3
    )
    assert fallback == "train_profile_backoff"
    assert p.tolist() == [0.5, 0.5]
