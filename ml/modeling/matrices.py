"""Read checked model inputs and derive deterministic tabular feature matrices."""

import json
from pathlib import Path

import numpy as np

from ml.data_generation.generator_evidence import digest


def load_stage(root: Path, split: str, stage: str) -> tuple[dict, dict]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    metadata = manifest["files"][split][stage]
    path = (root / metadata["path"]).resolve()
    if not path.is_relative_to(root.resolve()) or digest(path) != metadata["sha256"]:
        raise ValueError(f"Changed {split}/{stage} experiment matrix.")
    with np.load(path, allow_pickle=False) as archive:
        inputs = {key: archive[key] for key in archive.files}
    if len(inputs["application_id"]) != metadata["rows"]:
        raise ValueError(f"Unexpected {split}/{stage} row count.")
    return inputs, metadata


def tabular_matrix(inputs: dict, category_sizes: list[int]) -> np.ndarray:
    encoded = inputs["categorical"]
    categories = [
        np.eye(size, dtype=np.float32)[encoded[:, index]]
        for index, size in enumerate(category_sizes)
    ]
    return np.column_stack([inputs["numeric"], inputs["missing"], *categories])
