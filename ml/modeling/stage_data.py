"""Materialize the common train and selection inputs for full model comparisons."""

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.features.preprocessing import transform
from ml.features.release import DEFAULT_RELEASE, development_evidence
from ml.features.stages import stage_snapshots
from ml.text.cache import text_key

PROTOCOL_FILE = ROOT / "data/config/model_protocol_v1.yml"
PARTITIONS = ("train", "validation_select")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _release_inputs(release: dict, split: str, root: Path = DEFAULT_RELEASE) -> None:
    for entry in release["files"][split].values():
        if digest(root / entry["path"]) != entry["sha256"]:
            raise ValueError(f"Changed physical data in {entry['path']}.")


def _label_data(folder: Path, table: str, columns: list[str]) -> dict:
    return {
        entry["application_id"]: entry
        for batch in pq.ParquetFile(folder / (table + ".parquet")).iter_batches(
            columns=["application_id", *columns]
        )
        for entry in batch.to_pylist()
    }


def _fetch_labels(path: Path, split: str, protocol: dict):
    folder = path / split
    names = list(protocol["application_targets"])
    potential = _label_data(
        folder, "training_labels", [f"potential_{name}" for name in names]
    )
    observed = _label_data(
        folder, "employment_outcomes", [f"observed_{name}" for name in names]
    )
    if set(potential) != set(observed):
        raise ValueError(f"Potential and observed labels disagree in {split}.")
    return names, potential, observed


def _records(split: str, protocol: dict, states: dict, cutoff: datetime) -> dict:
    names, potential, observed = _fetch_labels(DEFAULT_RELEASE, split, protocol)
    stages = {stage: defaultdict(list) for stage in protocol["checkpoints"]}
    for evidence in development_evidence(DEFAULT_RELEASE, split):
        for snapshot in stage_snapshots(evidence, cutoff):
            stage, identity = snapshot.stage, snapshot.application_id
            state = states[stage]
            values = transform(snapshot, state)
            output = stages[stage]
            output["application_id"].append(identity)
            output["candidate_id"].append(evidence.application["candidate_id"])
            output["vacancy_id"].append(evidence.application["vacancy_id"])
            output["role_family"].append(evidence.vacancy["role_family"])
            output["cutoff"].append(snapshot.cutoff.replace(tzinfo=None))
            output["numeric"].append(
                [values["numeric"][name] for name in state["numeric"]]
            )
            output["missing"].append(
                [values["missing"][name] for name in state["numeric"]]
            )
            output["categorical"].append(
                [values["categorical"][name] for name in state["categorical"]]
            )
            output["text_keys"].append(
                [
                    text_key(kind, text) if (text := values["text"].get(field)) else ""
                    for kind, field in (
                        ("vacancy", "vacancy_text"),
                        ("resume", "resume_text"),
                    )
                ]
            )
            output["potential"].append(
                [potential[identity][f"potential_{name}"] for name in names]
            )
            output["observed"].append(
                [observed[identity][f"observed_{name}"] for name in names]
            )
    return stages


def _write_stage(path: Path, values: dict, state: dict, targets: list[str]) -> dict:
    sizes = [len(entries) + 2 for entries in state["categorical"].values()]
    categories = np.asarray(values["categorical"], dtype=np.int16)
    if len(values["application_id"]) != len(set(values["application_id"])):
        raise ValueError("A stage contains duplicated application snapshots.")
    vectors = {
        "application_id": np.asarray(values["application_id"], dtype="S36"),
        "candidate_id": np.asarray(values["candidate_id"], dtype="S36"),
        "vacancy_id": np.asarray(values["vacancy_id"], dtype="S36"),
        "role_family": np.asarray(values["role_family"], dtype="S30"),
        "cutoff": np.asarray(values["cutoff"], dtype="datetime64[us]"),
        "numeric": np.asarray(values["numeric"], dtype=np.float32),
        "missing": np.asarray(values["missing"], dtype=bool),
        "categorical": categories,
        "text_keys": np.asarray(values["text_keys"], dtype="S64"),
        "potential": np.asarray(values["potential"], dtype=np.float32),
        "observed": np.asarray(values["observed"], dtype=np.float32),
    }
    if not np.isfinite(vectors["potential"]).all() or any(
        np.any((categories[:, index] < 0) | (categories[:, index] >= size))
        for index, size in enumerate(sizes)
    ):
        raise ValueError("Stage labels or category indices violate the fitted schema.")
    np.savez(path, **vectors)
    return {
        "path": path.name,
        "sha256": digest(path),
        "rows": len(vectors["application_id"]),
        "numeric_features": list(state["numeric"]),
        "categorical_features": list(state["categorical"]),
        "category_sizes": sizes,
        "target_columns": targets,
        "observed_target_counts": np.isfinite(vectors["observed"]).sum(axis=0).tolist(),
    }


def prepare(output: Path, preprocessors: Path) -> dict:
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = _read(release_path)
    protocol, states = read_yaml(PROTOCOL_FILE), _read(preprocessors)
    preprocessing_manifest = _read(preprocessors.parent / "manifest.json")
    if (
        digest(preprocessors) != preprocessing_manifest["preprocessors_sha256"]
        or digest(release_path) != preprocessing_manifest["release_manifest_sha256"]
        or preprocessing_manifest["source_release"] != release["dataset_version"]
    ):
        raise ValueError(
            "Stage inputs and preprocessors must use the selected verified release."
        )
    output.mkdir(parents=True, exist_ok=False)
    cutoff = datetime.fromisoformat(release["operation_as_of"])
    files = {}
    for partition in PARTITIONS:
        _release_inputs(release, partition)
        grouped = _records(partition, protocol, states, cutoff)
        stages = {}
        for name, values in grouped.items():
            stages[name] = _write_stage(
                output / f"{partition}-{name}.npz",
                values,
                states[name],
                list(protocol["application_targets"]),
            )
        files[partition] = stages
        print(
            f"{partition}: "
            + ", ".join(f"{name}={item['rows']}" for name, item in stages.items()),
            flush=True,
        )
    receipt = {
        "dataset_version": release["dataset_version"],
        "release_sha256": digest(release_path),
        "feature_contract_sha256": preprocessing_manifest["feature_contract_sha256"],
        "preprocessors_sha256": digest(preprocessors),
        "protocol_sha256": digest(PROTOCOL_FILE),
        "code_sha256": digest(Path(__file__)),
        "files": files,
    }
    write_json(output / "manifest.json", receipt)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preprocessors", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    state = args.preprocessors.resolve()
    if not output.is_relative_to(ROOT / ".local" / "d3") or not state.is_relative_to(
        ROOT / ".local" / "d1"
    ):
        raise SystemExit("Use the local D1 and D3 artifact paths in this project.")
    prepare(output, state)


if __name__ == "__main__":
    main()
