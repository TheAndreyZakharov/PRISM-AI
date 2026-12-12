"""Render aggregate development-model diagnostics without exposing example data."""

from collections.abc import Iterable, Sequence
from pathlib import Path

import matplotlib
import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_curve, roc_curve

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402

from ml.evaluation.prediction import binary_metrics  # noqa: E402

ACCENT = "#945335"
DARK = "#223146"


def _save(figure, path: Path) -> None:
    try:
        with matplotlib.rc_context({"svg.hashsalt": path.name}):
            figure.savefig(path, metadata={"Date": None}, bbox_inches="tight", dpi=120)
        if path.suffix == ".svg":
            svg = path.read_text(encoding="utf-8")
            path.write_text(
                "\n".join(line.rstrip() for line in svg.splitlines()) + "\n",
                encoding="utf-8",
            )
    finally:
        plt.close(figure)


def _unavailable(axis, reason: str) -> None:
    axis.text(0.5, 0.5, reason, ha="center", va="center", transform=axis.transAxes)
    axis.set_xticks([])
    axis.set_yticks([])


def _regression(axes, actual, forecast) -> None:
    comparison, residual, *unused = axes
    for axis in unused:
        axis.set_axis_off()
    comparison.set(xlabel="Actual", ylabel="Predicted", title="Actual vs. predicted")
    residual.set(xlabel="Predicted − actual", ylabel="Count", title="Residuals")
    if not len(actual):
        for axis in (comparison, residual):
            _unavailable(axis, "No observed outcomes")
        return
    lower = min(actual.min(), forecast.min())
    upper = max(actual.max(), forecast.max())
    lower, upper = (lower - 0.5, upper + 0.5) if lower == upper else (lower, upper)
    bins = np.linspace(lower, upper, 26)
    density, _, _ = np.histogram2d(actual, forecast, bins=(bins, bins))
    comparison.imshow(
        np.log1p(density.T),
        origin="lower",
        extent=(lower, upper, lower, upper),
        aspect="auto",
        cmap="copper_r",
        interpolation="nearest",
    )
    comparison.plot([lower, upper], [lower, upper], "--", color=DARK, linewidth=1)
    residual.hist(forecast - actual, bins=24, color=ACCENT)
    residual.axvline(0, color=DARK, linewidth=1)


def _binary(axes, actual, forecast) -> None:
    roc, pr, confusion, calibration = axes
    roc.set(xlabel="False positive rate", ylabel="True positive rate", title="ROC")
    pr.set(xlabel="Recall", ylabel="Precision", title="Precision–recall")
    confusion.set(xlabel="Predicted", ylabel="Actual", title="Confusion at 0.50")
    calibration.set(
        xlabel="Mean predicted probability", ylabel="Observed rate", title="Calibration"
    )
    if not len(actual):
        for axis in axes:
            _unavailable(axis, "No observed outcomes")
        return
    if len(np.unique(actual)) == 2:
        fpr, tpr, _ = roc_curve(actual, forecast)
        precision, recall, _ = precision_recall_curve(actual, forecast)
        roc.plot(fpr, tpr, color=ACCENT)
        roc.plot([0, 1], [0, 1], ":", color=DARK)
        pr.plot(recall, precision, color=ACCENT)
        pr.axhline(actual.mean(), linestyle=":", color=DARK)
    else:
        for axis in (roc, pr):
            _unavailable(axis, "Only one observed class")
    counts = confusion_matrix(actual, forecast >= 0.5, labels=[0, 1])
    confusion.imshow(np.log1p(counts), cmap="copper_r")
    confusion.set(xticks=[0, 1], yticks=[0, 1])
    for i, j in np.ndindex(counts.shape):
        color = "white" if counts[i, j] == counts.max() else DARK
        confusion.text(j, i, str(counts[i, j]), ha="center", va="center", color=color)
    cells = binary_metrics(actual, forecast)["calibration_bins"]
    calibration.plot([0, 1], [0, 1], ":", color=DARK)
    calibration.scatter(
        [cell["predicted"] for cell in cells],
        [cell["observed"] for cell in cells],
        s=[16 + 100 * cell["n"] / len(actual) for cell in cells],
        color=ACCENT,
    )
    for axis in (roc, pr, calibration):
        axis.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02))


def predictions_chart(
    path: Path,
    diagnostics: Sequence[tuple[str, str, np.ndarray, np.ndarray]],
) -> None:
    """Show one aggregate row per task or seed from a common evaluation cohort."""
    columns = 4 if any(kind == "binary" for _, kind, *_ in diagnostics) else 2
    figure, rows = plt.subplots(
        len(diagnostics),
        columns,
        figsize=(3.7 * columns, 2.8 * len(diagnostics)),
        squeeze=False,
        layout="constrained",
    )
    for axes, (label, kind, values, predictions) in zip(rows, diagnostics, strict=True):
        known = np.isfinite(values) & np.isfinite(predictions)
        render = _binary if kind == "binary" else _regression
        render(axes, values[known], predictions[known])
        axes[0].set_title(
            f"{label} · n={known.sum():,}\n{axes[0].get_title()}", loc="left"
        )
    _save(figure, path)


def learning_chart(path: Path, records: list[dict], primary: dict[str, str]) -> None:
    figure, (loss, metrics) = plt.subplots(
        1, 2, figsize=(10, 3.3), layout="constrained"
    )
    epochs = [record["epoch"] for record in records]
    for name, color in (("train_loss", DARK), ("validation_loss", ACCENT)):
        loss.plot(
            epochs,
            [record[name] for record in records],
            label=name.replace("_", " "),
            color=color,
        )
    loss.set(xlabel="Epoch", ylabel="Loss")
    loss.legend()
    for target, metric in primary.items():
        metrics.plot(
            epochs,
            [record["metrics"][target][metric] for record in records],
            label=f"{target} · {metric}",
        )
    metrics.set(xlabel="Epoch", ylabel="Validation metric")
    metrics.legend()
    _save(figure, path)


def trial_chart(path: Path, metric: str, trials: Iterable[dict]) -> None:
    figure, axis = plt.subplots(figsize=(5.8, 3.4), layout="constrained")
    objectives = np.asarray([trial["objective"] for trial in trials])
    sequence = np.arange(1, len(objectives) + 1)
    axis.scatter(sequence, objectives, color=ACCENT, label="Trial")
    axis.step(
        sequence,
        np.minimum.accumulate(objectives),
        color=DARK,
        where="post",
        label="Best to date",
    )
    axis.set(xlabel="Trial in execution order", ylabel=metric.upper())
    axis.legend()
    _save(figure, path)


def ranking_chart(path: Path, curves: dict) -> None:
    figure, axis = plt.subplots(figsize=(5.8, 3.4), layout="constrained")
    ticks = set()
    for name, curve in curves.items():
        cutoffs = sorted(curve["ndcg"], key=int)
        positions = [int(value) for value in cutoffs]
        ticks.update(positions)
        axis.plot(
            positions,
            [curve["ndcg"][k] for k in cutoffs],
            marker="o",
            label=f"{name} · n={curve['evaluated_vacancies']:,}",
        )
    axis.set(
        xlabel="Rank cutoff k",
        ylabel="Mean vacancy NDCG",
        xticks=sorted(ticks),
        ylim=(0, 1.02),
    )
    axis.legend(fontsize=8)
    _save(figure, path)


def comparison_chart(
    path: Path, stages: list[str], metric: str, families: dict
) -> None:
    figure, axis = plt.subplots(figsize=(8.2, 4.2), layout="constrained")
    for family, data in families.items():
        positions = [index for index, stage in enumerate(stages) if stage in data]
        values = [data[stages[index]] for index in positions]
        axis.errorbar(
            positions,
            [np.mean(group) for group in values],
            yerr=[np.std(group, ddof=1) if len(group) > 1 else 0 for group in values],
            capsize=3,
            marker="o",
            label=family.replace("_", " "),
        )
    axis.set(xticks=range(len(stages)), xticklabels=stages, ylabel=metric.upper())
    axis.legend(fontsize=8, ncols=2)
    _save(figure, path)


def paired_stage_chart(path: Path, paired: dict, *, metric: str = "mae") -> None:
    figure, axes = plt.subplots(
        1,
        len(paired),
        figsize=(3.2 * len(paired), 3.0),
        layout="constrained",
        squeeze=False,
    )
    direction = "Current − previous" if metric == "pr_auc" else "Previous − current"
    label = {"pr_auc": "PR AUC", "calibration_error": "calibration error"}.get(
        metric, metric.upper()
    )
    for axis, (comparison, by_seed) in zip(axes[0], paired.items(), strict=True):
        axis.axvline(0, color=DARK, linewidth=1, linestyle=":")
        axis.set(title=comparison.replace("_to_", " → "), xlabel=f"{direction} {label}")
        for row, (seed, result) in enumerate(sorted(by_seed.items())):
            annotation = f"{seed} · n={result['paired_n']:,}"
            if metric == "mae" and "improvements" not in result:
                metric_result = {
                    "delta": result["mae_delta"],
                    "interval_95": result["interval_95"],
                }
            else:
                metric_result = result["improvements"][metric]
            if metric_result["interval_95"] is not None:
                lower, upper = metric_result["interval_95"]
                axis.hlines(row, lower, upper, color=ACCENT)
            if metric_result["delta"] is not None:
                axis.scatter(metric_result["delta"], row, color=ACCENT)
            axis.text(
                0,
                row,
                annotation,
                va="bottom",
                fontsize=7,
                transform=axis.get_yaxis_transform(),
            )
        axis.set(yticks=[], ylim=(-0.5, len(by_seed) - 0.1))
    _save(figure, path)


def paired_model_charts(directory: Path, report: dict) -> list[tuple[str, str, str]]:
    """Render a chart for each paired target and metric and return its file name."""
    charts = []
    for target, metrics in (
        ("Q", ("mae", "rmse")),
        ("P", ("mae", "rmse")),
        ("V", ("mae", "rmse")),
        ("R12", ("brier", "pr_auc", "calibration_error")),
        ("A", ("brier", "pr_auc", "calibration_error")),
    ):
        paired = (
            report["paired_stages"]
            if target == "Q"
            else {
                key: values[target]
                for key, values in report["paired_components"].items()
            }
        )
        for metric in metrics:
            filename = (
                "paired-stages.svg"
                if target == "Q" and metric == "mae"
                else f"paired-{target}-{metric}.svg"
            )
            paired_stage_chart(directory / filename, paired, metric=metric)
            charts.append((target, metric, filename))
    return charts
