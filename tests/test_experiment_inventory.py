import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("optuna")
pytest.importorskip("pyarrow")
pytest.importorskip("sklearn")

from ml.evaluation.prediction import binary_metrics  # noqa: E402
from ml.modeling.experiment_inventory import _verify_epochs, _verify_metrics  # noqa: E402


def test_audit_replays_observed_outcomes_and_checks_role_metrics():
    actual = [0, 1, None]
    scores = np.asarray([0.25, 0.75, 0.5], dtype=np.float32)
    roles = np.asarray([b"installation", b"service", b"trainee"])
    metrics = binary_metrics(actual, scores)
    by_role = {
        role.decode(): binary_metrics([outcome], [score])
        for role, outcome, score in zip(roles, actual, scores, strict=True)
    }
    labels = np.asarray(actual, dtype=float)
    _verify_metrics(labels, scores, metrics, by_role, roles, "brier", "offer/R12")
    by_role["service"]["brier"] = 0.1
    with pytest.raises(ValueError, match="Stored brier.*offer/R12/service"):
        _verify_metrics(labels, scores, metrics, by_role, roles, "brier", "offer/R12")


def test_audit_rejects_a_checkpoint_improvement_after_patience_runs_out():
    def record(epoch, loss):
        return {
            "epoch": epoch,
            "validation_loss": loss,
            "train_loss": 0.1,
            "seconds": 1,
        }

    history = [record(i, loss) for i, loss in enumerate([0.6, 0.4, 0.5, 0.5], 1)]
    manifest = {"records": history, "best_epoch": 2, "best_validation_loss": 0.4}
    settings = {"max_epochs": 5, "early_stopping_patience": 2}
    _verify_epochs(manifest, settings, "offer")
    history.append(record(5, 0.3))
    manifest.update(best_epoch=5, best_validation_loss=0.3)
    with pytest.raises(ValueError, match="continued past early stopping"):
        _verify_epochs(manifest, settings, "offer")
