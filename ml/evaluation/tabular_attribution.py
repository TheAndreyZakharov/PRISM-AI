"""Aggregate held-out attribution for the existing CatBoost quality comparators."""

import json
from pathlib import Path

import joblib
import numpy as np
from catboost import Pool
from matplotlib.figure import Figure

from ml.artifact_io import digest, write_json
from ml.evaluation.model_charts import _save
from ml.modeling.matrices import load_stage, tabular_matrix

STAGES = ("match", "screening", "assessment", "interview", "offer")
SEED = 20261030
ROOT = Path(__file__).resolve().parents[2]
MATRICES = ROOT / ".local/d3/stage-data-v1"
MODELS = ROOT / ".local/d3/training-runs/fresh-v1/classical"
OUTPUT = ROOT / "reports/evaluation"


def audit(stage):
    directory = MODELS / f"{stage}-Q-catboost"
    manifest = json.loads((directory / "manifest.json").read_text())
    model_file = directory / f"seed-{SEED}.joblib"
    refit = next(item for item in manifest["refits"] if item["seed"] == SEED)
    if (
        digest(model_file) != refit["artifact_sha256"]
        or digest(MATRICES / "manifest.json") != manifest["stage_data_sha256"]
    ):
        raise ValueError(f"Unverified study artifact: {stage}")
    inputs, meta = load_stage(MATRICES, "validation_select", stage)
    matrix = tabular_matrix(inputs, meta["category_sizes"])
    reference = directory / f"seed-{SEED}-validation.npy"
    if digest(reference) != refit["validation_predictions_sha256"]:
        raise ValueError(f"Unverified validation predictions: {stage}")
    model = joblib.load(model_file)
    saved = np.load(reference, allow_pickle=False)
    rng = np.random.default_rng(SEED)
    indices = np.sort(
        rng.choice(len(matrix), size=min(768, len(matrix)), replace=False)
    )
    values = matrix[indices]
    target = inputs["potential"][indices, meta["target_columns"].index("Q")]
    prediction = model.predict(values, thread_count=2)
    np.testing.assert_allclose(np.clip(prediction, 0, 1), saved[indices], atol=1e-8)
    contributions = model.get_feature_importance(
        Pool(values), type="ShapValues", thread_count=2
    )
    np.testing.assert_allclose(contributions.sum(axis=1), prediction, atol=1e-8)
    names = meta["numeric_features"]
    groups = {name: [i, i + len(names)] for i, name in enumerate(names)}
    position = len(names) * 2
    for name, width in zip(
        meta["categorical_features"], meta["category_sizes"], strict=True
    ):
        groups[name] = list(range(position, position + width))
        position += width
    base = np.abs(target - saved[indices]).mean()
    summary = {}
    for name, columns in groups.items():
        shap = contributions[:, columns].sum(axis=1)
        shuffled = values.copy()
        shuffled[:, columns] = values[rng.permutation(len(values))][:, columns]
        permuted = np.clip(model.predict(shuffled, thread_count=2), 0, 1)
        summary[name] = {
            "mean_absolute_shap": float(np.abs(shap).mean()),
            "permuted_mae_increase": float(np.abs(target - permuted).mean() - base),
            "shap_quantiles": np.quantile(
                shap, [0.05, 0.25, 0.50, 0.75, 0.95]
            ).tolist(),
        }
    numeric = max(names, key=lambda name: summary[name]["mean_absolute_shap"])
    i, missing = groups[numeric]
    x = values[:, i]
    observed = values[:, missing] == 0
    edges = (
        np.unique(np.quantile(x[observed], np.linspace(0, 1, 9)))
        if observed.any()
        else []
    )
    groups_shap = contributions[:, [i, missing]].sum(axis=1)
    dependence = []
    if len(edges) > 1:
        bucket = np.searchsorted(edges[1:-1], x, side="right")
        for b in range(len(edges) - 1):
            mask = observed & (bucket == b)
            if mask.sum() >= 10:
                dependence.append(
                    {
                        "n": int(mask.sum()),
                        "standardized_input_mean": float(x[mask].mean()),
                        "mean_shap": float(groups_shap[mask].mean()),
                    }
                )
    return {
        "n": len(indices),
        "model": digest(model_file),
        "features": summary,
        "dependence_feature": numeric,
        "dependence": dependence,
    }


def main():
    result = {stage: audit(stage) for stage in STAGES}
    figure = Figure(figsize=(13, 14), layout="constrained")
    for row, (stage, report) in zip(figure.subplots(5, 3), result.items(), strict=True):
        bars, summary, dependence = row
        top = sorted(
            report["features"],
            key=lambda key: report["features"][key]["mean_absolute_shap"],
        )[-5:]
        fields = [report["features"][key] for key in top]
        bars.barh(top, [item["mean_absolute_shap"] for item in fields])
        bars.set_title(f"{stage} · mean |SHAP| · n={report['n']}")
        for y, item in enumerate(fields):
            low, q1, middle, q3, high = item["shap_quantiles"]
            summary.plot([low, high], [y, y], color="#64748b")
            summary.plot([q1, q3], [y, y], linewidth=5, color="#2563a6")
            summary.scatter([middle], [y], color="#152943")
        summary.set(
            yticks=range(len(top)), yticklabels=top, title="SHAP summary, 5–95%"
        )
        points = report["dependence"]
        dependence.plot(
            [p["standardized_input_mean"] for p in points],
            [p["mean_shap"] for p in points],
            marker="o",
        )
        dependence.set(
            title=report["dependence_feature"],
            xlabel="Standardized input",
            ylabel="Mean SHAP by bin",
        )
    certificate = {
        "dataset": "synthetic-v1",
        "partition": "validation_select",
        "target": "potential_Q",
        "family": "catboost",
        "seed": SEED,
        "interpretation": "Grouped marginal permutation and tree SHAP describe model behavior. Correlated inputs can share or shift attributed influence. Neither diagnostic establishes causality.",
        "stages": result,
    }
    write_json(OUTPUT / "tabular-attribution-v1.json", certificate)
    _save(figure, OUTPUT / "tabular-attribution-v1.svg")


if __name__ == "__main__":
    main()
