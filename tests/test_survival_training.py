import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("pyarrow")

from ml.modeling.survival_models import cox_predict, fit_cox  # noqa: E402


def test_cox_model_handles_tied_exits_and_preserves_survival_order():
    features = np.asarray([[0.0], [0.0], [1.0], [1.0]])
    days = np.asarray([3.0, 4.0, 1.0, 1.0])
    exits = np.asarray([True, False, True, True])
    model = fit_cox(features, days, exits)
    assert model["exit_days"] == [1.0, 3.0]
    risk, survival = cox_predict(model, features, (0, 1, 3))
    np.testing.assert_allclose(survival[:, 0], 1.0)
    assert risk[2] > risk[0]
    assert survival[2, -1] < survival[0, -1]
    assert np.all(np.diff(survival, axis=1) <= 0)
