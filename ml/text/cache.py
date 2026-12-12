"""Checkpoint frozen E5 vectors for development documents inside the project."""

import argparse
import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.features.professional_text import professional_text
from ml.features.release import DEFAULT_RELEASE
from ml.text.embeddings import CONFIG, RECEIPT, LocalTextEncoder

DEVELOPMENT_PARTITIONS = ("train", "validation_select")


def text_key(kind: str, text: str) -> str:
    return sha256((kind + "\0" + text).encode("utf-8")).hexdigest()


def _documents(release: dict) -> tuple[dict, dict]:
    groups = {"resume": {}, "vacancy": {}}
    inventory = {}
    for partition in DEVELOPMENT_PARTITIONS:
        entry = release["files"][partition]["documents"]
        path = DEFAULT_RELEASE / entry["path"]
        if digest(path) != entry["sha256"]:
            raise ValueError(f"Changed document input for {partition}.")
        found = 0
        for batch in pq.ParquetFile(path).iter_batches(
            columns=["document_type", "text"]
        ):
            for item in batch.to_pylist():
                if text := professional_text(item["text"]):
                    kind = item["document_type"]
                    groups[kind][text_key(kind, text)] = text
                    found += 1
        inventory[partition] = {
            "documents": entry["rows"],
            "professional_texts": found,
            "sha256": entry["sha256"],
        }
    return groups, inventory


def _read_shard(path: Path, keys: list[str], dimension: int) -> np.ndarray:
    with np.load(path, allow_pickle=False) as data:
        if data["keys"].tolist() != keys:
            raise ValueError(f"The shard membership differs in {path.name}.")
        values = data["vectors"]
    if (
        values.shape != (len(keys), dimension)
        or values.dtype != np.float32
        or not np.isfinite(values).all()
        or not np.allclose(np.linalg.norm(values, axis=1), 1, atol=1e-5)
    ):
        raise ValueError(f"Invalid E5 vector data in {path.name}.")
    return values


def _save_shard(path: Path, keys: list[str], encoded: np.ndarray) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".partial-", delete=False
    ) as handle:
        temporary = Path(handle.name)
        np.savez(handle, keys=np.asarray(keys), vectors=encoded)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def build_cache(destination: Path, device: str, shard_rows: int, resume: bool) -> dict:
    config = read_yaml(CONFIG)
    release_path = DEFAULT_RELEASE / "manifest.json"
    release = json.loads(release_path.read_text(encoding="utf-8"))
    groups, inventory = _documents(release)
    inputs = {
        "release": release["dataset_version"],
        "manifest_sha256": digest(release_path),
        "embedding_config_sha256": digest(CONFIG),
        "weight_receipt_sha256": digest(RECEIPT),
        "encoder_code_sha256": digest(Path(__file__).with_name("embeddings.py")),
        "text_projection_sha256": digest(ROOT / "ml/features/professional_text.py"),
        "device": device,
        "shard_rows": shard_rows,
        "source_documents": inventory,
    }
    if resume:
        if (
            json.loads((destination / "inputs.json").read_text(encoding="utf-8"))
            != inputs
        ):
            raise ValueError("The embedded corpus inputs differ from the prior run.")
    else:
        destination.mkdir(parents=True, exist_ok=False)
        write_json(destination / "inputs.json", inputs)
    encoder = None
    files = {}
    for kind, documents in groups.items():
        keys = sorted(documents, key=lambda key: (len(documents[key]), key))
        print(f"{kind}: {len(keys)} unique professional text inputs.", flush=True)
        for offset in range(0, len(keys), shard_rows):
            batch = keys[offset : offset + shard_rows]
            shard = destination / f"{kind}-{offset // shard_rows:04d}.npz"
            if not shard.exists():
                if encoder is None:
                    encoder = LocalTextEncoder(config, device)
                vectors = encoder.encode([documents[key] for key in batch], kind)
                _save_shard(shard, batch, vectors)
            _read_shard(shard, batch, config["dimension"])
            files[shard.name] = {
                "kind": kind,
                "rows": len(batch),
                "sha256": digest(shard),
            }
            print(
                f"{kind}: {offset + len(batch)}/{len(keys)} text vectors checked.",
                flush=True,
            )
    manifest = {
        **inputs,
        "files": files,
        "vectors": {kind: len(documents) for kind, documents in groups.items()},
    }
    write_json(destination / "manifest.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    parser.add_argument("--shard-rows", type=int, default=2048)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    path = args.output.resolve()
    if not path.is_relative_to(ROOT / ".local" / "d3") or args.shard_rows < 1:
        raise SystemExit("Use a positive shard size and a corpus path under .local/d3.")
    if (path / "manifest.json").exists():
        raise SystemExit("The corpus cache is already complete.")
    manifest = build_cache(path, args.device, args.shard_rows, args.resume)
    print(
        f"Recorded {sum(manifest['vectors'].values())} unique text vectors.", flush=True
    )


if __name__ == "__main__":
    main()
