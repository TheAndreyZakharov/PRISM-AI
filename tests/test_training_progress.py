import io
import json
import sys
from collections import Counter
from itertools import product

import pytest

pytest.importorskip("rich")
pytest.importorskip("torch")
pytest.importorskip("pyarrow")

from rich.console import Console  # noqa: E402

from ml.training import full_run  # noqa: E402
from ml.training.events import PREFIX  # noqa: E402
from ml.training.progress import Progress, Step  # noqa: E402


def test_dashboard_schedule_matches_the_frozen_comparison(tmp_path, monkeypatch):
    protocol = full_run.read_yaml(full_run.PROTOCOL_FILE)
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "files": {
                    "train": {
                        stage: {"rows": 100, "observed_target_counts": [30, 40]}
                        for stage in protocol["checkpoints"]
                    }
                }
            }
        )
    )
    paths = dict(full_run.DATASETS["synthetic-v1"])
    paths["stages"] = tmp_path
    paths["vectors"] = tmp_path / "vectors"
    paths["preprocessors"] = tmp_path / "preprocessors.json"
    steps = full_run.schedule(tmp_path / "run", protocol, paths, "cpu")
    assert Counter(step.mode for step in steps) == {
        "pipeline": 9,
        "classical": 100,
        "neural": 100,
    }
    assert {step.artifact for step in steps if step.mode == "classical"} == {
        f"classical/{stage}-{target}-{family}"
        for stage, target, family in product(
            protocol["checkpoints"],
            protocol["application_targets"],
            protocol["comparison"]["classical"],
        )
    }
    assert {step.artifact for step in steps if step.mode == "neural"} == {
        f"neural/{origin}-{stage}-{family}-Q-{seed}"
        for (origin, family), stage, seed in product(
            (
                ("potential", "multitask_ft_transformer"),
                ("observed", "multitask_ft_transformer"),
                ("potential", "ft_transformer"),
                ("potential", "mlp"),
            ),
            protocol["checkpoints"],
            protocol["seeds"],
        )
    }
    assert steps[-1].artifact == "report"
    assert all("--stop-after" not in step.command for step in steps)
    assert all(
        step.command[step.command.index("--device") + 1] == "cpu"
        for step in steps
        if "--device" in step.command
    )


def test_progress_consumes_a_quiet_subprocess_and_writes_final_files(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TERM", "xterm-256color")
    source = """
import json
import sys
import time
from pathlib import Path
from ml.training.events import emit

emit("Epoch", 1, 100, seconds=2, train_loss=0.8, validation_loss=0.7)
time.sleep(1.1)
artifact = Path(sys.argv[-1])
artifact.mkdir(parents=True)
(artifact / "manifest.json").write_text(json.dumps({
    "family": "mlp", "stage": "match", "label_origin": "potential",
    "targets": ["Q"], "seed": 1, "device": "cpu", "training_rows": 10,
    "validation_rows": 5, "best_epoch": 1, "best_validation_loss": 0.7,
    "validation_metrics": {"Q": {"mae": 0.1}}, "records": [{"epoch": 1}],
}))
print("fixture completed", flush=True)
"""
    step = Step(
        "MLP fixture",
        (sys.executable, "-c", source),
        "neural/model",
        "neural",
        "MLP",
        "match",
        10,
    )
    (tmp_path / "inputs.json").write_text(
        json.dumps({"dataset_version": "synthetic-v2"})
    )
    terminal = io.StringIO()
    progress = Progress(
        tmp_path,
        (step,),
        console=Console(file=terminal, force_terminal=True, width=100, height=32),
    )
    with (
        (tmp_path / "training.log").open("a") as log,
        (tmp_path / ".lock").open("a") as lock,
    ):
        with progress.live:
            full_run.execute(step, progress, log, lock.fileno())
    assert "Эпоха 1/100" in terminal.getvalue()
    assert "val loss 0.7" in terminal.getvalue()
    assert "fixture completed" in (tmp_path / "training.log").read_text()
    state = progress.refresh(force=True, status="completed")
    output = progress.write_summary(state, {}, {}, {}, {})
    assert output.name == "summary.md"
    assert "MLP fixture" in output.read_text()
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["percent_complete"] == 100
    assert summary["tasks"][0]["model"]["validation_metrics"]["Q"]["mae"] == 0.1
    assert summary["tasks"][0]["seconds"] >= 1
    resumed = Progress(tmp_path, (step,), plain=True)
    assert resumed.done == {step.artifact}
    assert resumed.started_at == summary["started_at"]
    assert resumed.elapsed() >= state["active_seconds"] - 0.01


def test_progress_forecasts_only_after_measurements_and_keeps_interrupted_state(
    tmp_path,
):
    first = Step("First", (), "classical/one", "classical", "XGBoost", "match", 100)
    second = Step(
        "Second", (), "classical/two", "classical", "XGBoost", "assessment", 50
    )
    (tmp_path / "inputs.json").write_text(
        json.dumps({"dataset_version": "synthetic-v1"})
    )
    progress = Progress(tmp_path, (first, second), plain=True)
    assert progress.snapshot("running")["eta_seconds"] is None
    progress.done.add(first.artifact)
    progress.seconds[first.artifact] = 300
    assert progress.snapshot("running")["eta_seconds"] == 150
    progress.start(second)
    for done in (1, 2):
        progress.accept(
            PREFIX
            + json.dumps({"phase": "Optuna", "done": done, "total": 30, "seconds": 5})
        )
    state = progress.refresh(force=True, status="interrupted")
    assert state["current_phase_eta_seconds"] == pytest.approx(140, abs=1)
    assert state["tasks"][1]["status"] == "interrupted"
    assert json.loads((tmp_path / "progress.json").read_text())["current"]["done"] == 2
