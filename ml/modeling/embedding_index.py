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
        total_rows = sum(manifest["vectors"].values())
        matrix = None
        index = {}
        start = 1
        for name, item in manifest["files"].items():
            file = (base / name).resolve()
            if not file.is_relative_to(base) or digest(file) != item["sha256"]:
                raise ValueError(f"Changed text embedding shard {name}.")
            with np.load(file, allow_pickle=False) as data:
                keys = data["keys"]
                vectors = data["vectors"]
            rows = item["rows"]
            stop = start + rows
            if (
                keys.shape != (rows,)
                or vectors.ndim != 2
                or len(vectors) != rows
                or stop > total_rows + 1
            ):
                raise ValueError(f"Invalid embedding rows in {name}.")
            if matrix is None:
                matrix = np.empty((total_rows + 1, vectors.shape[1]), dtype=np.float32)
                matrix[0] = 0
            if vectors.shape[1] != matrix.shape[1]:
                raise ValueError(f"Incompatible embedding dimensions in {name}.")
            matrix[start:stop] = vectors
            for number, key in enumerate(keys.tolist(), start):
                encoded = key.encode("ascii")
                if not encoded or encoded in index:
                    raise ValueError("The embedding corpus repeats a text key.")
                index[encoded] = number
            start = stop
        if matrix is None or start != total_rows + 1:
            raise ValueError("The embedding corpus repeats or omits a text key.")
        self.dimension = matrix.shape[1]
        self.vectors = torch.from_numpy(matrix).to(device)
        index[b""] = 0
        self.index = index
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
