"""Join verified development text embeddings to the frozen stage matrices."""

import json
from pathlib import Path

import numpy as np
import torch

from ml.data_generation.generator_evidence import digest


class EmbeddingIndex:
    def __init__(self, directory: Path, device: torch.device):
        manifest_path = directory / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        base = directory.resolve()
        blocks, keys = [], []
        for name, item in manifest["files"].items():
            file = (base / name).resolve()
            if not file.is_relative_to(base) or digest(file) != item["sha256"]:
                raise ValueError(f"Changed text embedding shard {name}.")
            with np.load(file, allow_pickle=False) as data:
                keys.extend(data["keys"].tolist())
                vectors = data["vectors"].copy()
            if len(vectors) != item["rows"] or vectors.ndim != 2:
                raise ValueError(f"Invalid embedding rows in {name}.")
            blocks.append(vectors)
        if len(set(keys)) != sum(manifest["vectors"].values()):
            raise ValueError("The embedding corpus repeats or omits a text key.")
        matrix = np.concatenate(blocks).astype(np.float32, copy=False)
        self.dimension = matrix.shape[1]
        empty = np.zeros((1, self.dimension), dtype=np.float32)
        self.vectors = torch.from_numpy(np.concatenate([empty, matrix])).to(device)
        self.index = {key.encode("ascii"): number for number, key in enumerate(keys, 1)}
        self.index[b""] = 0
        self.manifest_sha256 = digest(manifest_path)

    def locations(self, keys: np.ndarray) -> np.ndarray:
        try:
            return np.fromiter(
                (self.index[key] for key in keys.flat), dtype=np.int64, count=keys.size
            ).reshape(keys.shape)
        except KeyError as error:
            raise ValueError(
                "Missing E5 vector for a confirmed input document."
            ) from error
