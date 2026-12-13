"""Render aggregated calibration and feature attribution diagnostics."""

import argparse
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")

from matplotlib import pyplot as plt

from ml.modeling.calibrate_release import read


def render(candidate: Path, output: Path):
    manifest = read(candidate / "manifest.json")
    output.mkdir(parents=True, exist_ok=False)
    for stage, spec in manifest["stages"].items():
        report = spec["explanations"]
        ordered = sorted(
            report["features"],
            key=lambda name: report["features"][name]["mean_abs_shap_q"],
        )
        fig, axes = plt.subplots(1, 2, figsize=(16, 8), layout="constrained")
        axes[0].barh(
            ordered, [report["features"][name]["mean_abs_shap_q"] for name in ordered]
        )
        axes[0].set_xlabel("Mean absolute Shapley contribution to Q")
        histogram = np.array(
            [report["features"][name]["histogram"] for name in ordered]
        )
        edges = report["q_contribution_bin_edges"]
        image = axes[1].pcolormesh(
            edges, np.arange(len(ordered) + 1), np.log1p(histogram)
        )
        axes[1].axvline(0, color="white", linestyle=":")
        axes[1].set_yticks(np.arange(len(ordered)) + 0.5, ordered)
        axes[1].set_xlabel("Shapley contribution to Q (binned)")
        fig.colorbar(image, ax=axes[1], label="log(1 + count)")
        fig.savefig(output / f"{stage}-shap.svg")
        plt.close(fig)
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
        for target, axis in zip(("R12", "A"), axes, strict=True):
            axis.plot([0, 1], [0, 1], linestyle=":", color="gray")
            for label in ("uncalibrated", "calibrated"):
                bins = spec["calibration"][label][target]["calibration_bins"]
                axis.plot(
                    [item["predicted"] for item in bins],
                    [item["observed"] for item in bins],
                    "o-",
                    label=label,
                )
            axis.set(
                title=target,
                xlim=(0, 1),
                ylim=(0, 1),
                xlabel="Mean prediction",
                ylabel="Event fraction",
            )
            axis.legend()
        fig.savefig(output / f"{stage}-reliability.svg")
        plt.close(fig)
        dependence = [
            name
            for name in reversed(ordered)
            if report["features"][name]["standardized_dependence"]
        ][:4]
        if not dependence:
            continue
        fig, axes = plt.subplots(
            len(dependence),
            1,
            figsize=(7, 2.7 * len(dependence)),
            layout="constrained",
            squeeze=False,
        )
        for name, axis in zip(dependence, axes[:, 0], strict=True):
            bins = report["features"][name]["standardized_dependence"]
            labels = [
                f"{item['low'] if item['low'] is not None else '−∞'} to {item['high'] if item['high'] is not None else '∞'}\n n={item['n']}"
                for item in bins
            ]
            axis.bar(labels, [item["mean_shap_q"] for item in bins])
            axis.set(title=name, ylabel="Mean contribution to Q")
        fig.savefig(output / f"{stage}-dependence.svg")
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.candidate, args.output)


if __name__ == "__main__":
    main()
