"""Render standalone comparison charts from aggregate development and holdout results."""

import argparse
import html
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ml.data_generation.engineering_profiles import ROOT  # noqa: E402
from ml.data_generation.generator_comparison_models import METHODS  # noqa: E402

LABELS = ("DAG", "Bayesian network", "Gaussian copula", "CTGAN", "TVAE")
COLORS = ("#13716c", "#78528b", "#335a92", "#af5426", "#9e315b")


def _save(figure, root, name):
    figure.savefig(root / f"{name}.png", dpi=150)
    svg = root / f"{name}.svg"
    with matplotlib.rc_context({"svg.hashsalt": name}):
        figure.savefig(svg, metadata={"Date": None})
    contents = svg.read_text(encoding="utf-8")
    svg.write_text(
        "\n".join(line.rstrip() for line in contents.splitlines()) + "\n",
        encoding="utf-8",
    )
    plt.close(figure)


def _overview(validation, output):
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    definitions = (
        ("Average KS distance", lambda r: r["metrics"]["average_ks"]),
        ("Average Jensen–Shannon divergence", lambda r: r["metrics"]["average_js"]),
        (
            "Rare categories reached",
            lambda r: (
                np.mean(
                    [
                        case["covered"]
                        for case in r["metrics"]["rare_categories"].values()
                    ]
                )
                if r["metrics"]["rare_categories"]
                else np.nan
            ),
        ),
        ("Fit and sample time, seconds", lambda r: r["generator_seconds"]),
    )
    offsets = np.linspace(-0.19, 0.19, 5)
    for ax, (title, accessor) in zip(axes.ravel(), definitions, strict=True):
        for idx, (method, color) in enumerate(zip(METHODS, COLORS, strict=True)):
            scores = np.asarray(
                [accessor(run) for run in validation["results"][method]]
            )
            ax.scatter(idx + offsets, scores, color=color, alpha=0.85)
            if np.isfinite(scores).any():
                ax.hlines(
                    np.nanmean(scores), idx - 0.23, idx + 0.23, color=color, linewidth=2
                )
        ax.set_title(title)
        ax.set_xticks(range(len(LABELS)), LABELS, rotation=18, ha="right")
        ax.grid(axis="y", alpha=0.2)
    axes[1, 1].set_yscale("log")
    fig.suptitle("Generator comparison on the source development fold")
    _save(fig, output, "development_comparison")


def _conditional(holdout, output):
    source = holdout["source_profile"]["conditional_hiring"]
    columns = ("skills_score_bin", "education_level", "company_type")
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), layout="constrained", sharey=True)
    for ax, name in zip(axes, columns, strict=True):
        groups = sorted(source[name])
        x = np.arange(len(groups))
        source_rate = np.array([source[name][group]["rate"] for group in groups])
        ci = np.array([source[name][group]["interval"] for group in groups]).T
        ax.errorbar(
            x,
            source_rate,
            yerr=[source_rate - ci[0], ci[1] - source_rate],
            color="#222222",
            marker="o",
            linewidth=2,
            label="Source holdout",
        )
        for method, label, color in zip(METHODS, LABELS, COLORS, strict=True):
            runs = holdout["results"][method]
            for index, run in enumerate(runs):
                conditions = run["profile"]["conditional_hiring"][name]
                sampled = [
                    conditions.get(group, {}).get("rate", np.nan) for group in groups
                ]
                ax.plot(
                    x,
                    sampled,
                    color=color,
                    alpha=0.4,
                    marker=".",
                    label=label if index == 0 else None,
                )
        ax.set_xticks(x, groups, rotation=18, ha="right")
        ax.set_title(name.replace("_", " "))
        ax.set_ylim(-0.04, 1.04)
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Fraction with hired = 1")
    axes[-1].legend(fontsize=8, loc="best")
    fig.suptitle(
        "Hiring proportions on the source holdout and across five generated seeds"
    )
    _save(fig, output, "holdout_conditional_rates")


def _correlations(holdout, output):
    source = holdout["source_profile"]["spearman"]
    cols = sorted({field for pair in source for field in pair.split(" / ")})
    fig, axes = plt.subplots(2, 3, figsize=(14, 9), layout="constrained")
    groups = [
        [holdout["source_profile"]],
        *[[run["profile"] for run in holdout["results"][method]] for method in METHODS],
    ]
    for ax, label, profiles in zip(
        axes.ravel(), ("Source holdout", *LABELS), groups, strict=True
    ):
        matrix = np.eye(len(cols))
        for pair in source:
            first, second = pair.split(" / ")
            effects = [p["spearman"][pair]["rho"] for p in profiles]
            observed = [value for value in effects if value is not None]
            row, col = cols.index(first), cols.index(second)
            matrix[row, col] = matrix[col, row] = (
                np.mean(observed) if observed else np.nan
            )
        image = ax.imshow(matrix, vmin=-1, vmax=1, cmap="RdBu")
        ax.set_title(label)
        ax.set_xticks(
            range(len(cols)),
            [name.replace("_", " ") for name in cols],
            rotation=38,
            ha="right",
            fontsize=8,
        )
        ax.set_yticks(
            range(len(cols)), [name.replace("_", " ") for name in cols], fontsize=8
        )
    fig.colorbar(image, ax=axes.ravel(), shrink=0.7, label="Spearman ρ")
    fig.suptitle(
        "Numeric associations on the source holdout and mean over generated seeds"
    )
    _save(fig, output, "holdout_correlations")


def write_report(validation_path: Path, holdout_path: Path, output: Path) -> None:
    validation, holdout = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (validation_path, holdout_path)
    ]
    if validation["fold"] != "validation_select" or holdout["fold"] != "test":
        raise ValueError("Expected the development and test comparison reports.")
    if validation["fit_manifests"] != holdout["fit_manifests"]:
        raise ValueError(
            "Development and test results must use the same fitted artifacts."
        )
    _overview(validation, output)
    _conditional(holdout, output)
    _correlations(holdout, output)
    charts = {
        "development_comparison": "Development metrics and fit time across five seeds",
        "holdout_conditional_rates": "Source holdout and synthetic conditional hiring rates",
        "holdout_correlations": "Source holdout and synthetic rank correlations",
    }
    fragments = []
    for name, title in charts.items():
        svg = (output / f"{name}.svg").read_text(encoding="utf-8")
        fragments.append(
            f"<section><h2>{html.escape(title)}</h2>{svg[svg.index('<svg') :]}</section>"
        )
    (output / "comparison.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Generator comparison</title>"
        "<style>body{font:16px system-ui;margin:2rem auto;max-width:74rem;padding:0 1rem}"
        "svg{width:100%;height:auto}</style>"
        "<h1>PRISM-AI generator comparison</h1>" + "".join(fragments) + "</html>\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validation, holdout, output = (
        arg.resolve() for arg in (args.validation, args.holdout, args.output)
    )
    if any(not path.is_relative_to(ROOT) for path in (validation, holdout, output)):
        raise SystemExit("Keep comparison reports and inputs within this project.")
    write_report(validation, holdout, output)


if __name__ == "__main__":
    main()
