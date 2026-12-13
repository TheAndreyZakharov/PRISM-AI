"""Run a registered model against a confirmed stage snapshot locally."""

import json
from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np
import torch
import yaml

from ml.artifact_io import digest
from ml.features.preprocessing import transform
from ml.features.stages import StageSnapshot
from ml.inference.bundle import load_manifest
from ml.inference.replay import run_export
from ml.inference.stage_model import (
    explain,
    new_network,
    pack_features,
    unavailable_reason,
)
from ml.text.embeddings import CONFIG, RECEIPT, LocalTextEncoder


class LocalPredictor:
    def __init__(self, directory: Path):
        self.directory = directory.resolve(strict=True)
        self.manifest = load_manifest(self.directory, approved=True)
        if (
            digest(CONFIG) != self.manifest["encoder_config_sha256"]
            or digest(RECEIPT) != self.manifest["encoder_receipt_sha256"]
        ):
            raise ValueError(
                "The installed text encoder differs from the approved model."
            )
        self.states = json.loads(
            (self.directory / "preprocessors.json").read_text(encoding="utf-8")
        )

    @cached_property
    def encoder(self):
        return LocalTextEncoder(
            yaml.safe_load(CONFIG.read_text(encoding="utf-8")), "cpu"
        )

    @lru_cache(maxsize=5)
    def exported(self, stage):
        entry = self.manifest["stages"][stage]
        return torch.export.load(self.directory / entry["export"]).module()

    @lru_cache(maxsize=5)
    def attribution_network(self, stage):
        entry = self.manifest["stages"][stage]
        network = new_network(self.states[stage], self.manifest["text_dimension"])
        network.load_state_dict(
            torch.load(
                self.directory / entry["weights"], weights_only=True, map_location="cpu"
            )
        )
        return network

    @torch.inference_mode()
    def predict(self, snapshot: StageSnapshot):
        stage = snapshot.stage
        state = self.states[stage]
        values = transform(snapshot, state)
        if reason := unavailable_reason(values):
            return {"status": "unavailable", "reason": reason}
        embeddings = np.stack(
            (
                self.encoder.encode([values["text"]["vacancy_text"]], "vacancy"),
                self.encoder.encode([values["text"]["resume_text"]], "resume"),
            ),
            axis=1,
        )
        features = pack_features([values], state, embeddings)
        scores = run_export(
            self.exported(stage), features.tensors(), self.manifest["export_batch_size"]
        )[0]
        prediction = dict(
            zip(self.manifest["output_columns"], scores.tolist(), strict=True)
        )
        spec = self.manifest["stages"][stage]
        policy = self.manifest["explanation_policy"]
        attribution = explain(
            self.attribution_network(stage),
            features,
            state,
            spec["calibrators"],
            self.manifest["quality_weights"],
            seed=policy["seed"],
            permutations=policy["permutations"],
        )
        if (
            abs(attribution["prediction_q"] - prediction["Q"])
            > self.manifest["replay_absolute_tolerance"]
        ):
            raise ValueError(
                "The installed explanation network disagrees with its predictor."
            )
        return {
            "status": "available",
            "stage": stage,
            "cutoff": snapshot.cutoff.isoformat(),
            "version": self.manifest["version"],
            "prediction": prediction,
            "attribution": attribution,
        }
