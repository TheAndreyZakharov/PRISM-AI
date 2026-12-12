"""Fit and apply the same versioned transforms in training and local inference."""

from collections.abc import Iterable
from functools import cache
from hashlib import sha256
from math import isfinite, sqrt
from statistics import fmean, median

from ml.features.stages import (
    CONTRACT,
    StageSnapshot,
    available_features,
    stage_contract,
)

MISSING_CATEGORY = 0
UNKNOWN_CATEGORY = 1


@cache
def contract_sha256() -> str:
    return "sha256:" + sha256(CONTRACT.read_bytes()).hexdigest()


def _value(value, field, kind):
    if value is None:
        return None
    if kind == "number":
        if (
            isinstance(value, bool)
            or not isinstance(value, (float, int))
            or not isfinite(value)
        ):
            raise ValueError(f"Invalid numeric feature {field}.")
        return float(value)
    if not isinstance(value, str):
        raise ValueError(f"Invalid text or category feature {field}.")
    return value.strip() or None


def _numeric_spec(values: list[float]) -> dict:
    if not values:
        return {"center": 0.0, "scale": 1.0, "imputed": 0.0, "observed": 0}
    center = fmean(values)
    scale = sqrt(fmean((value - center) ** 2 for value in values))
    return {
        "center": center,
        "scale": scale or 1.0,
        "imputed": float(median(values)),
        "observed": len(values),
    }


def fit_preprocessor(stage: str, training: Iterable[StageSnapshot]) -> dict:
    """Fit numeric statistics and categories from the caller's training snapshots."""
    fields = available_features(stage)
    numbers = {key: [] for key, spec in fields.items() if spec["type"] == "number"}
    categories = {
        key: set() for key, spec in fields.items() if spec["type"] == "category"
    }
    count = 0
    for item in training:
        if item.stage != stage or item.features.keys() != fields.keys():
            raise ValueError("Training snapshot does not match the feature stage.")
        for key, controls in numbers.items():
            if (value := _value(item.features[key], key, "number")) is not None:
                controls.append(value)
        for key, controls in categories.items():
            if (value := _value(item.features[key], key, "category")) is not None:
                controls.add(value)
        count += 1
    if not count:
        raise ValueError(f"No training snapshots reached {stage}.")
    return {
        "contract": stage_contract()["version"],
        "contract_sha256": contract_sha256(),
        "stage": stage,
        "training_rows": count,
        "numeric": {key: _numeric_spec(values) for key, values in numbers.items()},
        "categorical": {
            key: {value: index + 2 for index, value in enumerate(sorted(values))}
            for key, values in categories.items()
        },
        "text": [key for key, spec in fields.items() if spec["type"] == "text"],
    }


def transform(snapshot: StageSnapshot, state: dict) -> dict:
    """Standardize numbers, retain explicit null masks and encode unseen categories."""
    fields = available_features(snapshot.stage)
    if (
        state["stage"] != snapshot.stage
        or state["contract"] != stage_contract()["version"]
        or state["contract_sha256"] != contract_sha256()
        or snapshot.features.keys() != fields.keys()
    ):
        raise ValueError("Preprocessor and feature snapshot are incompatible.")
    numeric, masks, categorical, text = {}, {}, {}, {}
    for key, specification in fields.items():
        kind = specification["type"]
        raw = _value(snapshot.features[key], key, kind)
        match kind:
            case "number":
                stats = state["numeric"][key]
                masks[key] = raw is None
                value = stats["imputed"] if raw is None else raw
                numeric[key] = (value - stats["center"]) / stats["scale"]
            case "category":
                vocabulary = state["categorical"][key]
                categorical[key] = (
                    MISSING_CATEGORY
                    if raw is None
                    else vocabulary.get(raw, UNKNOWN_CATEGORY)
                )
            case "text":
                text[key] = raw
            case _:
                raise ValueError(f"Unsupported feature kind {kind}.")
    return {
        "numeric": numeric,
        "missing": masks,
        "categorical": categorical,
        "text": text,
    }
