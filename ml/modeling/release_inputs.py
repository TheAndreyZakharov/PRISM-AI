"""Build held-out inputs with the training feature transform and pinned encoder."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from ml.artifact_io import digest
from ml.data_generation.engineering_profiles import read_yaml
from ml.features.preprocessing import transform
from ml.features.release import DEFAULT_RELEASE, development_evidence
from ml.features.stages import stage_snapshots
from ml.inference.stage_model import Features, pack_features, unavailable_reason
from ml.modeling.stage_data import _fetch_labels, _release_inputs
from ml.text.cache import text_key
from ml.text.embeddings import CONFIG, LocalTextEncoder

TEXT_FIELDS = (("vacancy", "vacancy_text"), ("resume", "resume_text"))


@dataclass
class StageCohort:
    inputs: list[dict]
    features: Features
    targets: dict
    observed: dict
    application_ids: list[str]
    vacancy_ids: list[str]
    roles: list[str]
    cutoffs: list
    eligible: np.ndarray


def _vectors(documents, cache_path: Path, device: str):
    config = read_yaml(CONFIG)
    dimension = config["dimension"]
    receipt = json.loads((cache_path / "manifest.json").read_text(encoding="utf-8"))
    indices = {}
    for kind, texts in documents.items():
        indices[kind] = {key: row for row, key in enumerate(texts, start=1)}
    matrices = {
        kind: np.zeros((len(texts) + 1, dimension), dtype=np.float32)
        for kind, texts in documents.items()
    }
    pending = {kind: set(texts) for kind, texts in documents.items()}
    for name, entry in receipt["files"].items():
        path = (cache_path / name).resolve()
        if (
            not path.is_relative_to(cache_path.resolve())
            or digest(path) != entry["sha256"]
        ):
            raise ValueError(f"Invalid encoder cache shard {name}.")
        kind = name.split("-", 1)[0]
        with np.load(path, allow_pickle=False) as shard:
            keys = shard["keys"].tolist()
            matches = [
                (row, key) for row, key in enumerate(keys) if key in pending[kind]
            ]
            if matches:
                rows, keys = zip(*matches, strict=True)
                matrices[kind][[indices[kind][key] for key in keys]] = shard["vectors"][
                    list(rows)
                ]
                pending[kind].difference_update(keys)
    if any(pending.values()):
        encoder = LocalTextEncoder(config, device)
        window = 256
        for kind, keys in pending.items():
            ordered = sorted(keys)
            print(f"Encoding {len(ordered)} uncached {kind} documents", flush=True)
            for start in range(0, len(ordered), window):
                batch = ordered[start : start + window]
                matrices[kind][[indices[kind][key] for key in batch]] = encoder.encode(
                    [documents[kind][key] for key in batch], kind
                )
    return matrices, indices


def load_calibration(states, protocol, cache_path, device, release_path=DEFAULT_RELEASE):
    return _load(
        "validation_calibration",
        states,
        protocol,
        cache_path,
        device,
        development_evidence,
        release_path,
    )


def _load(
    split,
    states,
    protocol,
    cache_path,
    device,
    evidence_reader,
    release_path=DEFAULT_RELEASE,
):
    manifest = json.loads(
        (release_path / "manifest.json").read_text(encoding="utf-8")
    )
    _release_inputs(manifest, split, release_path)
    names, potential, observed = _fetch_labels(release_path, split, protocol)
    cutoff = datetime.fromisoformat(manifest["operation_as_of"])
    rows = {stage: [] for stage in states}
    documents = {kind: {} for kind, _ in TEXT_FIELDS}
    for evidence in evidence_reader(release_path, split):
        for snapshot in stage_snapshots(evidence, cutoff):
            app_id = snapshot.application_id
            values = transform(snapshot, states[snapshot.stage])
            keys = []
            for kind, field in TEXT_FIELDS:
                text = values["text"][field]
                key = text_key(kind, text) if text else None
                if key:
                    documents[kind][key] = text
                keys.append(key)
            rows[snapshot.stage].append(
                (
                    app_id,
                    evidence.application["vacancy_id"],
                    evidence.vacancy["role_family"],
                    values,
                    keys,
                    snapshot.cutoff.replace(tzinfo=None),
                )
            )
    matrices, indexes = _vectors(documents, cache_path, device)
    result = {}
    for stage, items in rows.items():
        app_ids, vacancies, roles, values, keys, cutoffs = map(
            list, zip(*items, strict=True)
        )
        vectors = []
        for index, (kind, _) in enumerate(TEXT_FIELDS):
            vectors.append(
                matrices[kind][[indexes[kind].get(pair[index], 0) for pair in keys]]
            )
        result[stage] = StageCohort(
            inputs=values,
            features=pack_features(values, states[stage], np.stack(vectors, axis=1)),
            targets={
                name: [potential[key][f"potential_{name}"] for key in app_ids]
                for name in names
            },
            observed={
                name: [observed[key][f"observed_{name}"] for key in app_ids]
                for name in names
            },
            application_ids=app_ids,
            vacancy_ids=vacancies,
            roles=roles,
            cutoffs=cutoffs,
            eligible=np.asarray([unavailable_reason(row) is None for row in values]),
        )
    return result
