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
from ml.modeling.stage_data import PARTITIONS, PROTOCOL_FILE
from ml.text.embeddings import CONFIG, RECEIPT, verify_model
from ml.training.progress import Progress, Step, print_status

LOCAL = ROOT / ".local/d3"
DATASETS = {
    "synthetic-v1": {
        "release": ROOT / "data/synthetic/v1",
        "stages": LOCAL / "stage-data-v1",
        "vectors": LOCAL / "e5-cache-v1",
        "preprocessors": ROOT / ".local/d1/preprocessing-v1-final/preprocessors.json",
    },
    "synthetic-v2": {
        "release": ROOT / "data/synthetic/v2",
        "stages": LOCAL / "stage-data-v2",
        "vectors": LOCAL / "e5-cache-v2",
        "preprocessors": ROOT / ".local/d1/preprocessing-v2/preprocessors.json",
    },
}
ARCHITECTURE = ROOT / "data/config/neural_architecture_v1.yml"
SEARCH = ROOT / "data/config/classical_search_v1.yml"
ACTIVE_RELEASE = DATASETS["synthetic-v1"]["release"]


def verify_files(root: Path, files) -> None:
    for name, sha256 in files:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or digest(path) != sha256:
            raise ValueError(f"Unverified input: {path}")


def preflight(dataset: str) -> dict:
    global ACTIVE_RELEASE
    paths = DATASETS[dataset]
    release_root = paths["release"]
    release_path = release_root / "manifest.json"
    if not release_path.is_file():
        raise ValueError(
            f"Dataset {dataset} is not built. Run ./scripts/build_dataset.sh --dataset {dataset} first."
        )
    release = json.loads(release_path.read_text())
    if release.get("dataset_version") != dataset:
        raise ValueError(f"Selected release path does not contain {dataset}.")
    ACTIVE_RELEASE = release_root
    child_env = os.environ | {"PRISM_DATASET_PATH": str(release_root)}
    verify_model(read_yaml(CONFIG))
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    print(
        f"Training device selected by this project environment: {device}.", flush=True
    )
    stages, vectors = paths["stages"], paths["vectors"]
    preprocessors = paths["preprocessors"]

    def prepare(command, output, description):
        if output.exists():
            raise ValueError(
                f"Incomplete local {description} exists at {output}; preserve it and use a new dataset run ID."
            )
        print(f"Preparing {description} for {dataset}…", flush=True)
        subprocess.run(command, cwd=ROOT, env=child_env, check=True)

    if dataset != "synthetic-v1":
        if not preprocessors.is_file():
            prepare(
                [
                    sys.executable,
                    "-m",
                    "ml.features.fit_release",
                    "--output",
                    preprocessors.parent,
                ],
                preprocessors.parent,
                "stage preprocessors",
            )
        if not (stages / "manifest.json").is_file():
            prepare(
                [
                    sys.executable,
                    "-m",
                    "ml.modeling.stage_data",
                    "--output",
                    stages,
                    "--preprocessors",
                    preprocessors,
                ],
                stages,
                "training stage matrices",
            )
        if not (vectors / "manifest.json").is_file():
            if vectors.exists():
                command = [
                    sys.executable,
                    "-m",
                    "ml.text.cache",
                    "--output",
                    vectors,
                    "--device",
                    device,
                    "--resume",
                ]
                print(f"Resuming local text cache for {dataset}…", flush=True)
                subprocess.run(command, cwd=ROOT, env=child_env, check=True)
            else:
                prepare(
                    [
                        sys.executable,
                        "-m",
                        "ml.text.cache",
                        "--output",
                        vectors,
                        "--device",
                        device,
                    ],
                    vectors,
                    "local text vectors",
                )

    stage_manifest = json.loads((stages / "manifest.json").read_text())
    vector_manifest = json.loads((vectors / "manifest.json").read_text())
    preprocess_manifest = json.loads(
        (preprocessors.parent / "manifest.json").read_text()
    )
    protocol = read_yaml(PROTOCOL_FILE)
    release_hash = digest(release_path)
    if (
        stage_manifest.get("dataset_version", "synthetic-v1") != dataset
        or stage_manifest["release_sha256"] != release_hash
        or stage_manifest["preprocessors_sha256"] != digest(preprocessors)
        or stage_manifest["protocol_sha256"] != digest(PROTOCOL_FILE)
        or vector_manifest["manifest_sha256"] != release_hash
        or vector_manifest["weight_receipt_sha256"] != digest(RECEIPT)
        or set(stage_manifest["files"]) != set(PARTITIONS)
        or preprocess_manifest["release_manifest_sha256"] != release_hash
        or preprocess_manifest["preprocessors_sha256"] != digest(preprocessors)
    ):
        raise ValueError(
            "The selected release, preprocessors and text cache do not match."
        )
    for fold in PARTITIONS:
        stages = stage_manifest["files"][fold]
        if (
            set(stages) != set(protocol["checkpoints"])
            or stages["match"]["rows"]
            != (release["settings"]["population.partition"][fold])
        ):
            raise ValueError(f"Incomplete comparison cohort: {fold}")
        verify_files(
            release_root,
            (
                (item["path"], item["sha256"])
                for item in release["files"][fold].values()
            ),
        )
        verify_files(
            paths["stages"],
            ((item["path"], item["sha256"]) for item in stages.values()),
        )
    verify_files(
        paths["vectors"],
        ((name, item["sha256"]) for name, item in vector_manifest["files"].items()),
    )
    return {
        "protocol_sha256": digest(PROTOCOL_FILE),
        "dataset": dataset,
        "dataset_version": release["dataset_version"],
        "dataset_manifest_sha256": release_hash,
        "preprocessors_sha256": digest(preprocessors),
        "architecture_sha256": digest(ARCHITECTURE),
        "search_sha256": digest(SEARCH),
        "stage_data_sha256": digest(paths["stages"] / "manifest.json"),
        "embedding_cache_sha256": digest(paths["vectors"] / "manifest.json"),
        "torch": str(torch.__version__),
        "device": device,
    }


def schedule(run: Path, protocol: dict, paths: dict, device: str) -> tuple[Step, ...]:
    python = (sys.executable, "-m")
    data = ("--data", paths["stages"])
    baselines = run / "baselines"
    vacancy = run / "vacancy"
    cohort = json.loads((paths["stages"] / "manifest.json").read_text())["files"][
        "train"
    ]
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
        ("potential", "multitask_ft_transformer", "MTL FT · potential", device),
        ("observed", "multitask_ft_transformer", "MTL FT · observed", device),
        ("potential", "ft_transformer", "FT-Transformer", device),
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
                paths["vectors"],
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
                paths["vectors"],
                "--preprocessors",
                paths["preprocessors"],
            ),
            "matching-documents",
        ),
        Step(
            "Professional evidence matching",
            (*python, "ml.modeling.matching_validation", "--device", device),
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
            env=os.environ
            | {
                "PRISM_TRAINING_EVENTS": "1",
                "PRISM_DATASET_PATH": str(ACTIVE_RELEASE),
            },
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
    parser.add_argument("--dataset", choices=tuple(DATASETS), default="synthetic-v1")
    parser.add_argument("--run-id")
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
    run_id = args.run_id or (
        "fresh-v1" if args.dataset == "synthetic-v1" else "fresh-v2"
    )
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", run_id):
        parser.error("Run IDs require lowercase letters, digits and hyphens.")
    parent = LOCAL / "training-runs"
    run = parent / run_id
    if parent.resolve() != parent or run.resolve() != run:
        parser.error("The run directory must remain inside the D3 workspace.")
    try:
        if args.status:
            print_status(run)
            return
        protocol = read_yaml(PROTOCOL_FILE)
        paths = DATASETS[args.dataset]
        inputs = preflight(args.dataset)
        steps = schedule(run, protocol, paths, inputs["device"])
        if args.check_only:
            print(
                f"Verified {args.dataset} development inputs; selected device: {inputs['device']}."
            )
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
