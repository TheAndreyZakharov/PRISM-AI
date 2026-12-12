"""Run a resumable five-stage baseline benchmark on development data only."""

import argparse
import heapq
import json
import os
import platform
import resource
import tempfile
from datetime import datetime
from hashlib import sha256
from importlib.metadata import version
from itertools import product
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, encode, write_json
from ml.features.preprocessing import contract_sha256
from ml.features.release import DEFAULT_RELEASE, development_snapshots
from ml.training.baselines import (
    feature_columns,
    fit_baseline,
    input_matrix,
    measure,
    portable_predict,
    reference_predict,
)

PROTOCOL = ROOT / "data/config/model_protocol_v1.yml"
D1_REPORT = ROOT / "reports/models/preprocessing/v1/manifest.json"


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_atomic(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".partial-", delete=False
    ) as out:
        current = Path(out.name)
        out.write((encode(value) + "\n").encode("utf-8"))
        out.flush()
        os.fsync(out.fileno())
    current.replace(path)


def _hash(payload: dict) -> str:
    return "sha256:" + sha256(encode(payload).encode("utf-8")).hexdigest()


def _sample(
    partition: str, cutoff: datetime, stages: list, rows: int, seed: int
) -> dict:
    selected = {stage: [] for stage in stages}
    for snapshot in development_snapshots(DEFAULT_RELEASE, partition, cutoff):
        key = sha256(
            f"{seed}|{snapshot.stage}|{snapshot.application_id}".encode()
        ).digest()
        ranking = -int.from_bytes(key, "big")
        heap = selected[snapshot.stage]
        entry = (ranking, snapshot.application_id, snapshot)
        if len(heap) < rows:
            heapq.heappush(heap, entry)
        elif ranking > heap[0][0]:
            heapq.heapreplace(heap, entry)
    if any(len(heap) != rows for heap in selected.values()):
        raise ValueError(f"Too few rows for a comparable sample in {partition}.")
    return {
        stage: [entry[2] for entry in sorted(heap, reverse=True)]
        for stage, heap in selected.items()
    }


def _labels(partition: str, ids: set[str], targets: dict) -> dict:
    names = [rule["column"] for rule in targets.values()]
    source = pq.ParquetFile(DEFAULT_RELEASE / partition / "training_labels.parquet")
    selected = {}
    for batch in source.iter_batches(columns=["application_id", *names]):
        for row in batch.to_pylist():
            if row["application_id"] in ids:
                selected[row["application_id"]] = row
    if set(selected) != ids:
        raise ValueError(f"Missing labels in the selected {partition} sample.")
    return selected


def _verify(preprocessors: Path) -> tuple[dict, dict, dict, dict]:
    protocol = read_yaml(PROTOCOL)
    d1 = _json(D1_REPORT)
    manifest_file = DEFAULT_RELEASE / "manifest.json"
    release = _json(manifest_file)
    if (
        digest(manifest_file) != d1["release_manifest_sha256"]
        or digest(preprocessors) != d1["preprocessors_sha256"]
        or contract_sha256() != d1["feature_contract_sha256"]
        or protocol["release"] != release["dataset_version"]
        or protocol["phases"]
        != {
            "fitted_parameters": "train",
            "model_selection": "validation_select",
            "probability_calibration": "validation_calibration",
            "final_evaluation": "test",
        }
    ):
        raise ValueError("Use the released C6 data and verified D1 preprocessors.")
    for partition in ("train", "validation_select"):
        for item in release["files"][partition].values():
            if digest(DEFAULT_RELEASE / item["path"]) != item["sha256"]:
                raise ValueError(f"Changed model input {item['path']}.")
    states = _json(preprocessors)
    if set(states) != set(protocol["checkpoints"]):
        raise ValueError(
            "Stage models and preprocessors must use the same checkpoints."
        )
    return protocol, d1, release, states


def _model_jobs(protocol: dict):
    return product(
        protocol["checkpoints"], protocol["application_targets"], ("dummy", "linear")
    )


def _resume(path: Path, run: dict, jobs: list) -> dict:
    previous = {}
    if not path.exists():
        return previous
    if _json(path / "inputs.json") != run:
        raise ValueError("Existing benchmark files use a different configuration.")
    for key in jobs:
        stage, target, variant = key
        saved = path / f"{stage}-{target}-{variant}.json"
        if not saved.exists():
            continue
        value = _json(saved)
        verified = {
            name: payload
            for name, payload in value.items()
            if name != "checkpoint_sha256"
        }
        if (
            value["job"] != list(key)
            or value["payload_sha256"] != _hash(value["payload"])
            or value["checkpoint_sha256"] != _hash(verified)
        ):
            raise ValueError(f"Corrupt model checkpoint {saved.name}.")
        previous[key] = value
    return previous


def _fit_job(key, prepared, targets, config, state) -> dict:
    stage, target, family = key
    rule = targets[target]
    x_train, training, x_validation, validation = prepared[stage]
    y_train = np.array([row[rule["column"]] for row in training], dtype=float)
    y_validation = np.array([row[rule["column"]] for row in validation], dtype=float)
    kind = rule["kind"]
    start = perf_counter()
    estimator, model = fit_baseline(x_train, y_train, kind, family, config["baselines"])
    elapsed = perf_counter() - start
    model.update(columns=list(feature_columns(state)), stage=stage, target=target)
    decoded = json.loads(encode(model))
    prediction = reference_predict(estimator, kind, x_validation)
    replay = portable_predict(decoded, x_validation)
    max_error = float(np.max(np.abs(prediction - replay)))
    if max_error > config["smoke"]["numerical_replay_absolute_tolerance"]:
        raise ValueError(
            f"Serialized predictions differ for stage {stage}, target {target}."
        )
    report = {
        "job": list(key),
        "payload": model,
        "payload_sha256": _hash(model),
        "prediction_sha256": "sha256:"
        + sha256(replay.astype("<f8").tobytes()).hexdigest(),
        "seconds": elapsed,
        "maximum_replay_error": max_error,
        "train_rows": len(x_train),
        "validation_rows": len(x_validation),
        "metrics": measure(kind, y_validation, replay),
    }
    if kind == "binary":
        report["class_counts"] = {
            "train_positive": int(y_train.sum()),
            "validation_positive": int(y_validation.sum()),
        }
    report["checkpoint_sha256"] = _hash(report)
    return report


def _batch_profile(entries, prepared, protocol):
    sample = entries["offer", "Q", "linear"]["payload"]
    matrix = prepared["offer"][2]
    rows = len(matrix)
    result = {}
    for size in protocol["smoke"]["inference_batches"]:
        start = perf_counter()
        for _ in range(30):
            out = np.concatenate(
                [
                    portable_predict(sample, matrix[i : i + size])
                    for i in range(0, rows, size)
                ]
            )
        result[str(size)] = (perf_counter() - start) / (30 * rows)
        np.testing.assert_allclose(
            out, portable_predict(sample, matrix), atol=1e-12, rtol=0
        )
    return result


def run(path: Path, preprocessors: Path, resume: bool, stop_after: int | None) -> None:
    start = perf_counter()
    protocol, d1, release, states = _verify(preprocessors)
    cutoff = datetime.fromisoformat(release["operation_as_of"])
    training, validation = [
        _sample(
            fold,
            cutoff,
            protocol["checkpoints"],
            protocol["smoke"][spec],
            protocol["seeds"][0],
        )
        for fold, spec in (
            ("train", "training_rows_per_stage"),
            ("validation_select", "selection_rows_per_stage"),
        )
    ]
    targets = protocol["application_targets"]
    train_labels, validation_labels = [
        _labels(
            fold,
            {item.application_id for rows in sample.values() for item in rows},
            targets,
        )
        for fold, sample in (("train", training), ("validation_select", validation))
    ]
    prepared = {
        stage: (
            input_matrix(training[stage], state),
            [train_labels[item.application_id] for item in training[stage]],
            input_matrix(validation[stage], state),
            [validation_labels[item.application_id] for item in validation[stage]],
        )
        for stage, state in states.items()
    }
    info = {
        "protocol_sha256": digest(PROTOCOL),
        "release_manifest_sha256": d1["release_manifest_sha256"],
        "preprocessors_sha256": d1["preprocessors_sha256"],
        "feature_contract_sha256": d1["feature_contract_sha256"],
        "source_sha256": {
            file.name: digest(file)
            for file in sorted(Path(__file__).parent.glob("*.py"))
        },
        "source_folds": ["train", "validation_select"],
        "seed": protocol["seeds"][0],
        "selection_digest": _hash(
            {
                fold: {
                    stage: [x.application_id for x in rows]
                    for stage, rows in sample.items()
                }
                for fold, sample in (
                    ("train", training),
                    ("validation_select", validation),
                )
            }
        ),
        "toolchain": {
            "platform": platform.machine(),
            "python": platform.python_version(),
            **{name: version(name) for name in ("numpy", "scipy", "scikit-learn")},
        },
    }
    jobs = list(_model_jobs(protocol))
    if resume:
        if digest(path / "preprocessors.json") != info["preprocessors_sha256"]:
            raise ValueError("Saved preprocessor state differs from D1.")
        entries = _resume(path, info, jobs)
    else:
        path.mkdir(parents=True, exist_ok=False)
        write_json(path / "inputs.json", info)
        (path / "preprocessors.json").write_bytes(preprocessors.read_bytes())
        entries = {}
    resumed_count = len(entries)
    print(
        f"Prepared five stages in {perf_counter() - start:.2f} seconds with {resumed_count} saved model checkpoints.",
        flush=True,
    )
    for key in jobs:
        if key in entries:
            continue
        stage, target, family = key
        entries[key] = _fit_job(key, prepared, targets, protocol, states[stage])
        _write_atomic(path / f"{stage}-{target}-{family}.json", entries[key])
        if stop_after is not None and len(entries) - resumed_count >= stop_after:
            print(f"Paused after {len(entries)} completed checkpoints.", flush=True)
            return
    memory = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    document = {
        **info,
        "complete": len(entries),
        "reused_on_resume": resumed_count,
        "max_artifact_replay_error": max(
            item["maximum_replay_error"] for item in entries.values()
        ),
        "best_by_stage_and_target": {
            f"{stage}/{target}": min(
                ("dummy", "linear"),
                key=lambda name: entries[stage, target, name]["metrics"][
                    rule["primary"]
                ],
            )
            for stage in protocol["checkpoints"]
            for target, rule in targets.items()
        },
        "fit_seconds": sum(item["seconds"] for item in entries.values()),
        "wall_seconds_final_invocation": perf_counter() - start,
        "peak_rss_bytes": memory if platform.system() == "Darwin" else 1024 * memory,
        "inference_seconds_per_row": _batch_profile(entries, prepared, protocol),
        "models": {"/".join(key): item for key, item in entries.items()},
    }
    _write_atomic(path / "manifest.json", document)
    print(
        f"Completed {document['complete']} models with {resumed_count} resumed checkpoints.",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--preprocessors", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--stop-after", type=int)
    args = parser.parse_args()
    if not args.run_id or not all(
        c.isascii() and (c.isalnum() or c in "-_") for c in args.run_id
    ):
        raise SystemExit(
            "Run IDs may use ASCII letters, digits, hyphens and underscores."
        )
    preprocessors = args.preprocessors.resolve()
    if not preprocessors.is_relative_to(ROOT / ".local" / "d1"):
        raise SystemExit("Use a project-local stage preprocessor from D1.")
    if args.stop_after is not None and args.stop_after < 1:
        raise SystemExit("Specify at least one model checkpoint.")
    directory = ROOT / ".local" / "d2" / args.run_id
    if (directory / "manifest.json").exists():
        raise SystemExit("This baseline run is complete. Use a new run ID.")
    run(directory, preprocessors, args.resume, args.stop_after)


if __name__ == "__main__":
    main()
