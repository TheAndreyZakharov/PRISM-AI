"""Create a reproducible summary of the frozen synthetic-v2 final evaluation."""

import json
import os
from pathlib import Path

import numpy as np

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT, read_yaml

os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".local/cache/matplotlib"))
Path(os.environ["MPLCONFIGDIR"]).mkdir(parents=True, exist_ok=True)

import matplotlib  # noqa: E402

matplotlib.use("Agg")

from matplotlib import pyplot as plt  # noqa: E402

STAGES = ("match", "screening", "assessment", "interview", "offer")
TARGETS = (("P", "mae"), ("R12", "brier"), ("A", "brier"), ("V", "mae"), ("Q", "mae"))
V1_REPORT = ROOT / "ml/artifacts/candidate-v2/final-evaluation.json"
V2_DIRECTORY = ROOT / ".local/d5/synthetic-v2-candidate"
TRAINING_RUN = ROOT / ".local/d3/training-runs/synthetic-v2-full"
OUTPUT = ROOT / "reports/synthetic/v2/models"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _save(fig, name: str) -> None:
    directory = OUTPUT / "figures"
    directory.mkdir(parents=True, exist_ok=True)
    fig.savefig(directory / f"{name}.png", dpi=180, bbox_inches="tight")
    fig.savefig(directory / f"{name}.svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def _mean(report: dict, target: str, metric: str, version: str) -> float:
    values = [
        report["stages"][stage]["targets"][target]["metrics"][metric]
        for stage in STAGES
    ]
    return float(np.mean(values))


def build_report() -> dict:
    v1 = _read(V1_REPORT)
    v2_path = V2_DIRECTORY / "final-evaluation.json"
    v2 = _read(v2_path)
    threshold_path = V2_DIRECTORY / "thresholds.json"
    test_threshold_path = V2_DIRECTORY / "test-threshold-metrics.json"
    threshold_calibration = _read(threshold_path)
    threshold_test = _read(test_threshold_path)
    if (
        threshold_test["test_report_sha256"] != digest(v2_path)
        or threshold_test["test_predictions_sha256"] != v2["test_predictions"]["sha256"]
        or threshold_test["calibration_thresholds_sha256"] != digest(threshold_path)
        or threshold_calibration["test_report_sha256"] != digest(v2_path)
    ):
        raise ValueError("Threshold results are not linked to this frozen evaluation.")
    predictions_path = V2_DIRECTORY / v2["test_predictions"]["path"]
    if digest(predictions_path) != v2["test_predictions"]["sha256"]:
        raise ValueError(
            "The saved v2 test predictions do not match their report hash."
        )
    if not v1.get("passed") or not v2.get("passed"):
        raise ValueError("Compare only candidates that passed their frozen test gates.")
    with np.load(predictions_path, allow_pickle=False) as archive:
        prediction_arrays = {name: archive[name] for name in archive.files}

    metrics = {}
    for target, measure in TARGETS:
        old = _mean(v1, target, measure, "v1")
        new = _mean(v2, target, measure, "v2")
        metrics[target] = {
            "metric": measure,
            "v1_stage_mean": old,
            "v2_stage_mean": new,
            "relative_error_reduction_percent": 100 * (old - new) / old,
            "v1_by_stage": {
                stage: v1["stages"][stage]["targets"][target]["metrics"][measure]
                for stage in STAGES
            },
            "v2_by_stage": {
                stage: v2["stages"][stage]["targets"][target]["metrics"][measure]
                for stage in STAGES
            },
        }
    for target in ("R12", "A"):
        old = _mean(v1, target, "roc_auc", "v1")
        new = _mean(v2, target, "roc_auc", "v2")
        metrics[target]["v1_auc_stage_mean"] = old
        metrics[target]["v2_auc_stage_mean"] = new
        metrics[target]["auc_improvement_percentage_points"] = 100 * (new - old)

    report = {
        "experiment": "synthetic-v2-full",
        "evaluation_status": "passed" if v2["passed"] else "failed",
        "dataset": "synthetic-v2",
        "dataset_manifest_sha256": v2["dataset_sha256"],
        "v1_test_report": "../../../../ml/artifacts/candidate-v2/final-evaluation.json",
        "v2_final_evaluation": str(v2_path.relative_to(ROOT)),
        "v2_test_predictions_sha256": v2["test_predictions"]["sha256"],
        "test_rows_per_stage": v2["test_predictions"]["rows_per_stage"],
        "selected_seed_by_stage": {
            stage: _read(
                V2_DIRECTORY.parent.parent
                / "d4"
                / "synthetic-v2-candidate"
                / "manifest.json"
            )["stages"][stage]["seed"]
            for stage in STAGES
        },
        "metrics": metrics,
        "v2_stage_test_metrics": {stage: v2["stages"][stage] for stage in STAGES},
        "calibration_thresholds": threshold_calibration,
        "test_threshold_metrics": threshold_test,
        "release_gates_passed": v2["passed"],
        "release_gate_failures": v2["failures"],
        "counterfactual_fairness": v2["counterfactual_fairness"],
        "limitations": [
            "Both versions are synthetic; these metrics do not establish real-world hiring accuracy.",
            "The v1 and v2 test folds are separate generated cohorts with different sizes and label-generation settings; cross-version percentages are descriptive, not paired significance tests.",
            "The cross-version summary uses the unweighted mean of the five stage metrics so each recruitment checkpoint has equal influence.",
            "The sealed v2 test was used only after the candidate and calibration were frozen; no model or threshold was tuned against it.",
        ],
    }

    lines = [
        "# Synthetic v2 model evaluation",
        "",
        "## Outcome",
        "",
        f"The frozen v2 candidate **{'passed' if v2['passed'] else 'failed'}** the configured final release gates on its held-out test fold. The report contains no gate failures: `{v2['failures']}`.",
        "",
        "The final test fold was opened after model selection and calibration. The cross-version comparison below is descriptive: v1 and v2 have distinct synthetic releases, generation assumptions, and test cohorts.",
        "",
        "## v1 to v2 test comparison",
        "",
        "Values are unweighted means of the five stage-specific metrics. Percentage reduction is `(v1 − v2) / v1`; positive values mean lower error in v2. These are not real-world accuracy estimates.",
        "",
        "| Target | Metric | v1 mean | v2 mean | Error reduction |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for target, _measure in TARGETS:
        item = metrics[target]
        lines.append(
            f"| {target} | {item['metric']} | {item['v1_stage_mean']:.4f} | "
            f"{item['v2_stage_mean']:.4f} | {item['relative_error_reduction_percent']:.1f}% |"
        )
    lines.extend(
        [
            "",
            "For ranking quality, mean ROC-AUC increased from "
            f"{metrics['R12']['v1_auc_stage_mean']:.3f} to {metrics['R12']['v2_auc_stage_mean']:.3f} "
            f"for R12 (+{metrics['R12']['auc_improvement_percentage_points']:.1f} percentage points), "
            "and from "
            f"{metrics['A']['v1_auc_stage_mean']:.3f} to {metrics['A']['v2_auc_stage_mean']:.3f} "
            f"for A (+{metrics['A']['auc_improvement_percentage_points']:.1f} percentage points).",
            "",
            "## v2 stage metrics and paired baseline intervals",
            "",
            "The tables below show test metrics for all stages. For each target, the reported 95% paired bootstrap interval is the improvement over the linear baseline (baseline error minus model error for MAE/Brier; positive is better).",
            "",
            "| Stage | n | P MAE | V MAE | Q MAE | R12 Brier | R12 AUC | A Brier | A AUC |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for stage in STAGES:
        row = v2["stages"][stage]["targets"]
        q = row["Q"]["metrics"]
        n = q["evaluated_n"]
        lines.append(
            f"| {stage} | {n:,} | {row['P']['metrics']['mae']:.4f} | "
            f"{row['V']['metrics']['mae']:.4f} | {q['mae']:.4f} | "
            f"{row['R12']['metrics']['brier']:.4f} | {row['R12']['metrics']['roc_auc']:.3f} | "
            f"{row['A']['metrics']['brier']:.4f} | {row['A']['metrics']['roc_auc']:.3f} |"
        )
    lines.extend(
        [
            "",
            "### Linear-baseline paired bootstrap, 95% intervals",
            "",
            "Each cell is `improvement [lower, upper]`; a wholly positive interval favors the candidate. The intervals compare predictions on the same test applications within each stage.",
            "",
            "| Stage | "
            + " | ".join(
                f"{target} {'MAE' if measure == 'mae' else 'Brier'}"
                for target, measure in TARGETS
            )
            + " |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for stage in STAGES:
        cells = []
        for target, measure in TARGETS:
            item = v2["stages"][stage]["targets"][target][
                "paired_baseline_comparisons"
            ]["linear"]["improvements"][measure]
            interval = item["interval_95"]
            cells.append(
                "n/a"
                if interval is None
                else f"{item['delta']:.4f} [{interval[0]:.4f}, {interval[1]:.4f}]"
            )
        lines.append(f"| {stage} | " + " | ".join(cells) + " |")
    role_names = sorted(
        {role for stage in STAGES for role in v2["stages"][stage]["by_role_family"]}
    )
    lines.extend(
        [
            "",
            "### Q MAE by role family",
            "",
            "| Role family | " + " | ".join(STAGES) + " |",
            "| --- | " + " | ".join("---:" for _ in STAGES) + " |",
        ]
    )
    for role in role_names:
        lines.append(
            "| "
            + role
            + " | "
            + " | ".join(
                f"{v2['stages'][stage]['by_role_family'][role]['Q']['mae']:.4f}"
                for stage in STAGES
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Calibration and threshold selection",
            "",
            "A and R12 calibration parameters and working cutoffs were fitted from `validation_calibration` only. Each stage/target cutoff maximizes balanced accuracy; ties choose the threshold closest to 0.50, then the lower threshold. The test fold did not affect cutoff selection.",
            "",
            "| Stage | R12 cutoff | R12 test accuracy | R12 balanced accuracy | A cutoff | A test accuracy | A balanced accuracy |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for stage in STAGES:
        r12 = threshold_test["stages"][stage]["R12"]
        a = threshold_test["stages"][stage]["A"]
        lines.append(
            f"| {stage} | {r12['threshold']:.4f} | {r12['accuracy']:.3f} | "
            f"{r12['balanced_accuracy']:.3f} | {a['threshold']:.4f} | "
            f"{a['accuracy']:.3f} | {a['balanced_accuracy']:.3f} |"
        )
    lines.extend(
        [
            "",
            "Accuracy is affected by the high positive prevalence in this synthetic release; balanced accuracy, sensitivity, specificity and probability metrics should be read together. The frozen test metrics also include the default 0.50 diagnostic cutoff in `final-evaluation.json`.",
            "",
            "## Fairness diagnostic and release gate",
            "",
            f"Counterfactual age-line audit: {v2['counterfactual_fairness']['pairs']:,} paired profiles, {v2['counterfactual_fairness']['unique_projected_profiles']:,} unique projected profiles, and {v2['counterfactual_fairness']['professional_projection_differences']} professional-text projection differences. Stage gates: "
            + ", ".join(
                f"{stage} {'pass' if item['passed'] else 'fail'}"
                for stage, item in v2["counterfactual_fairness"]["stages"].items()
            )
            + ". This controlled synthetic audit does not establish fairness on real applicants or for untested attributes.",
            "",
            "## Limitations",
            "",
            *[f"- {item}" for item in report["limitations"]],
            "",
            "## Reproducibility artifacts",
            "",
            "- Frozen D3 run: `.local/d3/training-runs/synthetic-v2-full/` (local, ignored by Git).",
            "- Calibrated D4 candidate: `.local/d4/synthetic-v2-candidate/` (local, ignored by Git).",
            "- Export and one-time final test evaluation: `.local/d5/synthetic-v2-candidate/` (local, ignored by Git).",
            "- This report, aggregate metrics, notebook and vector figures are reproducible summaries; no direct identifiers are included.",
        ]
    )

    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_json(OUTPUT / "metrics.json", report)
    (OUTPUT / "evaluation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _figures(v1, v2, prediction_arrays)
    return report


def _figures(v1: dict, v2: dict, arrays: dict) -> None:
    labels = [f"{target} · {metric}" for target, metric in TARGETS]
    old = [_mean(v1, target, metric, "v1") for target, metric in TARGETS]
    new = [_mean(v2, target, metric, "v2") for target, metric in TARGETS]
    reductions = [100 * (a - b) / a for a, b in zip(old, new, strict=True)]
    fig, axis = plt.subplots(figsize=(10, 5), layout="constrained")
    y = np.arange(len(labels))
    height = 0.36
    axis.barh(y - height / 2, old, height, label="v1 test")
    axis.barh(y + height / 2, new, height, label="v2 test")
    for index, (a, b, reduction) in enumerate(zip(old, new, reductions, strict=True)):
        axis.text(
            max(a, b) + max(old) * 0.012, index, f"−{reduction:.1f}%", va="center"
        )
    axis.set_yticks(y, labels)
    axis.invert_yaxis()
    axis.set_xlabel("Error (lower is better)")
    axis.set_title("Synthetic held-out test: v1 to v2")
    axis.legend()
    _save(fig, "v1-v2-error-reduction")

    fig, axes = plt.subplots(1, len(STAGES), figsize=(18, 4), layout="constrained")
    for stage, axis in zip(STAGES, axes, strict=True):
        actual = arrays[f"{stage}_Q_actual"]
        predicted = arrays[f"{stage}_Q_predicted"]
        valid = np.isfinite(actual) & np.isfinite(predicted)
        selected = np.flatnonzero(valid)
        if len(selected) > 3000:
            selected = np.random.default_rng(20261215).choice(
                selected, 3000, replace=False
            )
        axis.scatter(actual[selected], predicted[selected], s=3, alpha=0.2)
        axis.plot([0, 1], [0, 1], "k--", linewidth=1)
        axis.set(xlim=(0, 1), ylim=(0, 1), title=stage, xlabel="Actual Q")
    axes[0].set_ylabel("Predicted Q")
    fig.suptitle("Quality score: actual vs predicted on held-out test")
    _save(fig, "q-actual-vs-predicted")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), layout="constrained")
    for target, axis in zip(("R12", "A"), axes, strict=True):
        axis.plot([0, 1], [0, 1], "k:", label="ideal")
        for stage in STAGES:
            bins = v2["stages"][stage]["targets"][target]["metrics"]["calibration_bins"]
            present = [item for item in bins if item["predicted"] is not None]
            axis.plot(
                [item["predicted"] for item in present],
                [item["observed"] for item in present],
                "o-",
                label=stage,
                markersize=3,
            )
        axis.set(
            title=target,
            xlabel="Predicted probability",
            ylabel="Observed event rate",
            xlim=(0, 1),
            ylim=(0, 1),
        )
        axis.legend(fontsize="small")
    fig.suptitle("Calibrated probability reliability on held-out test")
    _save(fig, "test-reliability")

    role_names = sorted(
        {role for item in v2["stages"].values() for role in item["by_role_family"]}
    )
    fig, axis = plt.subplots(figsize=(10, 5), layout="constrained")
    for role in role_names:
        axis.plot(
            STAGES,
            [
                v2["stages"][stage]["by_role_family"][role]["Q"]["mae"]
                for stage in STAGES
            ],
            "o-",
            label=role,
        )
    axis.set(ylabel="Q MAE", title="Held-out Q error by role family")
    axis.legend(fontsize="small", ncol=2)
    _save(fig, "q-error-by-role")

    fig, axes = plt.subplots(
        1, len(STAGES), figsize=(17, 4.5), layout="constrained", sharey=True
    )
    protocol = read_yaml(ROOT / "data/config/model_protocol_v1.yml")
    for stage, axis in zip(STAGES, axes, strict=True):
        values = []
        for seed in protocol["seeds"]:
            path = (
                TRAINING_RUN
                / "neural"
                / f"potential-{stage}-multitask_ft_transformer-Q-{seed}"
                / "manifest.json"
            )
            values.append(_read(path)["validation_metrics"]["Q"]["mae"])
        axis.scatter(range(1, len(values) + 1), values)
        axis.axhline(np.mean(values), linestyle="--", color="gray", linewidth=1)
        axis.set(title=stage, xlabel="Seed rank", xticks=range(1, len(values) + 1))
    axes[0].set_ylabel("Validation selection Q MAE")
    fig.suptitle("Seed dispersion used for selection (validation only)")
    _save(fig, "validation-seed-dispersion")


def main() -> None:
    result = build_report()
    print(f"Synthetic-v2 evaluation report saved to {OUTPUT / 'evaluation.md'}")
    print(f"Final release gates: {result['evaluation_status']}")


if __name__ == "__main__":
    main()
