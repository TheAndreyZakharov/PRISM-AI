"""Fit local stage-specific neural models with resumable epoch checkpoints."""

import argparse
import fcntl
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import torch

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.prediction import binary_metrics, regression_metrics
from ml.modeling.embedding_index import EmbeddingIndex
from ml.modeling.matrices import load_stage
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.neural.models import (
    ARCHITECTURE,
    build_network,
    combined_quality,
    masked_multitask_loss,
)
from ml.training.events import emit


class Partition:
    def __init__(
        self,
        inputs: dict,
        metadata: dict,
        embeddings: EmbeddingIndex,
        device,
        label_origin: str,
    ):
        self.numeric = torch.from_numpy(inputs["numeric"]).to(device)
        self.missing = torch.from_numpy(inputs["missing"]).to(device)
        self.categorical = torch.from_numpy(inputs["categorical"].astype(np.int64)).to(
            device
        )
        self.text_indices = torch.from_numpy(
            embeddings.locations(inputs["text_keys"])
        ).to(device)
        self.labels = torch.from_numpy(inputs[label_origin]).to(device)
        self.columns = metadata["target_columns"]
        self.roles = inputs["role_family"]
        self.embeddings = embeddings

    def __len__(self):
        return len(self.numeric)

    def features(self, rows):
        return (
            self.numeric[rows],
            self.missing[rows],
            self.categorical[rows],
            self.embeddings.vectors[self.text_indices[rows]],
        )

    def targets(self, rows, columns):
        return {name: self.labels[rows, self.columns.index(name)] for name in columns}


def _save_checkpoint(path: Path, state: dict) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".partial-", delete=False
    ) as handle:
        temporary = Path(handle.name)
        torch.save(state, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _atomic_receipt(path: Path, payload: dict) -> None:
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.name + ".partial-", delete=False
    ) as handle:
        temporary = Path(handle.name)
    write_json(temporary, payload)
    temporary.replace(path)


def _train_epoch(network, training, optimizer, config, seed, device):
    torch.manual_seed(seed)
    network.train()
    size = config["batch_size"]
    ordered = torch.randperm(
        len(training), generator=torch.Generator().manual_seed(seed)
    ).to(device)
    count, total = 0, 0.0
    for rows in ordered.split(size):
        optimizer.zero_grad(set_to_none=True)
        current = network(*training.features(rows))
        expected = training.targets(rows, current)
        loss = masked_multitask_loss(
            current, expected, network.binary_targets, config["huber_delta"]
        )
        if loss is None:
            continue
        loss.backward()
        optimizer.step()
        count += 1
        total += loss.detach().item()
    if count == 0:
        raise ValueError(
            "No nonempty supervision was available in this training epoch."
        )
    return total / count


def _metric(binary: bool, actual: np.ndarray, prediction: np.ndarray) -> dict:
    eligible = [float(value) if np.isfinite(value) else None for value in actual]
    evaluate = binary_metrics if binary else regression_metrics
    return evaluate(eligible, prediction.tolist())


@torch.inference_mode()
def _evaluate(network, validation, config, device):
    network.eval()
    predictions = {name: [] for name in network.heads}
    for rows in torch.arange(len(validation), device=device).split(
        config["batch_size"]
    ):
        outputs = network(*validation.features(rows))
        for name, value in outputs.items():
            predictions[name].append(value.cpu())
    logits = {name: torch.cat(vectors) for name, vectors in predictions.items()}
    targets = {
        name: value.cpu()
        for name, value in validation.targets(slice(None), logits).items()
    }
    loss = masked_multitask_loss(
        logits, targets, network.binary_targets, config["huber_delta"]
    )
    if loss is None:
        raise ValueError("The selection fold has no supervised target for this model.")
    prediction = network.predictions(logits)
    if set(prediction) == {"P", "R12", "A", "V"}:
        prediction["Q"] = combined_quality(prediction)
    raw = validation.targets(slice(None), prediction)
    metrics = {
        name: _metric(
            name in network.binary_targets,
            raw[name].cpu().numpy(),
            vector.numpy(),
        )
        for name, vector in prediction.items()
    }
    return float(loss), prediction, metrics


def _device(settings):
    if settings.device == "mps" and not torch.backends.mps.is_available():
        raise ValueError("Apple Metal is not visible inside this process.")
    return torch.device(settings.device)


def _eligible_inputs(
    records: dict, metadata: dict, targets: tuple[str, ...], origin: str
) -> dict:
    if origin == "potential":
        return records
    columns = [metadata["target_columns"].index(name) for name in targets]
    known = np.isfinite(records[origin][:, columns]).any(axis=1)
    if not known.any():
        raise ValueError("No observed targets are available in this stage.")
    return {name: values[known] for name, values in records.items()}


def _run(args, data: Path, vectors: Path, output: Path) -> None:
    config, protocol = read_yaml(ARCHITECTURE), read_yaml(PROTOCOL_FILE)
    if (
        args.stage not in protocol["checkpoints"]
        or args.seed not in protocol["seeds"]
        or args.target not in protocol["application_targets"]
    ):
        raise ValueError("The neural task is outside the frozen training protocol.")
    device = _device(args)
    torch.set_num_threads(2)
    embeddings = EmbeddingIndex(vectors, device)
    raw_train, metadata = load_stage(data, "train", args.stage)
    raw_valid, valid_metadata = load_stage(data, "validation_select", args.stage)
    if metadata["category_sizes"] != valid_metadata["category_sizes"]:
        raise ValueError("The training and validation categorical shapes differ.")
    neural_targets = (
        tuple(config["primary_target_heads"])
        if args.family == "multitask_ft_transformer"
        else (args.target,)
    )
    raw_train = _eligible_inputs(raw_train, metadata, neural_targets, args.label_origin)
    raw_valid = _eligible_inputs(
        raw_valid, valid_metadata, neural_targets, args.label_origin
    )
    training = Partition(raw_train, metadata, embeddings, device, args.label_origin)
    validation = Partition(
        raw_valid, valid_metadata, embeddings, device, args.label_origin
    )
    start = perf_counter()
    inputs = {
        "stage": args.stage,
        "family": args.family,
        "targets": list(neural_targets),
        "seed": args.seed,
        "label_origin": args.label_origin,
        "device": args.device,
        "torch": str(torch.__version__),
        "protocol_sha256": digest(PROTOCOL_FILE),
        "stage_data_sha256": digest(data / "manifest.json"),
        "embedding_cache_sha256": embeddings.manifest_sha256,
        "architecture_config_sha256": digest(ARCHITECTURE),
        "architecture_code_sha256": digest(ROOT / "ml/neural/models.py"),
        "trainer_sha256": digest(Path(__file__)),
        "training_rows": len(training),
        "validation_rows": len(validation),
    }
    manifest = output / "inputs.json"
    if manifest.exists():
        if json.loads(manifest.read_text(encoding="utf-8")) != inputs:
            raise ValueError(
                "This checkpoint was created for a different training task."
            )
    else:
        _atomic_receipt(manifest, inputs)
    torch.manual_seed(args.seed)
    network = build_network(
        args.family,
        training.numeric.shape[1],
        metadata["category_sizes"],
        training.text_indices.shape[1],
        embeddings.dimension,
        neural_targets,
    ).to(device)
    settings = config["training"]
    optimizer = torch.optim.AdamW(
        network.parameters(),
        lr=settings["learning_rate"],
        weight_decay=settings["weight_decay"],
    )
    checkpoint = output / "checkpoint.pt"
    records, attempts, best_loss, best_weights, best_epoch = (
        [],
        0,
        float("inf"),
        None,
        0,
    )
    if checkpoint.exists():
        saved = torch.load(checkpoint, map_location=device, weights_only=True)
        network.load_state_dict(saved["network"])
        optimizer.load_state_dict(saved["optimizer"])
        records, attempts = saved["epochs"], saved["attempts"]
        best_loss, best_weights, best_epoch = (
            saved["best_loss"],
            saved["best_weights"],
            saved["best_epoch"],
        )
    first = len(records)
    emit(
        "Epoch",
        first,
        settings["max_epochs"],
        best_epoch=best_epoch,
        patience=settings["early_stopping_patience"],
        stalled=attempts,
        train_rows=len(training),
        validation_rows=len(validation),
    )
    for epoch in range(first + 1, settings["max_epochs"] + 1):
        if attempts >= settings["early_stopping_patience"]:
            break
        epoch_start = perf_counter()
        loss = _train_epoch(
            network, training, optimizer, settings, args.seed + epoch, device
        )
        valid_loss, _, metrics = _evaluate(network, validation, settings, device)
        records.append(
            {
                "epoch": epoch,
                "train_loss": loss,
                "validation_loss": valid_loss,
                "metrics": metrics,
                "seconds": perf_counter() - epoch_start,
            }
        )
        if valid_loss < best_loss:
            best_loss, best_epoch, attempts = valid_loss, epoch, 0
            best_weights = {
                name: item.detach().cpu().clone()
                for name, item in network.state_dict().items()
            }
        else:
            attempts += 1
        _save_checkpoint(
            checkpoint,
            {
                "network": network.state_dict(),
                "optimizer": optimizer.state_dict(),
                "best_weights": best_weights,
                "best_loss": best_loss,
                "best_epoch": best_epoch,
                "attempts": attempts,
                "epochs": records,
            },
        )
        print(
            f"{args.stage}/{args.family}/{args.seed}: epoch {epoch}, validation loss {valid_loss:.6f}",
            flush=True,
        )
        emit(
            "Epoch",
            epoch,
            settings["max_epochs"],
            seconds=records[-1]["seconds"],
            train_loss=loss,
            validation_loss=valid_loss,
            best=best_loss,
            best_epoch=best_epoch,
            patience=settings["early_stopping_patience"],
            stalled=attempts,
        )
        if args.stop_after is not None and epoch - first >= args.stop_after:
            return
    emit("Saving", len(records), settings["max_epochs"], best_epoch=best_epoch)
    network.load_state_dict(best_weights)
    _, prediction, metrics = _evaluate(network, validation, settings, device)
    artifact = output / "weights.pt"
    _save_checkpoint(artifact, best_weights)
    predictions_path = output / "validation-predictions.npz"
    np.savez(
        predictions_path, **{name: value.numpy() for name, value in prediction.items()}
    )
    roles = validation.roles
    actual = validation.targets(slice(None), prediction)
    by_role = {}
    for label in np.unique(roles):
        population = roles == label
        by_role[label.decode("ascii")] = {
            name: _metric(
                name in network.binary_targets,
                actual[name].cpu().numpy()[population],
                vector.numpy()[population],
            )
            for name, vector in prediction.items()
        }
    _atomic_receipt(
        output / "manifest.json",
        {
            **inputs,
            "records": records,
            "best_epoch": best_epoch,
            "best_validation_loss": best_loss,
            "validation_metrics": metrics,
            "by_role": by_role,
            "elapsed_seconds_final_invocation": perf_counter() - start,
            "weights_sha256": digest(artifact),
            "validation_predictions_sha256": digest(predictions_path),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--vectors", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument(
        "--family",
        choices=("mlp", "ft_transformer", "multitask_ft_transformer"),
        required=True,
    )
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--device", choices=("mps", "cpu"), default="mps")
    parser.add_argument("--target", default="Q")
    parser.add_argument(
        "--label-origin", choices=("potential", "observed"), default="potential"
    )
    parser.add_argument("--stop-after", type=int)
    args = parser.parse_args()
    data, vectors, output = (
        item.resolve() for item in (args.data, args.vectors, args.output)
    )
    if any(
        not item.is_relative_to(ROOT / ".local" / "d3")
        for item in (data, vectors, output)
    ) or (args.stop_after is not None and args.stop_after < 1):
        raise SystemExit("Use local D3 artifacts and a positive optional epoch limit.")
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (output / "manifest.json").exists():
            raise SystemExit("This neural experiment already completed.")
        _run(args, data, vectors, output)


if __name__ == "__main__":
    main()
