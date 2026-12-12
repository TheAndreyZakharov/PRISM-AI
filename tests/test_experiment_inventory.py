import json
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("optuna")
pytest.importorskip("pyarrow")
pytest.importorskip("sklearn")

from ml.evaluation.prediction import binary_metrics  # noqa: E402
from ml.modeling import development_report, full_baselines  # noqa: E402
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


def test_report_publication_rolls_back_when_the_index_cannot_be_replaced(
    tmp_path, monkeypatch
):
    staged = tmp_path / ".local" / "reports" / "run.partial-test" / "run"
    destination = tmp_path / "reports" / "models" / "training" / "run"
    staged.mkdir(parents=True)
    destination.parent.mkdir(parents=True)
    index = tmp_path / "reports" / "index.md"
    original = "# Reports\n\n## D3 — Training\n\n## D4 — Calibration\n"
    index.write_text(original, encoding="utf-8")
    (staged / "index.md").write_text("# Complete report\n", encoding="utf-8")

    def cannot_replace_index(self, target):
        assert target == index
        assert destination.is_dir()
        raise OSError("index unavailable")

    with monkeypatch.context() as guard:
        guard.setattr(Path, "replace", cannot_replace_index)
        with pytest.raises(OSError, match="index unavailable"):
            development_report._publish_report(staged, destination, index)
    assert index.read_text(encoding="utf-8") == original
    assert staged.is_dir() and not destination.exists()

    development_report._publish_report(staged, destination, index)
    assert not staged.exists()
    assert (destination / "index.md").read_text(
        encoding="utf-8"
    ) == "# Complete report\n"
    text = index.read_text(encoding="utf-8")
    assert text.index("(models/training/run/index.md)") < text.index("## D4")


def test_observed_baselines_fit_only_available_labels_for_each_head(
    tmp_path, monkeypatch
):
    protocol = full_baselines.read_yaml(full_baselines.PROTOCOL_FILE)
    protocol["checkpoints"] = ["match"]
    protocol["application_targets"] = {
        key: protocol["application_targets"][key] for key in ("P", "R12")
    }
    metadata = {"category_sizes": [], "target_columns": ["R12", "P"]}
    outcomes = {
        "train": [[0, np.nan], [1, 0.4], [1, 0.8], [np.nan, 1.0]],
        "validation_select": [[0, 0.5], [1, np.nan], [np.nan, 0.7]],
    }

    def load_stage(_, fold, stage):
        assert stage == "match"
        labels = np.asarray(outcomes[fold])
        rows = len(labels)
        return {
            "observed": labels,
            "numeric": np.arange(rows).reshape(rows, 1),
            "missing": np.zeros((rows, 1)),
            "categorical": np.empty((rows, 0), dtype=int),
        }, metadata

    monkeypatch.setattr(full_baselines, "read_yaml", lambda _: protocol)
    monkeypatch.setattr(full_baselines, "load_stage", load_stage)
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    output = tmp_path / "observed"
    full_baselines.run(tmp_path, output, label_origin="observed")
    result = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert result["label_origin"] == "observed"
    assert set(result["results"]) == {
        f"match/{target}/{family}"
        for target in ("P", "R12")
        for family in ("dummy", "linear")
    }
    for row in result["results"].values():
        assert row["train_rows"] == 3
        assert row["validation_rows"] == row["metric"]["eligible_n"] == 2
    assert result["results"]["match/P/dummy"]["metric"]["mae"] == pytest.approx(0.2)
    assert result["results"]["match/R12/dummy"]["metric"]["brier"] == pytest.approx(
        5 / 18
    )
