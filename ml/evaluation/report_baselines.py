"""Render aggregate stage baseline metrics from a completed development benchmark."""

import argparse
import json
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.data_generation.profile_charts import ACCENT, DARK, plt, save


def report(manifest_path: Path, output: Path) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    protocol = read_yaml(ROOT / "data/config/model_protocol_v1.yml")
    targets, stages = protocol["application_targets"], protocol["checkpoints"]
    expected = len(targets) * len(stages) * 2
    if (
        manifest["source_folds"] != ["train", "validation_select"]
        or manifest["complete"] != expected
    ):
        raise ValueError("Expected the complete development baseline benchmark.")
    aggregate = {key: value for key, value in manifest.items() if key != "models"}
    aggregate["source_manifest_sha256"] = digest(manifest_path)
    aggregate["model_metrics"] = {
        key: {
            name: item[name]
            for name in ("metrics", "payload_sha256", "prediction_sha256")
        }
        for key, item in manifest["models"].items()
    }
    output.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(2, 3, figsize=(13, 7.5))
    positions = np.arange(len(stages))
    for ax, (target, rule) in zip(axes.ravel(), targets.items(), strict=False):
        metric = rule["primary"]
        dummy = [
            aggregate["model_metrics"][f"{step}/{target}/dummy"]["metrics"][metric]
            for step in stages
        ]
        linear = [
            aggregate["model_metrics"][f"{step}/{target}/linear"]["metrics"][metric]
            for step in stages
        ]
        ax.bar(positions - 0.18, dummy, width=0.34, color=DARK, label="Constant")
        ax.bar(
            positions + 0.18,
            linear,
            width=0.34,
            color=ACCENT,
            label="Logistic" if rule["kind"] == "binary" else "Ridge",
        )
        ax.set_title(f"{target}: {metric.upper()}")
        ax.set_xticks(positions, stages, rotation=25, ha="right", fontsize=8)
        ax.grid(axis="y", alpha=0.25)
        ax.legend(fontsize=8)
    axes.ravel()[-1].set_visible(False)
    figure.suptitle("Development baseline check on stage-specific validation samples")
    save(figure, output, "stage_baselines")
    write_json(output / "benchmark.json", aggregate)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source, output = args.manifest.resolve(), args.output.resolve()
    if not source.is_relative_to(ROOT / ".local" / "d2") or not output.is_relative_to(
        ROOT
    ):
        raise SystemExit(
            "Use local D2 artifacts and a report directory inside the project."
        )
    report(source, output)


if __name__ == "__main__":
    main()
