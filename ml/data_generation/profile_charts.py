"""Static and interactive views of aggregate profile and diagnostic data."""

import json
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import seaborn as sns  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

ACCENT = "#945335"
DARK = "#223146"


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def save(fig: Any, directory: Path, name: str) -> None:
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(directory / f"{name}.png", dpi=300, bbox_inches="tight")
    svg = directory / f"{name}.svg"
    with matplotlib.rc_context({"svg.hashsalt": name}):
        fig.savefig(svg, bbox_inches="tight", metadata={"Date": None})
    raw = svg.read_text(encoding="utf-8")
    svg.write_text(
        "\n".join(line.rstrip() for line in raw.splitlines()) + "\n", encoding="utf-8"
    )
    plt.close(fig)


def panels(
    directory: Path,
    key: str,
    title: str,
    data: dict[str, Any],
    render: Callable[[Any, go.Figure, int, int, Any], None],
) -> dict[str, Any] | None:
    if not data:
        return None
    columns = min(3, len(data))
    rows = (len(data) + columns - 1) // columns
    fig, axes = plt.subplots(
        rows, columns, figsize=(4.5 * columns, 3.4 * rows), squeeze=False
    )
    fig.suptitle(title, fontsize=14, color=DARK)
    interactive = make_subplots(
        rows=rows,
        cols=columns,
        subplot_titles=list(data),
        vertical_spacing=min(0.12, 0.22 / max(rows - 1, 1)),
    )
    for index, (label, values) in enumerate(data.items()):
        row, col = divmod(index, columns)
        ax = axes[row, col]
        ax.set_title(label, fontsize=9, loc="left", wrap=True)
        render(ax, interactive, row + 1, col + 1, values)
    for ax in axes.flat[len(data) :]:
        ax.set_visible(False)
    save(fig, directory, key)
    write_json(directory / f"{key}.json", data)
    interactive.update_layout(
        title=title,
        height=max(340, 285 * rows),
        template="plotly_white",
        margin={"t": 86, "b": 75, "l": 70, "r": 44},
        showlegend=False,
    )
    return {"name": key, "figure": interactive}


def bars(ax: Any, fig: go.Figure, row: int, col: int, values: dict[str, Any]) -> None:
    labels = list(values)
    amounts = list(values.values())
    positions = np.arange(len(labels))
    ax.barh(positions, amounts, color=ACCENT)
    ax.set_yticks(
        positions,
        [label if len(label) <= 30 else label[:27] + "…" for label in labels],
        fontsize=7,
    )
    ax.invert_yaxis()
    fig.add_trace(
        go.Bar(x=amounts, y=labels, orientation="h", marker_color=ACCENT),
        row=row,
        col=col,
    )
    fig.update_yaxes(autorange="reversed", row=row, col=col)


def distribution(
    ax: Any, fig: go.Figure, row: int, col: int, values: list[dict[str, Any]]
) -> None:
    mids = [(item["left"] + item["right"]) / 2 for item in values]
    widths = np.asarray([item["right"] - item["left"] for item in values])
    areas = np.asarray([item["count"] for item in values], dtype=float)
    areas /= areas.sum() * widths
    density = [item["density"] for item in values]
    ax.bar(mids, areas, width=widths, color=ACCENT, alpha=0.5)
    ax.plot(mids, density, color=DARK, linewidth=1.5)
    fig.add_trace(
        go.Bar(
            x=mids,
            y=areas.tolist(),
            width=widths.tolist(),
            marker_color=ACCENT,
            name="Histogram",
            opacity=0.55,
        ),
        row=row,
        col=col,
    )
    fig.add_trace(
        go.Scatter(
            x=mids, y=density, name="Binned density", mode="lines", line={"color": DARK}
        ),
        row=row,
        col=col,
    )


def boxplots(
    ax: Any, fig: go.Figure, row: int, col: int, values: dict[str, Any]
) -> None:
    boxes = []
    for label, entry in values.items():
        pct = entry["percentiles"]
        boxes.append(
            {
                "label": label,
                "med": pct["50"],
                "q1": pct["25"],
                "q3": pct["75"],
                "whislo": entry["whisker_low"],
                "whishi": entry["whisker_high"],
                "fliers": [],
            }
        )
    ax.bxp(boxes, showfliers=False, orientation="horizontal")
    ax.tick_params(axis="y", labelsize=7)
    fig.add_trace(
        go.Box(
            q1=[b["q1"] for b in boxes],
            median=[b["med"] for b in boxes],
            q3=[b["q3"] for b in boxes],
            lowerfence=[b["whislo"] for b in boxes],
            upperfence=[b["whishi"] for b in boxes],
            y=[b["label"] for b in boxes],
            orientation="h",
            marker_color=ACCENT,
            boxpoints=False,
        ),
        row=row,
        col=col,
    )


def heatmap(
    directory: Path,
    key: str,
    title: str,
    rows: list[str],
    cols: list[str],
    matrix: np.ndarray,
    *,
    centered: bool = False,
) -> dict[str, Any] | None:
    if not len(rows) or not len(cols):
        return None
    fig, ax = plt.subplots(
        figsize=(max(4, len(cols) * 0.44 + 2), max(3, len(rows) * 0.32 + 2))
    )
    ax.set_title(title, loc="left", fontsize=12)
    sns.heatmap(
        matrix,
        mask=~np.isfinite(matrix),
        ax=ax,
        xticklabels=cols,
        yticklabels=rows,
        cmap="vlag" if centered else "mako",
        center=0 if centered else None,
    )
    ax.tick_params(axis="x", labelrotation=55, labelsize=7)
    ax.tick_params(axis="y", labelsize=7)
    save(fig, directory, key)
    data = [[float(v) if np.isfinite(v) else None for v in row] for row in matrix]
    write_json(
        directory / f"{key}.json", {"rows": rows, "columns": cols, "matrix": data}
    )
    interactive = go.Figure(
        go.Heatmap(
            z=data,
            x=cols,
            y=rows,
            colorscale="RdBu" if centered else "Viridis",
            zmid=0 if centered else None,
        )
    )
    interactive.update_layout(
        title=title, height=max(350, len(rows) * 23 + 120), template="plotly_white"
    )
    interactive.update_yaxes(autorange="reversed")
    return {"name": key, "figure": interactive}


def pair_matrix(
    associations: list[dict[str, Any]], metric: str
) -> tuple[list[str], list[str], np.ndarray]:
    pairs = [item for item in associations if item["metric"] == metric]
    asymmetric = metric.startswith("binned_")
    labels = sorted({item[k] for item in pairs for k in ("left", "right")})
    left = sorted({item["left"] for item in pairs}) if asymmetric else labels
    right = sorted({item["right"] for item in pairs}) if asymmetric else labels
    a, b = {k: i for i, k in enumerate(left)}, {k: i for i, k in enumerate(right)}
    matrix = np.full((len(left), len(right)), np.nan)
    for pair in pairs:
        if pair["value"] is not None:
            matrix[a[pair["left"]], b[pair["right"]]] = pair["value"]
            if not asymmetric:
                matrix[a[pair["right"]], b[pair["left"]]] = pair["value"]
    return left, right, matrix


def plot_profile(
    directory: Path, title: str, payload: dict[str, Any]
) -> list[dict[str, Any]]:
    numeric = payload["numeric"]
    charts = [
        heatmap(
            directory,
            "missingness",
            f"{title} · missingness rate",
            [f["field"] for f in payload["fields"]],
            ["missing", "present"],
            np.asarray(
                [
                    [f["missing"] / payload["rows"], 1 - f["missing"] / payload["rows"]]
                    for f in payload["fields"]
                ]
            ),
        ),
        panels(
            directory,
            "distributions",
            f"{title} · histograms and density",
            {k: v for k, v in payload["histograms"].items() if v},
            distribution,
        ),
        panels(
            directory,
            "ranges",
            f"{title} · numeric boxplots",
            {k: {"train": v} for k, v in numeric.items() if v["count"]},
            boxplots,
        ),
        panels(
            directory,
            "categories",
            f"{title} · category shares",
            {
                k: {x["level"]: x["share"] for x in v}
                for k, v in payload["categories"].items()
                if v
            },
            bars,
        ),
        panels(
            directory,
            "monthly",
            f"{title} · monthly event counts",
            {k: v for k, v in payload["temporal"].items() if v},
            bars,
        ),
    ]
    for metric, caption in [
        ("pearson", "Pearson correlation"),
        ("spearman", "Spearman correlation"),
        ("cramers_v", "Categorical association"),
        ("binned_mutual_information_nats", "Mixed mutual information"),
    ]:
        rows, columns, values = pair_matrix(payload["associations"], metric)
        if np.isfinite(values).any():
            charts.append(
                heatmap(
                    directory,
                    metric,
                    f"{title} · {caption}",
                    rows,
                    columns,
                    values,
                    centered=metric in {"pearson", "spearman"},
                )
            )
    groups = defaultdict(dict)
    rates = defaultdict(dict)
    for entry in payload["conditional"]:
        if "summary" in entry:
            groups[entry["field"]][entry["group"]] = entry["summary"]
        else:
            rates[entry["field"]][f"{entry['group']} → {entry['label']}"] = entry[
                "rate"
            ]
    charts.append(
        panels(
            directory,
            "conditional_ranges",
            f"{title} · conditional distributions",
            groups,
            boxplots,
        )
    )
    charts.append(
        panels(
            directory,
            "conditional_rates",
            f"{title} · conditional label rates",
            rates,
            bars,
        )
    )
    return [chart for chart in charts if chart is not None]


def line_comparison(
    ax: Any,
    fig: go.Figure,
    row: int,
    col: int,
    curves: dict[str, list[dict[str, float]]],
) -> None:
    for name, values in curves.items():
        x, y = [point["x"] for point in values], [point["y"] for point in values]
        ax.plot(x, y, linewidth=1.2, label=name)
        fig.add_trace(
            go.Scatter(x=x, y=y, name=name, mode="lines+markers", marker={"size": 3}),
            row=row,
            col=col,
        )
    ax.legend(fontsize=6)


def plot_diagnostics(
    directory: Path, title: str, report: dict[str, Any]
) -> list[dict[str, Any]]:
    charts = []
    if report["kind"] == "classification":
        curves = defaultdict(dict)
        for name, model in report["models"].items():
            test = model["test"]
            for curve in test.get("curves", []):
                series = f"{name} · {curve['label']}"
                curves["ROC"][series] = [
                    {"x": x, "y": y}
                    for x, y in zip(curve["fpr"], curve["tpr"], strict=True)
                ]
                curves["Precision / recall"][series] = [
                    {"x": x, "y": y}
                    for x, y in zip(curve["recall"], curve["precision"], strict=True)
                ]
            for variant, measured in [
                (name, test),
                (f"{name} calibrated", test.get("calibrated", {})),
            ]:
                if points := measured.get("top_label_calibration"):
                    curves["Top-label calibration"][variant] = [
                        {"x": p["predicted"], "y": p["observed"]} for p in points
                    ]
            if "confusion" in test:
                charts.append(
                    heatmap(
                        directory,
                        f"{name}-confusion",
                        f"{title} · {name} confusion",
                        test["labels"],
                        test["labels"],
                        np.asarray(test["confusion"], dtype=float),
                    )
                )
        charts.append(
            panels(
                directory,
                "quality_curves",
                f"{title} · test curves",
                curves,
                line_comparison,
            )
        )
    else:
        values = {}
        for name, model in report["models"].items():
            test = model["test"]
            hist = test["actual_vs_predicted"]
            actual = [
                (a + b) / 2
                for a, b in zip(
                    hist["actual_edges"][:-1], hist["actual_edges"][1:], strict=True
                )
            ]
            predicted = [
                (a + b) / 2
                for a, b in zip(
                    hist["prediction_edges"][:-1],
                    hist["prediction_edges"][1:],
                    strict=True,
                )
            ]
            charts.append(
                heatmap(
                    directory,
                    f"{name}-binned-prediction",
                    f"{title} · {name} actual × prediction counts",
                    [f"{v:.3g}" for v in actual],
                    [f"{v:.3g}" for v in predicted],
                    np.asarray(hist["counts"], dtype=float),
                )
            )
            residuals = test["residuals"]
            values[name] = {
                "%.4g" % ((a + b) / 2): n
                for a, b, n in zip(
                    residuals["edges"][:-1],
                    residuals["edges"][1:],
                    residuals["counts"],
                    strict=True,
                )
            }
        charts.append(
            panels(directory, "residuals", f"{title} · residual counts", values, bars)
        )
    return [chart for chart in charts if chart is not None]
