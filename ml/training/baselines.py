"""Fit, score and serialize the shared linear and dummy model baselines."""

from itertools import chain

import numpy as np
from scipy.special import expit
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.linear_model import LogisticRegression, Ridge

from ml.evaluation.prediction import binary_metrics, regression_metrics
from ml.features.preprocessing import transform


def feature_columns(state: dict) -> tuple[str, ...]:
    numbers = [f"numeric.{name}" for name in state["numeric"]]
    masks = [f"missing.{name}" for name in state["numeric"]]
    categoricals = [
        f"categorical.{name}.{code}"
        for name, levels in state["categorical"].items()
        for code in range(len(levels) + 2)
    ]
    return tuple(chain(numbers, masks, categoricals))


def input_matrix(snapshots, state: dict) -> np.ndarray:
    vectors = []
    for item in snapshots:
        values = transform(item, state)
        numbers = (values["numeric"][name] for name in state["numeric"])
        masks = (values["missing"][name] for name in state["numeric"])
        categories = (
            values["categorical"][name] == code
            for name, levels in state["categorical"].items()
            for code in range(len(levels) + 2)
        )
        vectors.append(list(chain(numbers, masks, categories)))
    return np.asarray(vectors, dtype=np.float64)


def fit_baseline(
    inputs, targets, kind: str, family: str, config: dict
) -> tuple[object, dict]:
    if kind == "binary":
        definition = config["binary"]
        if set(np.unique(targets)) != {0, 1}:
            raise ValueError("Binary baseline fitting requires both target classes.")
        estimator = (
            DummyClassifier(strategy=definition["dummy"])
            if family == "dummy"
            else LogisticRegression(
                alpha=definition["logistic_alpha"],
                solver="lbfgs",
                max_iter=definition["logistic_max_iter"],
            )
        )
    else:
        definition = config["regression"]
        estimator = (
            DummyRegressor(strategy=definition["dummy"])
            if family == "dummy"
            else Ridge(alpha=definition["ridge_alpha"])
        )
    estimator.fit(inputs, targets)
    result = {"version": "numeric_baseline_v1", "kind": kind, "family": family}
    if family == "linear":
        coefficients = np.asarray(estimator.coef_).ravel()
        bias = np.asarray(estimator.intercept_).item()
        result.update(coefficients=coefficients.tolist(), intercept=float(bias))
    elif kind == "binary":
        result["constant"] = float(
            estimator.class_prior_[list(estimator.classes_).index(1)]
        )
    else:
        result["constant"] = float(estimator.constant_.item())
    return estimator, result


def portable_predict(model: dict, inputs: np.ndarray) -> np.ndarray:
    if model["version"] != "numeric_baseline_v1":
        raise ValueError("Unsupported baseline artifact version.")
    if model["family"] == "dummy":
        return np.full(len(inputs), model["constant"], dtype=float)
    linear = inputs @ np.asarray(model["coefficients"]) + model["intercept"]
    return expit(linear) if model["kind"] == "binary" else np.clip(linear, 0, 1)


def reference_predict(estimator, kind: str, inputs: np.ndarray) -> np.ndarray:
    if kind == "binary":
        return estimator.predict_proba(inputs)[:, list(estimator.classes_).index(1)]
    return np.clip(estimator.predict(inputs), 0, 1)


def measure(kind: str, actual: np.ndarray, predictions: np.ndarray) -> dict:
    if kind == "binary":
        return binary_metrics(actual.tolist(), predictions.tolist())
    return regression_metrics(actual.tolist(), predictions.tolist())
