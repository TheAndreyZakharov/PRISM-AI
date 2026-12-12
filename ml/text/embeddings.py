"""Acquire and use the pinned multilingual text encoder entirely on the Mac."""

import argparse
import json
import platform
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, encode, write_json
from ml.features.professional_text import professional_text

CONFIG = ROOT / "data/config/text_embedding_v1.yml"
RECEIPT = ROOT / ".local/d3/e5/acquisition.json"


def _revision(config: dict) -> str:
    key = config["revision"]
    if not key.startswith("git:") or len(key.removeprefix("git:")) != 40:
        raise ValueError("Use a full encoder Git revision.")
    return key.removeprefix("git:")


def model_directory(config: dict) -> Path:
    return ROOT / "downloads/models/multilingual-e5-base" / _revision(config)


def acquire(config: dict) -> dict:
    from huggingface_hub import get_hf_file_metadata, hf_hub_url, snapshot_download

    directory = model_directory(config)
    snapshot_download(
        repo_id=config["repository"],
        revision=_revision(config),
        local_dir=directory,
        token=False,
        allow_patterns=config["required_files"],
    )
    files = {}
    for name in config["required_files"]:
        path = directory / name
        checksum = digest(path)
        remote = get_hf_file_metadata(
            hf_hub_url(config["repository"], name, revision=_revision(config)),
            token=False,
        )
        if (
            remote.commit_hash != _revision(config)
            or (remote.size is not None and path.stat().st_size != remote.size)
            or (
                remote.etag
                and len(remote.etag) == 64
                and checksum != "sha256:" + remote.etag
            )
        ):
            raise ValueError(f"Model revision or file hash changed for {name}.")
        files[name] = {"sha256": checksum, "bytes": path.stat().st_size}
    receipt = {
        "encoder": config["version"],
        "repository": config["repository"],
        "revision": config["revision"],
        "config_sha256": digest(CONFIG),
        "files": files,
        "local_directory": directory.relative_to(ROOT).as_posix(),
    }
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    if RECEIPT.exists():
        if json.loads(RECEIPT.read_text(encoding="utf-8")) != receipt:
            raise ValueError("The existing text encoder receipt differs.")
    else:
        write_json(RECEIPT, receipt)
    return receipt


def verify_model(config: dict) -> dict:
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    directory = model_directory(config)
    if (
        receipt["repository"] != config["repository"]
        or receipt["revision"] != config["revision"]
        or receipt["config_sha256"] != digest(CONFIG)
        or receipt["local_directory"] != directory.relative_to(ROOT).as_posix()
        or set(receipt["files"]) != set(config["required_files"])
    ):
        raise ValueError(
            "The text encoder acquisition does not match its configuration."
        )
    for name, entry in receipt["files"].items():
        path = directory / name
        if path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
            raise ValueError(f"The local encoder file has changed: {name}.")
    return receipt


class LocalTextEncoder:
    """Use the same text normalization, pooling and vector shape in training and inference."""

    def __init__(self, config: dict, device: str):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.config = config
        self.device = torch.device(device)
        self.torch = torch
        directory = model_directory(config)
        verify_model(config)
        self.tokenizer = AutoTokenizer.from_pretrained(
            directory,
            local_files_only=True,
            trust_remote_code=False,
        )
        self.model = (
            AutoModel.from_pretrained(
                directory,
                local_files_only=True,
                trust_remote_code=False,
                use_safetensors=True,
            )
            .eval()
            .to(self.device)
        )
        if self.model.config.hidden_size != config["dimension"]:
            raise ValueError("Unexpected E5 vector dimension.")

    def encode(self, texts: list[str | None], kind: str):
        torch = self.torch
        prefix = self.config["prefixes"][kind]
        results = torch.zeros(
            (len(texts), self.config["dimension"]), dtype=torch.float32
        )
        available = [
            (index, text)
            for index, raw in enumerate(texts)
            if (text := professional_text(raw))
        ]
        stride = self.config["batch_size"]
        with torch.inference_mode():
            for offset in range(0, len(available), stride):
                rows = available[offset : offset + stride]
                batch = self.tokenizer(
                    [prefix + text for _, text in rows],
                    padding=True,
                    truncation=True,
                    max_length=self.config["max_tokens"],
                    return_tensors="pt",
                ).to(self.device)
                hidden = self.model(**batch).last_hidden_state
                mask = batch["attention_mask"].bool()
                summed = hidden.masked_fill(~mask[..., None], 0).sum(dim=1)
                pooled = summed / mask.sum(dim=1, keepdim=True)
                normalized = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
                results[[index for index, _ in rows]] = normalized.cpu()
        return results.numpy()


def smoke(config: dict, device: str) -> dict:
    import numpy as np

    start = perf_counter()
    encoder = LocalTextEncoder(config, device)
    vacancy = ["Инженер по подбору насосного оборудования для систем водоснабжения."]
    resume = [
        "Подбирал насосы по расходу и напору, проверял рабочую точку насосной системы.",
        "Работал с монтажом вентиляции, рассчитывал расход воздуха.",
        None,
    ]
    query = encoder.encode(vacancy, "vacancy")
    passages = encoder.encode(resume, "resume")
    if (
        passages.shape != (3, config["dimension"])
        or not np.allclose(np.linalg.norm(passages[:2], axis=1), 1)
        or passages[2].any()
        or not (query @ passages.T)[0, 0] > (query @ passages.T)[0, 1]
    ):
        raise ValueError("Local E5 projection failed its synthetic semantic fixture.")
    return {
        "toolchain": {
            name: version(name)
            for name in ("torch", "transformers", "huggingface-hub", "sentencepiece")
        },
        "platform": platform.machine(),
        "device": device,
        "seconds": perf_counter() - start,
        "cosine_similarity": {
            "matching": float((query @ passages.T)[0, 0]),
            "other": float((query @ passages.T)[0, 1]),
        },
        "shape": list(passages.shape),
        "missing_uses_zero_vector": True,
        "acquisition_sha256": digest(RECEIPT),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify", "smoke"))
    parser.add_argument("--device", choices=("cpu", "mps"), default="cpu")
    args = parser.parse_args()
    config = read_yaml(CONFIG)
    if args.action == "acquire":
        result = acquire(config)
    elif args.action == "verify":
        result = verify_model(config)
    else:
        result = smoke(config, args.device)
    print(encode(result))


if __name__ == "__main__":
    main()
