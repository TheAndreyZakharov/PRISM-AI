"""Run the frozen D3 development comparison in one resumable local queue."""

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from itertools import product
from pathlib import Path

import torch

from ml.artifact_io import atomic_json
from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.stage_data import PARTITIONS, PROTOCOL_FILE, _release_inputs
from ml.text.embeddings import CONFIG, RECEIPT, verify_model
from ml.training.progress import Progress, Step, print_status

LOCAL = ROOT / ".local/d3"
STAGES = LOCAL / "stage-data-v1"
VECTORS = LOCAL / "e5-cache-v1"
PREPROCESSORS = ROOT / ".local/d1/preprocessing-v1-final/preprocessors.json"
ARCHITECTURE = ROOT / "data/config/neural_architecture_v1.yml"
SEARCH = ROOT / "data/config/classical_search_v1.yml"


def verify_files(root: Path, files) -> None:
    for name, sha256 in files:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or digest(path) != sha256:
            raise ValueError(f"Unverified input: {path}")


def preflight() -> dict:
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(release_path.read_text())
    stage_manifest = json.loads((STAGES / "manifest.json").read_text())
    vector_manifest = json.loads((VECTORS / "manifest.json").read_text())
    protocol = read_yaml(PROTOCOL_FILE)
    release_hash = digest(release_path)
    if (
        release["dataset_version"] != protocol["release"]
        or stage_manifest["release_sha256"] != release_hash
        or stage_manifest["preprocessors_sha256"] != digest(PREPROCESSORS)
        or stage_manifest["protocol_sha256"] != digest(PROTOCOL_FILE)
        or vector_manifest["manifest_sha256"] != release_hash
        or vector_manifest["weight_receipt_sha256"] != digest(RECEIPT)
        or set(stage_manifest["files"]) != set(PARTITIONS)
    ):
        raise ValueError("The release, preprocessors and text cache must match D3.")
    for fold in PARTITIONS:
        stages = stage_manifest["files"][fold]
        if (
            set(stages) != set(protocol["checkpoints"])
            or stages["match"]["rows"]
            != (release["settings"]["population.partition"][fold])
        ):
            raise ValueError(f"Incomplete comparison cohort: {fold}")
        _release_inputs(release, fold)
        verify_files(
            STAGES, ((item["path"], item["sha256"]) for item in stages.values())
        )
    verify_files(
        VECTORS,
        ((name, item["sha256"]) for name, item in vector_manifest["files"].items()),
    )
    verify_model(read_yaml(CONFIG))
    if not torch.backends.mps.is_available():
        raise ValueError("Apple Metal is unavailable in the project Python process.")
    return {
        "protocol_sha256": digest(PROTOCOL_FILE),
        "architecture_sha256": digest(ARCHITECTURE),
        "search_sha256": digest(SEARCH),
        "stage_data_sha256": digest(STAGES / "manifest.json"),
        "embedding_cache_sha256": digest(VECTORS / "manifest.json"),
        "torch": str(torch.__version__),
        "device": "mps",
    }


def schedule(run: Path, protocol: dict) -> tuple[Step, ...]:
    python = (sys.executable, "-m")
    data = ("--data", STAGES)
    baselines = run / "baselines"
    vacancy = run / "vacancy"
    cohort = json.loads((STAGES / "manifest.json").read_text())["files"]["train"]
    stages = tuple(reversed(protocol["checkpoints"]))
    seeds = protocol["seeds"]
    trees = (
        Step(
            f"{family} · {stage} · {target}",
            (
                *python,
                "ml",
                "train",
                "classical",
                *data,
                "--stage",
                stage,
                "--target",
                target,
                "--family",
                family,
            ),
            f"classical/{stage}-{target}-{family}",
            "classical",
            family,
            stage,
            cohort[stage]["rows"],
        )
        for stage, target, family in product(
            stages, protocol["application_targets"], protocol["comparison"]["classical"]
        )
    )
    neural_families = (
        ("potential", "mlp", "MLP", "cpu"),
        ("potential", "multitask_ft_transformer", "MTL FT · potential", "mps"),
        ("observed", "multitask_ft_transformer", "MTL FT · observed", "mps"),
        ("potential", "ft_transformer", "FT-Transformer", "mps"),
    )
    neural = (
        Step(
            f"{label} · {stage} · seed {seed}",
            (
                *(("/usr/bin/nice", "-n", "10") if device == "cpu" else ()),
                *python,
                "ml",
                "train",
                "neural",
                *data,
                "--vectors",
                VECTORS,
                "--stage",
                stage,
                "--family",
                family,
                "--target",
                "Q",
                "--seed",
                str(seed),
                "--device",
                device,
                "--label-origin",
                origin,
            ),
            f"neural/{origin}-{stage}-{family}-Q-{seed}",
            "neural",
            label,
            stage,
            cohort[stage]["rows"]
            if origin == "potential"
            else max(cohort[stage]["observed_target_counts"]),
        )
        for (origin, family, label, device), stage, seed in product(
            neural_families, stages, seeds
        )
    )
    return (
        Step(
            "Potential outcome baselines",
            (*python, "ml.modeling.full_baselines", *data),
            "baselines",
        ),
        Step(
            "Observed outcome baselines",
            (
                *python,
                "ml.modeling.full_baselines",
                *data,
                "--label-origin",
                "observed",
            ),
            "observed-baselines",
        ),
        Step(
            "Vacancy cost and time",
            (*python, "ml.modeling.vacancy_forecasts", *data),
            "vacancy",
        ),
        Step(
            "Retention survival models",
            (*python, "ml.modeling.survival_models", *data),
            "survival",
        ),
        Step(
            "Complete document matching",
            (
                *python,
                "ml.modeling.matching_pairs",
                *data,
                "--vectors",
                VECTORS,
                "--preprocessors",
                PREPROCESSORS,
            ),
            "matching-documents",
        ),
        Step(
            "Professional evidence matching",
            (*python, "ml.modeling.matching_validation", "--device", "mps"),
            "matching-evidence.json",
        ),
        Step(
            "Temporal model diagnostic",
            (*python, "ml.modeling.temporal_diagnostic"),
            "temporal.json",
        ),
        Step(
            "Quality weight sensitivity",
            (*python, "ml.modeling.stage_comparison", *data, "--baselines", baselines),
            "stage-comparison",
        ),
        *trees,
        *neural,
        Step(
            "Complete development report",
            (
                *python,
                "ml",
                "evaluate",
                "--run-id",
                run.name,
                *data,
                "--classical",
                run / "classical",
                "--neural",
                run / "neural",
                "--baselines",
                baselines,
                "--observed-baselines",
                run / "observed-baselines",
                "--vacancy",
                vacancy,
            ),
            "report",
        ),
    )


def execute(step: Step, progress: Progress, log, lock_fd: int) -> None:
    run = progress.run
    output = run / step.artifact
    provisional = None
    destination = output
    if step.mode == "pipeline":
        provisional = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=run))
        destination = provisional / output.name
    progress.start(step)
    print(f"\n{step.name}", file=log, flush=True)
    log_offset = log.tell()
    with (
        (run / "training.log").open("rb") as reader,
        subprocess.Popen(
            (*step.command, "--output", destination),
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=os.environ | {"PRISM_TRAINING_EVENTS": "1"},
            pass_fds=(lock_fd,),
        ) as process,
    ):
        reader.seek(log_offset)
        pending = b""
        while True:
            try:
                code = process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                code = None
            parts = (pending + reader.read()).split(b"\n")
            pending = parts.pop()
            for line in parts:
                progress.accept(line.decode("utf-8", errors="replace"))
            if code is not None:
                if pending:
                    progress.accept(pending.decode("utf-8", errors="replace"))
                if code:
                    raise subprocess.CalledProcessError(code, process.args)
                break
            progress.refresh()
    if provisional:
        destination.rename(output)
        provisional.rmdir()
    if not step.complete(run):
        raise ValueError(
            f"The training step did not produce its expected output: {step.name}"
        )
    progress.finish()


def publish_completed_report(run: Path) -> Path:
    """Index the verified aggregate report while retaining the resumable run."""
    from ml.modeling.development_report import REPORTS, _publish_report

    report = run / "report"
    manifest = json.loads((report / "manifest.json").read_text(encoding="utf-8"))
    verify_files(report, manifest["files"].items())
    destination = REPORTS / "models" / "training" / run.name
    if destination.is_dir():
        if digest(destination / "manifest.json") != digest(report / "manifest.json"):
            raise ValueError("A different published report already uses this run ID.")
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".report-") as work:
        staged = Path(work) / "report"
        shutil.copytree(report, staged)
        _publish_report(staged, destination, REPORTS / "index.md")
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="fresh-v1")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check-only", action="store_true", help="Verify inputs without training."
    )
    mode.add_argument(
        "--status", action="store_true", help="Show individual tasks without training."
    )
    parser.add_argument(
        "--plain", action="store_true", help="Log without the live terminal dashboard."
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        parser.error("Run IDs require lowercase letters, digits and hyphens.")
    parent = LOCAL / "training-runs"
    run = parent / args.run_id
    if parent.resolve() != parent or run.resolve() != run:
        parser.error("The run directory must remain inside the D3 workspace.")
    try:
        if args.status:
            print_status(run)
            return
        protocol = read_yaml(PROTOCOL_FILE)
        steps = schedule(run, protocol)
        inputs = preflight()
        if args.check_only:
            print("Verified development inputs and Apple Metal.")
            for mode in ("pipeline", "classical", "neural"):
                print(
                    f"{mode}: {sum(step.mode == mode for step in steps)} scheduled tasks"
                )
            return
        run.mkdir(parents=True, exist_ok=True)
        with (run / ".lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            receipt = run / "inputs.json"
            if receipt.exists():
                if json.loads(receipt.read_text()) != inputs:
                    raise ValueError("Use a new run ID after changing training inputs.")
            else:
                atomic_json(receipt, inputs)
            progress = Progress(run, steps, plain=args.plain)
            summary = run / "summary.md"
            if (
                len(progress.done) == len(steps)
                and summary.is_file()
                and (run / "summary.json").is_file()
            ):
                print(
                    f"Development comparison complete: {publish_completed_report(run)}"
                )
                print(f"Training summary: {summary}")
                return
            with (run / "training.log").open("a", encoding="utf-8") as log:
                with progress.live or nullcontext():
                    try:
                        progress.refresh(force=True)
                        for step in steps:
                            if step.artifact not in progress.done:
                                execute(step, progress, log, lock.fileno())
                        state = progress.snapshot("completed")
                        summary = progress.write_summary(
                            state,
                            inputs,
                            protocol,
                            read_yaml(ARCHITECTURE),
                            read_yaml(SEARCH),
                        )
                    except KeyboardInterrupt:
                        progress.refresh(force=True, status="interrupted")
                        raise
                    except Exception:
                        progress.refresh(force=True, status="failed")
                        raise
                    progress.refresh(force=True, status="completed")
        print(f"Development comparison complete: {publish_completed_report(run)}")
        print(f"Training summary: {summary}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"PRISM-AI training: {error}") from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
