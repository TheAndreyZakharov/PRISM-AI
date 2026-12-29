"""Summarize frozen-model explanations and role-specific synthetic signals."""

import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import spearmanr

from ml.artifact_io import digest, write_json
from ml.data_generation.engineering_profiles import ROOT
from ml.modeling.calibrate_release import D4, read

CANDIDATE = D4 / "synthetic-v2-candidate"
REGISTERED = ROOT / "ml/artifacts/synthetic-v2-20261215/manifest.json"
STAGE_DATA = ROOT / ".local/d3/stage-data-v2"
OUTPUT = ROOT / "reports/synthetic/v2/models/factor-analysis"
SEED = 20261226

ROLE_FEATURES = (
    "skill_score",
    "experience_score",
    "qualification_score",
    "match_score",
    "relevant_experience_months",
    "total_experience_months",
    "text_score",
)


def _frozen_candidate():
    candidate = read(CANDIDATE / "manifest.json")
    registered = read(REGISTERED)
    if candidate["dataset"] != "synthetic-v2":
        raise ValueError("Expected the frozen synthetic-v2 candidate.")
    for stage, values in candidate["stages"].items():
        if values["weights_sha256"] != registered["stages"][stage]["weights_sha256"]:
            raise ValueError(f"Candidate and registered {stage} model weights differ.")
    return candidate


def _role_correlations():
    receipt = read(STAGE_DATA / "manifest.json")
    if receipt["dataset_version"] != "synthetic-v2":
        raise ValueError("Role analysis requires synthetic-v2 train features.")
    meta = receipt["files"]["train"]["match"]
    path = STAGE_DATA / meta["path"]
    if digest(path) != meta["sha256"]:
        raise ValueError("The cached stage data do not match their manifest.")
    with np.load(path, allow_pickle=False) as data:
        numeric = data["numeric"]
        missing = data["missing"]
        target = data["potential"][:, meta["target_columns"].index("Q")]
        roles = data["role_family"].astype("U")
        names = meta["numeric_features"]
        result = {}
        for role in sorted(set(roles.tolist())):
            role_rows = roles == role
            result[role] = {"n": int(role_rows.sum()), "features": {}}
            for feature in ROLE_FEATURES:
                column = names.index(feature)
                valid = role_rows & ~missing[:, column] & np.isfinite(target)
                correlation = spearmanr(numeric[valid, column], target[valid])
                rho = float(correlation.statistic)
                result[role]["features"][feature] = {
                    "spearman_rho": rho if np.isfinite(rho) else None,
                    "n": int(valid.sum()),
                }
    return result


def _figures(global_features, roles, output):
    stages = list(global_features)
    feature_names = sorted(
        {feature for values in global_features.values() for feature in values},
        key=lambda feature: np.mean(
            [
                values.get(feature, {}).get("mean_abs_shap_q", 0.0)
                for values in global_features.values()
            ]
        ),
        reverse=True,
    )
    values = np.asarray(
        [
            [
                global_features[stage].get(feature, {}).get("mean_abs_shap_q", 0.0)
                for stage in stages
            ]
            for feature in feature_names
        ]
    )
    fig, ax = plt.subplots(
        figsize=(10, max(6, len(feature_names) * 0.36)), layout="constrained"
    )
    image = ax.imshow(values, aspect="auto", cmap="magma")
    ax.set_xticks(range(len(stages)), stages, rotation=20, ha="right")
    ax.set_yticks(range(len(feature_names)), feature_names)
    ax.set_title("Frozen model: feature contribution to predicted quality Q")
    ax.set_xlabel("Recruitment stage")
    ax.set_ylabel("Input feature")
    fig.colorbar(image, ax=ax, label="Mean absolute SHAP contribution")
    for ext in ("png", "svg"):
        fig.savefig(output / f"feature-importance-by-stage.{ext}", dpi=180)
    plt.close(fig)

    role_names = list(roles)
    matrix = np.asarray(
        [
            [
                roles[role]["features"][feature]["spearman_rho"]
                if roles[role]["features"][feature]["spearman_rho"] is not None
                else np.nan
                for feature in ROLE_FEATURES
            ]
            for role in role_names
        ]
    )
    fig, ax = plt.subplots(figsize=(11, 5.5), layout="constrained")
    image = ax.imshow(matrix, aspect="auto", cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(ROLE_FEATURES)), ROLE_FEATURES, rotation=35, ha="right")
    ax.set_yticks(range(len(role_names)), role_names)
    ax.set_title("Synthetic train data: feature association with Q by role family")
    ax.set_xlabel("Input feature")
    ax.set_ylabel("Role family")
    fig.colorbar(image, ax=ax, label="Spearman correlation (ρ)")
    for ext in ("png", "svg"):
        fig.savefig(output / f"train-factor-associations-by-role.{ext}", dpi=180)
    plt.close(fig)


def _report(report, output):
    lines = [
        "# Synthetic v2 factor analysis",
        "",
        "This analysis does not train or change any model. It combines the frozen release's stored Q explanations with role-specific correlations computed from the cached synthetic-v2 training snapshots.",
        "",
        "## Method and scope",
        "",
        "- Frozen model weights were checksum-matched to the registered `synthetic-v2-20261215` release.",
        "- Stage importance uses the D4 neutral-reference permutation-Shapley summaries: 128 eligible validation-calibration examples per stage and 32 permutations per example.",
        "- Role-family associations use the match-stage training snapshots, potential Q labels and pairwise-complete Spearman correlations. No feature or model was selected from these results.",
        "- SHAP contribution is influence on the model's composite Q prediction relative to its neutral reference. Spearman rho is a one-feature association with generated Q. Neither is a causal effect.",
        "",
        "## Top model inputs by stage",
        "",
        "| Stage | Top five inputs by mean absolute SHAP contribution to Q |",
        "|---|---|",
    ]
    for stage, features in report["frozen_model_stage_shap"].items():
        top = sorted(
            features.items(), key=lambda item: item[1]["mean_abs_shap_q"], reverse=True
        )[:5]
        lines.append(
            "| "
            + stage
            + " | "
            + "; ".join(
                f"`{name}` {value['mean_abs_shap_q']:.3f}" for name, value in top
            )
            + " |"
        )
    lines += [
        "",
        "## Match-stage associations by role family",
        "",
        "| Role family | n | Strongest positive associations with generated Q |",
        "|---|---:|---|",
    ]
    for role, details in report["match_train_associations_by_role"].items():
        top = sorted(
            details["features"].items(),
            key=lambda item: (
                item[1]["spearman_rho"] if item[1]["spearman_rho"] is not None else -2.0
            ),
            reverse=True,
        )[:3]
        lines.append(
            "| "
            + role
            + f" | {details['n']:,} | "
            + "; ".join(
                f"`{name}` ρ={value['spearman_rho']:.3f} (n={value['n']:,})"
                if value["spearman_rho"] is not None
                else f"`{name}` ρ=n/a (n={value['n']:,})"
                for name, value in top
            )
            + " |"
        )
    lines += [
        "",
        "## Generator relationship",
        "",
        f"The synthetic-v2 outcome generator weights match evidence as skill {report['generator_evidence_weights']['skill']:.2f}, experience {report['generator_evidence_weights']['experience']:.2f}, and qualification {report['generator_evidence_weights']['qualification']:.2f} when creating latent fit. These are scenario design parameters, not learned coefficients or empirical effect sizes.",
        "The frozen model's Q SHAP ranking places `qualification_score` first across stages, while the simple train association and generator design give stronger signal to combined matching/skill evidence. SHAP and marginal correlation answer different questions and the matching features overlap; this difference should be reported as a model behavior, not translated into a causal or hiring rule.",
        "",
        "## Interpretation",
        "",
        "- Skills, experience, qualifications and match scores are represented in the synthetic scenario and provide measurable signals. Their relative size changes by stage and role family.",
        "- `match_score` is an aggregate of component match signals, so it overlaps with skill, experience, qualification and text features. Do not interpret their separate values as independent effects.",
        "- Assessment and interview results are later-stage information. Their presence in later-stage model explanations does not make them available for initial screening.",
        "- These results characterize the chosen synthetic scenario and its frozen model. They do not establish causation or claim empirical findings about real employees.",
        "",
        "## Figures",
        "",
        "- `figures/feature-importance-by-stage.svg` — frozen model SHAP importance by stage.",
        "- `figures/train-factor-associations-by-role.svg` — feature-to-Q associations by role family in synthetic training data.",
        "",
        "The notebook `notebooks/synthetic/synthetic-v2-factor-analysis.ipynb` presents the analysis tables and figures.",
        "",
    ]
    (output / "factor-analysis.md").write_text("\n".join(lines), encoding="utf-8")


def run():
    candidate = _frozen_candidate()
    from ml.data_generation.engineering_profiles import read_yaml

    generator = read_yaml(ROOT / "data/config/generator_v2.yml")
    global_features = {
        stage: candidate["stages"][stage]["explanations"]["features"]
        for stage in ("match", "screening", "assessment", "interview", "offer")
    }
    output = OUTPUT
    (output / "figures").mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "synthetic_v2_factor_analysis_v1",
        "dataset": "synthetic-v2",
        "registered_release": "synthetic-v2-20261215",
        "candidate_weights_match_registered_release": True,
        "target": "Q",
        "generator_evidence_weights": generator["outcome_signal"]["weights"],
        "frozen_model_stage_shap": global_features,
        "match_train_associations_by_role": _role_correlations(),
        "limitations": [
            "Synthetic-scenario associations only; not causal effects or real-company evidence.",
            "Role-family correlations are univariate and can be confounded by other generated features.",
            "Composite matching signals overlap with their component features.",
        ],
    }
    write_json(output / "factor-analysis.json", report)
    _figures(
        global_features, report["match_train_associations_by_role"], output / "figures"
    )
    _report(report, output)
    print(f"Factor analysis written to {output}", flush=True)
    return report


if __name__ == "__main__":
    run()
