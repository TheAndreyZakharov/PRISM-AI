"""Load and run the separately evaluated local vacancy cost and time models."""

import json
from functools import lru_cache
from math import isfinite
from pathlib import Path

import numpy as np

from ml.artifact_io import digest
from ml.features.preprocessing import transform
from ml.features.stages import StageSnapshot

ARTIFACT = "vacancy-cost-time-v1"
TARGETS = ("cost", "time")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def load_projections(directory: Path, evaluation_hash: str) -> dict:
    """Verify the exact model files used in the final evaluation."""
    evaluation_path = directory / "final-evaluation.json"
    if digest(evaluation_path) != evaluation_hash:
        raise ValueError("The approved final evaluation has changed.")
    evaluation = _read(evaluation_path)
    approved = _read(directory / "manifest.json")
    artifact = approved.get("vacancy_artifact", f"../{ARTIFACT}")
    root = (directory / artifact).resolve()
    if not root.is_relative_to(directory.parent.resolve()):
        raise ValueError("The vacancy artifact must remain inside the local registry.")
    manifest_path = root / "manifest.json"
    if digest(manifest_path) != evaluation["vacancy_forecasts_sha256"]:
        raise ValueError("The vacancy forecast manifest differs from final evaluation.")
    manifest = _read(manifest_path)
    if (
        manifest["stage_matrices_sha256"] != approved["lineage"]["stage_data_sha256"]
        or manifest["release_sha256"] != evaluation["dataset_sha256"]
        or manifest["cost_unit"] != "RUB"
        or manifest["target_transform"] != "log1p"
        or set(manifest["results"]) != set(evaluation["stages"])
    ):
        raise ValueError("Vacancy forecast data and units must match final evaluation.")
    models = {}
    for stage, metrics in evaluation["stages"].items():
        if any(
            metrics["vacancy_forecasts"][key]["passed"] is not True for key in TARGETS
        ):
            raise ValueError(f"The vacancy estimates were not approved at {stage}.")
        path = root / f"{stage}.json"
        if (
            not path.resolve().is_relative_to(root.resolve())
            or digest(path) != manifest["results"][stage]["artifact_sha256"]
        ):
            raise ValueError(f"The vacancy estimate file has changed at {stage}.")
        payload = _read(path)
        if payload["stage"] != stage:
            raise ValueError("The vacancy estimate does not match its checkpoint.")
        models[stage] = {key: payload["models"][f"{key}/huber"] for key in TARGETS}
    return models


def project_vacancy(
    models: dict, snapshot: StageSnapshot, state: dict
) -> tuple[float, float]:
    values = transform(snapshot, state)
    numbers = [values["numeric"][name] for name in state["numeric"]]
    missing = [values["missing"][name] for name in state["numeric"]]
    categories = [
        values["categorical"][name] == level
        for name, levels in state["categorical"].items()
        for level in range(len(levels) + 2)
    ]
    vector = np.asarray(numbers + missing + categories, dtype=np.float32)

    def projection(model: dict) -> float:
        coefficients = np.asarray(model["coefficients"], dtype=np.float64)
        if coefficients.shape != vector.shape:
            raise ValueError("Incompatible vacancy estimate feature vector.")
        with np.errstate(over="ignore"):
            value = float(np.expm1(vector @ coefficients + model["intercept"]))
        if not isfinite(value):
            raise ValueError("The vacancy estimate must be finite.")
        return max(0.0, value)

    stage = models[snapshot.stage]
    return projection(stage["cost"]), projection(stage["time"])
