"""Render the aggregate D5 receipt without reading held-out source rows."""

import argparse
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")

from matplotlib import pyplot as plt

from ml.modeling.calibrate_release import read

STAGES = ("match", "screening", "assessment", "interview", "offer")
TARGETS = (("P", "mae"), ("R12", "brier"), ("A", "brier"), ("V", "mae"), ("Q", "mae"))


def render(report_path: Path, output: Path):
    report = read(report_path)
    stages = report["stages"]
    output.mkdir(parents=True, exist_ok=False)
    for target, metric in TARGETS:
        fig, axis = plt.subplots(figsize=(9, 4), layout="constrained")
        steps = [stages[stage]["targets"][target] for stage in STAGES]
        axis.plot(
            STAGES,
            [entry["metrics"][metric] for entry in steps],
            "o-",
            label="Exported model",
        )
        for baseline in ("dummy", "linear"):
            axis.plot(
                STAGES,
                [entry["baselines"][baseline][metric] for entry in steps],
                "o--",
                label=baseline,
            )
        axis.set(ylabel=metric.upper(), title=f"Final test · {target}")
        axis.legend()
        fig.savefig(output / f"{target}-test.svg")
        plt.close(fig)
    for outcome in ("cost", "time"):
        fig, axis = plt.subplots(figsize=(9, 4), layout="constrained")
        for method in ("huber", "ridge", "dummy"):
            values = [
                stages[stage]["vacancy_forecasts"][outcome]["metrics"][method]["mae"]
                for stage in STAGES
            ]
            axis.plot(STAGES, values, "o-", label=method)
        axis.set(
            ylabel="MAE (RUB)" if outcome == "cost" else "MAE (days)",
            title="Held-out vacancy forecasts",
        )
        axis.legend()
        fig.savefig(output / f"{outcome}-test.svg")
        plt.close(fig)
    for target, metric in TARGETS:
        fig, axis = plt.subplots(figsize=(10, 4.5), layout="constrained")
        labels, centers, lower, upper = [], [], [], []
        for transition, entries in report["paired_stages"].items():
            item = entries[target]
            statistic = item["improvements"][metric]
            if statistic["interval_95"] is None:
                continue
            lo, hi = statistic["interval_95"]
            labels.append(f"{transition.replace('_to_', ' → ')}\nn={item['paired_n']}")
            centers.append(statistic["delta"])
            lower.append(lo)
            upper.append(hi)
        x = np.arange(len(centers))
        axis.vlines(x, lower, upper)
        axis.scatter(x, centers)
        axis.axhline(0, linestyle=":", color="gray")
        axis.set_xticks(x, labels)
        axis.set(
            ylabel=f"Earlier − later {metric.upper()}",
            title=f"Paired test cohort · {target} · 95% bootstrap interval",
        )
        fig.savefig(output / f"{target}-paired.svg")
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), layout="constrained")
    for target, axis in zip(("R12", "A"), axes, strict=True):
        axis.plot([0, 1], [0, 1], linestyle=":", color="gray")
        for stage in STAGES:
            bins = stages[stage]["targets"][target]["metrics"]["calibration_bins"]
            axis.plot(
                [item["predicted"] for item in bins],
                [item["observed"] for item in bins],
                "o-",
                label=stage,
            )
        axis.set(
            title=target,
            xlabel="Mean test prediction",
            ylabel="Observed event fraction",
            xlim=(0, 1),
            ylim=(0, 1),
        )
        axis.legend()
    fig.savefig(output / "test-reliability.svg")
    plt.close(fig)
    fig, axis = plt.subplots(figsize=(9, 4), layout="constrained")
    roles = sorted(
        {role for stage in stages.values() for role in stage["by_role_family"]}
    )
    x = np.arange(len(STAGES))
    width = 0.8 / len(roles)
    for index, role in enumerate(roles):
        error = [
            stages[stage]["by_role_family"]
            .get(role, {})
            .get("Q", {})
            .get("mae", np.nan)
            for stage in STAGES
        ]
        axis.bar(
            x + width * (index - (len(roles) - 1) / 2), error, width=width, label=role
        )
    axis.set_xticks(x, STAGES)
    axis.set(ylabel="Q MAE", title="Held-out error by professional role family")
    axis.legend(fontsize="small")
    fig.savefig(output / "role-family-q.svg")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.report, args.output)


if __name__ == "__main__":
    main()
