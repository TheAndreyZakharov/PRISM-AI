"""Source-specific diagnostic fits whose outputs contain aggregate results only."""

import warnings
from collections import Counter
from typing import Any

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier, CatBoostRegressor
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    log_loss,
    mean_absolute_error,
    precision_recall_curve,
    r2_score,
    roc_auc_score,
    roc_curve,
    root_mean_squared_error,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ml.data_generation.profile_statistics import ProfileFrame, scalar


def token_shape_frame(frame: ProfileFrame, diagnostic: dict[str, Any]) -> ProfileFrame:
    token_field, label_field = diagnostic["token_columns"]
    observations = []
    for tokens, tags in frame.raw[[token_field, label_field]].itertuples(
        index=False, name=None
    ):
        if not isinstance(tokens, list) or not isinstance(tags, list):
            raise ValueError("Token annotations must be arrays.")
        for token, tag in zip(tokens, tags, strict=True):
            if tag not in {"B", "I", "O"}:
                raise ValueError("Unexpected SkillSpan BIO tag.")
            observations.append(
                {
                    "token_length": len(token),
                    "is_digit": int(token.isdigit()),
                    "is_title_case": int(token.istitle()),
                    "contains_hyphen": int("-" in token),
                    "is_upper_case": int(token.isupper()),
                    diagnostic["target"]: "outside" if tag == "O" else "skill",
                }
            )
    derived = pd.DataFrame(observations)
    return ProfileFrame(
        derived,
        derived[diagnostic["features"]],
        derived[[diagnostic["target"]]],
        pd.DataFrame(index=derived.index),
    )


def task_data(
    frame: ProfileFrame, diagnostic: dict[str, Any]
) -> tuple[pd.DataFrame, pd.Series, list[str]]:
    features = diagnostic["features"]
    train_columns = frame.features()
    goal = diagnostic["target"]
    if goal in features or not set(features) <= set(train_columns):
        raise ValueError(f"Diagnostic input shape is invalid for target {goal!r}.")
    classification = diagnostic["kind"] == "classification"
    y = (
        (
            frame.categorical[goal]
            if goal in frame.categorical
            else frame.raw[goal].astype("string")
        )
        if classification
        else frame.numeric[goal]
    )
    valid = y.notna()
    x = train_columns.loc[valid, features].copy()
    categories = [column for column in x if column in frame.categorical]
    for name in categories:
        x[name] = x[name].astype(object).where(x[name].notna(), "__missing__")
    return x, y[valid], categories


def baseline(
    x: pd.DataFrame,
    y: pd.Series,
    category: list[str],
    diagnostic: dict[str, Any],
    seed: int,
) -> Pipeline:
    numeric = [c for c in x if c not in category]
    preprocessor = ColumnTransformer(
        [
            (
                "numeric",
                Pipeline(
                    [
                        (
                            "imputation",
                            SimpleImputer(strategy="median", keep_empty_features=True),
                        ),
                        ("scale", StandardScaler()),
                    ]
                ),
                numeric,
            ),
            (
                "category",
                OneHotEncoder(handle_unknown="ignore", min_frequency=10),
                category,
            ),
        ]
    )
    estimator = (
        LogisticRegression(max_iter=500, random_state=seed)
        if diagnostic["kind"] == "classification"
        else Ridge(alpha=1.0, solver="lsqr")
    )
    return Pipeline([("preprocessing", preprocessor), ("estimate", estimator)]).fit(
        x, y
    )


def boosted(
    x: pd.DataFrame,
    y: pd.Series,
    category: list[str],
    diagnostic: dict[str, Any],
    seed: int,
    validation: tuple[pd.DataFrame, pd.Series] | None,
) -> Any:
    estimator = (
        CatBoostClassifier
        if diagnostic["kind"] == "classification"
        else CatBoostRegressor
    )
    model = estimator(
        iterations=140,
        depth=5,
        learning_rate=0.08,
        random_seed=seed,
        thread_count=3,
        verbose=False,
        allow_writing_files=False,
    )
    params = {"eval_set": validation, "early_stopping_rounds": 15} if validation else {}
    return model.fit(x, y, cat_features=category, **params)


def calibration_points(
    probabilities: np.ndarray, outcome: np.ndarray
) -> list[dict[str, Any]]:
    groups = np.minimum(9, (probabilities * 10).astype(int))
    return [
        {
            "bin": i,
            "n": int(sum(keep)),
            "predicted": float(probabilities[keep].mean()),
            "observed": float(outcome[keep].mean()),
        }
        for i in range(10)
        if (keep := groups == i).any()
    ]


def classifier_report(
    y: np.ndarray, predictions: np.ndarray, labels: list[str]
) -> dict[str, Any]:
    encoded = np.column_stack([y == label for label in labels])
    chosen = np.asarray(labels)[np.argmax(predictions, axis=1)]
    points = calibration_points(predictions.max(axis=1), chosen == y)
    report = {
        "n": len(y),
        "labels": labels,
        "accuracy": scalar(accuracy_score(y, chosen)),
        "balanced_accuracy": scalar(balanced_accuracy_score(y, chosen)),
        "f1_macro": scalar(
            f1_score(y, chosen, labels=labels, average="macro", zero_division=0)
        ),
        "log_loss": scalar(log_loss(y, predictions, labels=labels)),
        "brier_sum_over_classes": scalar(
            ((predictions - encoded) ** 2).sum(axis=1).mean()
        ),
        "confusion": confusion_matrix(y, chosen, labels=labels).tolist(),
        "top_label_calibration": points,
        "top_label_ece": sum(
            abs(point["predicted"] - point["observed"]) * point["n"] / len(y)
            for point in points
        ),
        "curves": [],
    }
    for index, label in enumerate(labels):
        binary = encoded[:, index]
        p = predictions[:, index]
        if not binary.any() or binary.all():
            continue
        fpr, tpr, _ = roc_curve(binary, p)
        precision, recall, _ = precision_recall_curve(binary, p)
        grid = np.linspace(0, 1, 41)
        report["curves"].append(
            {
                "label": label,
                "roc_auc": scalar(roc_auc_score(binary, p)),
                "average_precision": scalar(average_precision_score(binary, p)),
                "fpr": grid.tolist(),
                "tpr": np.interp(grid, fpr, tpr).tolist(),
                "recall": grid.tolist(),
                "precision": np.interp(grid, recall[::-1], precision[::-1]).tolist(),
                "calibration": calibration_points(p, binary),
            }
        )
    return report


def regressor_report(y: np.ndarray, predictions: np.ndarray) -> dict[str, Any]:
    hist, x, z = np.histogram2d(y, predictions, bins=18)
    counts, edges = np.histogram(predictions - y, bins=25)
    return {
        "n": len(y),
        "mae": scalar(mean_absolute_error(y, predictions)),
        "rmse": scalar(root_mean_squared_error(y, predictions)),
        "r2": scalar(r2_score(y, predictions)) if len(y) > 1 else None,
        "actual_vs_predicted": {
            "actual_edges": x.tolist(),
            "prediction_edges": z.tolist(),
            "counts": hist.astype(int).tolist(),
        },
        "residuals": {"edges": edges.tolist(), "counts": counts.tolist()},
    }


def evaluate(
    model: Any,
    kind: str,
    x: pd.DataFrame,
    y: pd.Series,
    calibration: tuple[pd.DataFrame, pd.Series] | None,
    seed: int,
) -> dict[str, Any]:
    if kind == "regression":
        return regressor_report(y.to_numpy(dtype=float), model.predict(x))
    labels = sorted(str(label) for label in model.classes_)
    if not set(y) <= set(labels):
        return {"status": "test_label_absent_from_train", "n": len(y)}
    index = [list(map(str, model.classes_)).index(label) for label in labels]
    p = np.asarray(model.predict_proba(x))[:, index]
    report = classifier_report(y.to_numpy(dtype=str), p, labels)
    if calibration is not None:
        cx, cy = calibration
        if set(cy) == set(labels) and min(Counter(cy).values()) >= 5:
            cp = np.asarray(model.predict_proba(cx))[:, index]
            calibrator = LogisticRegression(max_iter=500, random_state=seed)
            calibrator.fit(np.log(np.clip(cp, 1e-9, 1)), cy)
            calibrated = calibrator.predict_proba(np.log(np.clip(p, 1e-9, 1)))
            report["calibrated"] = classifier_report(
                y.to_numpy(dtype=str), calibrated, labels
            )
        else:
            report["calibration_status"] = "insufficient_calibration_classes"
    return report


def run_diagnostics(
    train: ProfileFrame,
    selection: ProfileFrame,
    calibration: ProfileFrame,
    test: ProfileFrame,
    diagnostic: dict[str, Any],
    seed: int,
    temporal: tuple[ProfileFrame, ProfileFrame] | None = None,
) -> dict[str, Any]:
    if "token_columns" in diagnostic:
        train, selection, calibration, test = (
            token_shape_frame(frame, diagnostic)
            for frame in (train, selection, calibration, test)
        )
    x, y, category = task_data(train, diagnostic)
    sx, sy, _ = task_data(selection, diagnostic)
    cx, cy, _ = task_data(calibration, diagnostic)
    tx, ty, _ = task_data(test, diagnostic)
    kind = diagnostic["kind"]
    if min(map(len, (x, sx, tx))) < 10 or y.nunique() < 2:
        return {
            "status": "insufficient_observations",
            "n": {"train": len(x), "selection": len(sx), "test": len(tx)},
        }
    validation = (sx, sy) if kind == "regression" or set(sy) == set(y) else None
    models = [
        (
            "ridge" if kind == "regression" else "logistic",
            baseline(x, y, category, diagnostic, seed),
        ),
        ("catboost", boosted(x, y, category, diagnostic, seed, validation)),
    ]
    result = {
        "status": "completed",
        "kind": kind,
        "target": diagnostic["target"],
        "features": diagnostic["features"],
        "limitation": diagnostic["limitation"],
        "counts": {
            "train": len(x),
            "selection": len(sx),
            "calibration": len(cx),
            "test": len(tx),
        },
        "seed": seed,
        "models": {},
    }
    for name, model in models:
        result["models"][name] = {
            "validation_select": evaluate(model, kind, sx, sy, None, seed),
            "test": evaluate(model, kind, tx, ty, (cx, cy), seed),
        }
        if name == "catboost":
            result["models"][name]["iterations"] = int(model.tree_count_)
    if temporal:
        px, py, types = task_data(temporal[0], diagnostic)
        vx, vy, _ = task_data(temporal[1], diagnostic)
        if min(len(px), len(vx)) >= 10 and py.nunique() > 1:
            times = {}
            for name, estimator in [(models[0][0], baseline), ("catboost", boosted)]:
                arguments = (px, py, types, diagnostic, seed)
                fit = (
                    estimator(*arguments, None)
                    if name == "catboost"
                    else estimator(*arguments)
                )
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore", message="y_pred contains classes not in y_true"
                    )
                    times[name] = evaluate(fit, kind, vx, vy, None, seed)
            result["temporal"] = {
                "train": len(px),
                "validation": len(vx),
                "models": times,
            }
        else:
            result["temporal"] = {
                "status": "insufficient_observations",
                "train": len(px),
                "validation": len(vx),
            }
    return result
