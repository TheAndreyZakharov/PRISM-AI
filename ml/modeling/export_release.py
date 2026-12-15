"""Export a frozen candidate and verify five stages in a separate local process."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT
from ml.inference.stage_model import new_network
from ml.modeling.calibrate_release import D3, D4, read
from ml.modeling.embedding_index import EmbeddingIndex
from ml.modeling.matrices import load_stage
from ml.modeling.stage_data import PROTOCOL_FILE
from ml.neural.models import ARCHITECTURE
from ml.text.embeddings import CONFIG, RECEIPT

D5 = ROOT / ".local/d5"
DATASET_ARTIFACTS = {
    "synthetic-v1": (D3 / "stage-data-v1", D3 / "e5-cache-v1"),
    "synthetic-v2": (D3 / "stage-data-v2", D3 / "e5-cache-v2"),
}
EXPORT_BATCH_SIZE = 32
OUTPUT_COLUMNS = ["P", "R12", "A", "V", "Q", "Q_lower", "Q_upper"]


class Predict(torch.nn.Module):
    def __init__(self, network, config, weights):
        super().__init__()
        self.network = network
        self.slope_r12 = config["calibrators"]["R12"]["slope"]
        self.intercept_r12 = config["calibrators"]["R12"]["intercept"]
        self.slope_a = config["calibrators"]["A"]["slope"]
        self.intercept_a = config["calibrators"]["A"]["intercept"]
        self.weight_p = weights["performance"]
        self.weight_r12 = weights["retention_12m"]
        self.weight_a = weights["adaptation"]
        self.weight_v = weights["ramp_up_speed"]
        self.radius = config["q_interval_radius"]

    def forward(self, numeric, missing, categorical, text):
        heads = self.network(numeric, missing, categorical, text)
        p, v = heads["P"], heads["V"]
        r12 = (self.slope_r12 * heads["R12"] + self.intercept_r12).sigmoid()
        a = (self.slope_a * heads["A"] + self.intercept_a).sigmoid()
        q = (
            self.weight_p * p
            + self.weight_r12 * r12
            + self.weight_a * a
            + self.weight_v * v
        )
        return torch.stack(
            (
                p,
                r12,
                a,
                v,
                q,
                (q - self.radius).clamp(0, 1),
                (q + self.radius).clamp(0, 1),
            ),
            dim=1,
        )


def _inputs(data, embeddings, count):
    rows = slice(0, count)
    return (
        torch.from_numpy(data["numeric"][rows]),
        torch.from_numpy(data["missing"][rows]),
        torch.from_numpy(data["categorical"][rows].astype(np.int64)),
        embeddings.vectors[embeddings.locations(data["text_keys"][rows])],
    )


def _verify_lineage(candidate):
    for path, checksum in (
        (ARCHITECTURE, candidate["lineage"]["architecture_config_sha256"]),
        (
            ROOT / "ml/neural/models.py",
            candidate["lineage"]["architecture_code_sha256"],
        ),
        (PROTOCOL_FILE, candidate["lineage"]["protocol_sha256"]),
        (CONFIG, candidate["encoder_config_sha256"]),
        (RECEIPT, candidate["encoder_receipt_sha256"]),
    ):
        if digest(path) != checksum:
            raise ValueError(f"Drift in the frozen candidate input {path.name}.")


@torch.inference_mode()
def export(candidate_path: Path, destination: Path):
    if destination.exists():
        raise FileExistsError(destination)
    candidate = read(candidate_path / "manifest.json")
    _verify_lineage(candidate)
    try:
        stage_data_path, embedding_path = DATASET_ARTIFACTS[candidate["dataset"]]
    except KeyError as error:
        raise ValueError("The candidate names an unsupported dataset.") from error
    states = read(candidate_path / "preprocessors.json")
    if (
        digest(candidate_path / "preprocessors.json")
        != candidate["preprocessors_sha256"]
    ):
        raise ValueError("Candidate preprocessors failed verification.")
    stage_data = stage_data_path
    embeddings = EmbeddingIndex(embedding_path, torch.device("cpu"))
    if (
        embeddings.manifest_sha256 != candidate["lineage"]["embedding_cache_sha256"]
        or digest(stage_data / "manifest.json")
        != candidate["lineage"]["stage_data_sha256"]
    ):
        raise ValueError("Export fixtures differ from the candidate training inputs.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    with tempfile.TemporaryDirectory(
        dir=destination.parent, prefix="export-"
    ) as temporary:
        output = Path(temporary) / "bundle"
        output.mkdir()
        shutil.copyfile(
            candidate_path / "preprocessors.json", output / "preprocessors.json"
        )
        file_paths = ["preprocessors.json"]
        for stage, spec in candidate["stages"].items():
            path = candidate_path / spec["weights"]
            if digest(path) != spec["weights_sha256"]:
                raise ValueError(f"Candidate weights changed for {stage}.")
            validation, _ = load_stage(stage_data, "validation_select", stage)
            fixture = _inputs(validation, embeddings, count=EXPORT_BATCH_SIZE)
            source_run = D3 / "training-runs" / candidate["source_run"]
            source = (
                source_run
                / "neural"
                / f"potential-{stage}-multitask_ft_transformer-Q-{spec['seed']}"
            )
            source_manifest = read(source / "manifest.json")
            predictions = source / "validation-predictions.npz"
            if digest(predictions) != source_manifest["validation_predictions_sha256"]:
                raise ValueError(f"Changed D3 reference predictions for {stage}.")
            network = new_network(states[stage], candidate["text_dimension"])
            network.load_state_dict(
                torch.load(path, weights_only=True, map_location="cpu")
            )
            raw = network.predictions(network(*fixture))
            with np.load(predictions, allow_pickle=False) as references:
                d3_delta = max(
                    float(
                        np.max(
                            np.abs(references[key][:EXPORT_BATCH_SIZE] - value.numpy())
                        )
                    )
                    for key, value in raw.items()
                )
            if d3_delta > candidate["replay_absolute_tolerance"]:
                raise ValueError(f"{stage} training replay delta {d3_delta:.8f}.")
            predictor = Predict(network, spec, candidate["quality_weights"]).eval()
            exported = torch.export.export(predictor, fixture)
            model_name, fixture_name = f"{stage}.pt2", f"{stage}-reference.npz"
            torch.export.save(exported, output / model_name)
            np.savez(
                output / fixture_name,
                numeric=fixture[0].numpy(),
                missing=fixture[1].numpy(),
                categories=fixture[2].numpy(),
                text=fixture[3].numpy(),
                expected=predictor(*fixture).numpy(),
            )
            shutil.copyfile(path, output / spec["weights"])
            file_paths.extend([model_name, fixture_name, spec["weights"]])
            spec.update(
                export=model_name,
                reference=fixture_name,
                training_replay_max_delta=d3_delta,
            )
        manifest = {
            **candidate,
            "status": "exported",
            "candidate_manifest_sha256": digest(candidate_path / "manifest.json"),
            "output_columns": OUTPUT_COLUMNS,
            "export_batch_size": EXPORT_BATCH_SIZE,
            "files": {name: digest(output / name) for name in file_paths},
        }
        write_json(output / "manifest.json", manifest)
        verify = subprocess.run(
            [sys.executable, "-m", "ml.inference.replay", str(output)],
            check=False,
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        if verify.returncode:
            raise RuntimeError(
                f"Separate-process model replay failed:\n{verify.stderr}"
            )
        write_json(output / "replay.json", json.loads(verify.stdout))
        manifest["files"]["replay.json"] = digest(output / "replay.json")
        write_json(output / "manifest.json", manifest)
        output.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="candidate-v1")
    args = parser.parse_args()
    if Path(args.version).name != args.version or args.version in {".", ".."}:
        raise ValueError("Use a local candidate version.")
    export(D4 / args.version, D5 / args.version / "bundle")


if __name__ == "__main__":
    main()
