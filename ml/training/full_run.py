"""Run the frozen D3 development comparison in one resumable local queue."""

import argparse
import fcntl
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

import torch

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.stage_data import PARTITIONS, PROTOCOL_FILE, _release_inputs
from ml.text.embeddings import CONFIG, RECEIPT, verify_model

LOCAL = ROOT / ".local/d3"
STAGES = LOCAL / "stage-data-v1"
VECTORS = LOCAL / "e5-cache-v1"
PREPROCESSORS = ROOT / ".local/d1/preprocessing-v1-final/preprocessors.json"
ARCHITECTURE = ROOT / "data/config/neural_architecture_v1.yml"
SEARCH = ROOT / "data/config/classical_search_v1.yml"


class Step(NamedTuple):
    name: str
    command: tuple[str | Path, ...]
    artifact: str | None = None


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


def schedule(run: Path) -> tuple[Step, ...]:
    python = (sys.executable, "-m")
    data = ("--data", STAGES)
    baselines = run / "baselines"
    classical = run / "classical"
    neural = run / "neural"
    vacancy = run / "vacancy"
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
        Step(
            "Classical studies and refits",
            ("/bin/bash", "scripts/train_classical.sh", STAGES, classical),
        ),
        Step(
            "Direct quality MLP comparisons on CPU",
            ("/bin/bash", "scripts/train_mlp.sh", STAGES, VECTORS, neural),
        ),
        Step(
            "FT-Transformer and multitask comparisons on Metal",
            ("/bin/bash", "scripts/train_neural.sh", STAGES, VECTORS, neural, "mps"),
        ),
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
                classical,
                "--neural",
                neural,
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


def execute(step: Step, run: Path, log, lock_fd: int) -> None:
    output = run / step.artifact if step.artifact else None
    if output and output.exists():
        return
    provisional = None
    command = step.command
    if output:
        provisional = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=run))
        command = (*command, "--output", provisional / output.name)
    print(f"\n{step.name}", flush=True)
    print(f"\n{step.name}", file=log, flush=True)
    with subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        pass_fds=(lock_fd,),
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            log.write(line)
            log.flush()
        if code := process.wait():
            raise subprocess.CalledProcessError(code, process.args)
    if provisional and output:
        (provisional / output.name).rename(output)
        provisional.rmdir()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        parser.error("Run IDs require lowercase letters, digits and hyphens.")
    parent = LOCAL / "training-runs"
    run = parent / args.run_id
    if parent.resolve() != parent or run.resolve() != run:
        parser.error("The run directory must remain inside the D3 workspace.")
    steps = schedule(run)
    try:
        inputs = preflight()
        if args.check_only:
            print("Verified development inputs and Apple Metal.")
            for index, step in enumerate(steps, 1):
                print(f"{index}. {step.name}")
            return
        run.mkdir(parents=True, exist_ok=True)
        with (run / ".lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            receipt = run / "inputs.json"
            if receipt.exists():
                if json.loads(receipt.read_text()) != inputs:
                    raise ValueError("Use a new run ID after changing training inputs.")
            else:
                provisional = receipt.with_suffix(".partial")
                write_json(provisional, inputs)
                provisional.replace(receipt)
            with (run / "training.log").open("a", encoding="utf-8") as log:
                for step in steps:
                    execute(step, run, log, lock.fileno())
        print(f"Development comparison complete: {run / 'report'}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"PRISM-AI training: {error}") from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
