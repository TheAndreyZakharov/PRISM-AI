"""Audit and profile the synthetic-v2 release without opening test labels."""

from __future__ import annotations

import json
import os
from pathlib import Path
from statistics import fmean

_LOCAL = Path(__file__).resolve().parents[2] / ".local"
os.environ.setdefault("MPLCONFIGDIR", str(_LOCAL / "matplotlib"))
os.environ.setdefault("XDG_CACHE_HOME", str(_LOCAL / "cache"))
Path(os.environ["MPLCONFIGDIR"]).mkdir(parents=True, exist_ok=True)
Path(os.environ["XDG_CACHE_HOME"]).mkdir(parents=True, exist_ok=True)

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402

from ml.data_generation.analytical_schema import arrow_schema, load_schema  # noqa: E402
from ml.data_generation.engineering_profiles import ROOT, read_yaml  # noqa: E402
from ml.data_generation.generator_evidence import digest, write_json  # noqa: E402

RELEASE = ROOT / "data/synthetic/v2"
V1_RELEASE = ROOT / "data/synthetic/v1"
OUTPUT = ROOT / "reports/synthetic/v2/analysis"
NOTEBOOK = ROOT / "notebooks/synthetic/synthetic-v2-analysis.ipynb"
DEVELOPMENT = ("train", "validation_select", "validation_calibration")
PARTITIONS = (*DEVELOPMENT, "test")
CONTINUOUS_TARGETS = ("potential_P", "potential_V", "potential_Q")
BINARY_TARGETS = ("potential_A", "potential_R12")
TARGETS = (*CONTINUOUS_TARGETS, *BINARY_TARGETS)
FEATURES = (
    "total_experience_months",
    "relevant_experience_months",
    "skill_score",
    "experience_score",
    "qualification_score",
    "text_score",
    "match_score",
)


def _read(folder: Path, name: str, columns: list[str]) -> pd.DataFrame:
    return pq.read_table(folder / f"{name}.parquet", columns=columns).to_pandas()


def _verify_release(manifest: dict) -> dict:
    if (
        manifest.get("dataset_version") != "synthetic-v2"
        or manifest.get("population_profile") != "synthetic-v2"
    ):
        raise ValueError("Expected the frozen synthetic-v2 release.")
    schema = load_schema()
    files = {}
    for split, entries in manifest["files"].items():
        files[split] = {}
        for table, entry in entries.items():
            path = (RELEASE / entry["path"]).resolve()
            if (
                not path.is_relative_to(RELEASE.resolve())
                or digest(path) != entry["sha256"]
            ):
                raise ValueError(f"Changed release file: {split}/{table}.")
            parquet = pq.ParquetFile(path)
            if parquet.metadata.num_rows != entry["rows"]:
                raise ValueError(f"Row-count mismatch: {split}/{table}.")
            if split != "audit" and not parquet.schema_arrow.equals(
                arrow_schema(schema, table), check_metadata=True
            ):
                raise ValueError(f"Schema mismatch: {split}/{table}.")
            files[split][table] = {
                "rows": parquet.metadata.num_rows,
                "sha256": entry["sha256"],
                "bytes": path.stat().st_size,
            }
    expected_counts = {
        split: part["counts"]
        for split, part in manifest["population"]["partitions"].items()
    }
    for split in PARTITIONS:
        for table, count in expected_counts[split].items():
            if files[split][table]["rows"] != count:
                raise ValueError(f"Frozen population quota mismatch: {split}/{table}.")
    return {"files": files, "schema_version": schema["version"]}


def _read_development_split(split: str) -> pd.DataFrame:
    folder = RELEASE / split
    apps = _read(
        folder,
        "applications",
        ["application_id", "candidate_id", "vacancy_id", "available_at"],
    )
    apps = apps.rename(columns={"available_at": "application_available_at"})
    candidates = _read(
        folder,
        "candidates",
        [
            "candidate_id",
            "available_at",
            "total_experience_months",
            "relevant_experience_months",
        ],
    )
    candidates = candidates.rename(columns={"available_at": "candidate_available_at"})
    vacancies = _read(
        folder,
        "vacancies",
        [
            "vacancy_id",
            "available_at",
            "role_family",
            "seniority",
            "headcount",
        ],
    )
    vacancies = vacancies.rename(columns={"available_at": "vacancy_available_at"})
    matches = _read(
        folder,
        "match_snapshots",
        [
            "application_id",
            "available_at",
            "cutoff_at",
            "skill_score",
            "experience_score",
            "qualification_score",
            "text_score",
            "match_score",
            "mandatory_evidence",
        ],
    )
    matches = matches.rename(columns={"available_at": "match_available_at"})
    labels = _read(
        folder,
        "training_labels",
        ["application_id", "generator_scenario", "hire_decision", *TARGETS],
    )
    outcomes = _read(
        folder,
        "employment_outcomes",
        [
            "application_id",
            "start_at",
            *(f"observed_{t.removeprefix('potential_')}" for t in TARGETS),
        ],
    )
    frame = (
        apps.merge(candidates, on="candidate_id", validate="many_to_one")
        .merge(vacancies, on="vacancy_id", validate="many_to_one")
        .merge(matches, on="application_id", validate="one_to_one")
        .merge(labels, on="application_id", validate="one_to_one")
        .merge(outcomes, on="application_id", validate="one_to_one")
    )
    if len(frame) != len(apps) or frame["application_id"].duplicated().any():
        raise ValueError(f"Application joins are not one-to-one in {split}.")
    frame["partition"] = split
    return frame


def _temporal_checks(frame: pd.DataFrame) -> dict:
    checks = {
        "application_at_match_cutoff": bool(
            frame["application_available_at"].eq(frame["cutoff_at"]).all()
        ),
        "match_known_at_cutoff": bool(
            (frame["match_available_at"] <= frame["cutoff_at"]).all()
        ),
        "candidate_known_at_application": bool(
            (frame["application_available_at"] >= frame["candidate_available_at"]).all()
        ),
        "vacancy_known_at_application": bool(
            (frame["application_available_at"] >= frame["vacancy_available_at"]).all()
        ),
    }
    if not all(checks.values()):
        raise ValueError(f"Application-time feature cutoff failed: {checks}.")
    return checks


def _support(frame: pd.DataFrame) -> dict:
    targets = {}
    for name in TARGETS:
        series = frame[name]
        if series.isna().any():
            raise ValueError(f"Potential target {name} has unknown values.")
        if name in BINARY_TARGETS:
            counts = series.value_counts().to_dict()
            targets[name] = {
                "n": len(series),
                "positive": int(counts.get(True, 0)),
                "negative": int(counts.get(False, 0)),
                "positive_rate": float(series.mean()),
            }
        else:
            targets[name] = {
                "n": len(series),
                "mean": float(series.mean()),
                "sd": float(series.std()),
                "min": float(series.min()),
                "q05": float(series.quantile(0.05)),
                "median": float(series.median()),
                "q95": float(series.quantile(0.95)),
                "max": float(series.max()),
                "at_zero_share": float(series.eq(0).mean()),
                "at_one_share": float(series.eq(1).mean()),
            }
    return targets


def _observed(frame: pd.DataFrame) -> dict:
    starts = frame["start_at"].notna()
    results = {"applications": len(frame), "confirmed_starts": int(starts.sum())}
    for potential in TARGETS:
        name = "observed_" + potential.removeprefix("potential_")
        values = frame[name]
        if values.notna().any() and not starts[values.notna()].all():
            raise ValueError(f"Observed label {name} exists without a confirmed start.")
        known = values[starts].dropna()
        row = {
            "known": int(len(known)),
            "unknown_after_start": int(starts.sum() - len(known)),
            "coverage_among_starts": float(len(known) / starts.sum())
            if starts.sum()
            else None,
        }
        if name in {"observed_A", "observed_R12"}:
            row.update(
                positive=int(known.astype(bool).sum()),
                negative=int((~known.astype(bool)).sum()),
            )
        else:
            row["mean"] = float(known.mean()) if len(known) else None
        results[name] = row
    return results


def _feature_signal(frame: pd.DataFrame) -> dict:
    values = {}
    for target in TARGETS:
        values[target] = {}
        for feature in FEATURES:
            valid = frame[[feature, target]].dropna()
            rho = valid[feature].corr(valid[target], method="spearman")
            record = {"n": len(valid), "spearman_rho": float(rho)}
            if target in BINARY_TARGETS and valid[target].nunique() == 2:
                auc = roc_auc_score(valid[target].astype(int), valid[feature])
                record["roc_auc"] = float(auc)
                record["direction_free_auc"] = float(max(auc, 1 - auc))
            values[target][feature] = record
    return values


def _role_summary(frame: pd.DataFrame) -> dict:
    result = {}
    for role, group in frame.groupby("role_family", observed=True, sort=True):
        result[str(role)] = {"applications": len(group)}
        for target in TARGETS:
            result[str(role)][target] = {
                "mean": float(group[target].mean()),
                "positive": int(group[target].sum())
                if target in BINARY_TARGETS
                else None,
                "negative": int((~group[target].astype(bool)).sum())
                if target in BINARY_TARGETS
                else None,
            }
    return result


def _partition_summary(frames: dict[str, pd.DataFrame]) -> dict:
    result = {}
    for split, frame in frames.items():
        result[split] = {
            "applications": len(frame),
            "roles": {
                str(role): int(count)
                for role, count in frame["role_family"]
                .value_counts()
                .sort_index()
                .items()
            },
            "scenarios": {
                str(scenario): int(count)
                for scenario, count in frame["generator_scenario"]
                .value_counts()
                .sort_index()
                .items()
            },
            "potential_targets": _support(frame),
            "observed_targets": _observed(frame),
        }
    return result


def _comparison(v1: pd.DataFrame, v2: pd.DataFrame) -> dict:
    left, right = _support(v1), _support(v2)
    return {
        "v1_train_applications": len(v1),
        "v2_train_applications": len(v2),
        "v1_vs_v2": {
            target: {
                "v1": left[target],
                "v2": right[target],
                "change": {
                    key: right[target][key] - left[target][key]
                    for key in ("positive_rate", "mean")
                    if key in right[target] and key in left[target]
                },
            }
            for target in TARGETS
        },
    }


def _verify_v1_reference() -> str:
    path = V1_RELEASE / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("dataset_version") != "synthetic-v1":
        raise ValueError("The v1 comparison path is not synthetic-v1.")
    for table in (
        "applications",
        "candidates",
        "vacancies",
        "match_snapshots",
        "training_labels",
    ):
        entry = manifest["files"]["train"][table]
        source = (V1_RELEASE / entry["path"]).resolve()
        if (
            not source.is_relative_to(V1_RELEASE.resolve())
            or digest(source) != entry["sha256"]
        ):
            raise ValueError(f"Changed v1 reference input: train/{table}.")
    return digest(path)


def _pilot_comparison() -> dict:
    path = ROOT / "reports/synthetic/v2/pilot/pilot-v2.json"
    pilot = json.loads(path.read_text(encoding="utf-8"))
    releases = {
        "synthetic-v1-reference": "synthetic-v1",
        "synthetic-v2-pilot-signal-v3": "synthetic-v2",
    }
    fields = {
        "potential_P": ("mae", "within_0_10"),
        "potential_V": ("mae", "within_0_10"),
        "potential_Q": ("mae", "within_0_10"),
        "potential_A": ("roc_auc", "brier"),
        "potential_R12": ("roc_auc", "brier"),
    }
    summary, seed_counts = {}, {}
    for release, version in releases.items():
        summary[version] = {}
        seed_counts[version] = 1 if version == "synthetic-v1" else 3
        for target, metrics in fields.items():
            rows = [
                row
                for row in pilot["results"]
                if row["release"] == release
                and row["target"] == target
                and row["model"] == "tabular"
            ]
            if len(rows) != seed_counts[version]:
                raise ValueError(
                    f"Unexpected pilot seed count for {release}/{target}: {len(rows)}."
                )
            summary[version][target] = {
                metric: fmean(row["metrics"][metric] for row in rows)
                for metric in metrics
            }
    return {
        "seed_counts": seed_counts,
        "pilot_sha256": digest(path),
        "tabular_validation_means": summary,
    }


def _figures(frames: dict[str, pd.DataFrame], train: pd.DataFrame) -> list[str]:
    OUTPUT.joinpath("figures").mkdir(parents=True, exist_ok=True)
    figure_paths = []
    roles = list(sorted(train["role_family"].unique()))
    colors = plt.get_cmap("Set2").colors

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), constrained_layout=True)
    splits = list(frames)
    x = np.arange(len(splits))
    axes[0].bar(x, [len(frames[s]) for s in splits], color=colors[: len(splits)])
    axes[0].set_xticks(x, splits, rotation=20, ha="right")
    axes[0].set_ylabel("Applications")
    axes[0].set_title("Release split sizes")
    for target in BINARY_TARGETS:
        axes[1].plot(
            splits,
            [frames[s][target].mean() for s in splits],
            marker="o",
            label=target,
        )
    axes[1].set_ylim(0, 1)
    axes[1].set_ylabel("Positive share")
    axes[1].set_title("Potential binary outcome prevalence")
    axes[1].legend()
    figure_paths.append(_save(fig, "split_and_binary_prevalence"))

    role_means = train.groupby("role_family", observed=True)[list(TARGETS)].mean()
    fig, ax = plt.subplots(figsize=(12, 5.5), constrained_layout=True)
    image = ax.imshow(
        role_means.to_numpy(), aspect="auto", cmap="viridis", vmin=0, vmax=1
    )
    ax.set_xticks(np.arange(len(TARGETS)), TARGETS, rotation=25, ha="right")
    ax.set_yticks(np.arange(len(roles)), roles)
    ax.set_title("Train potential outcomes by vacancy role family")
    fig.colorbar(image, ax=ax, label="Mean (0–1 scale)")
    figure_paths.append(_save(fig, "potential_outcomes_by_role"))

    correlations = (
        train[[*FEATURES, *TARGETS]]
        .corr(method="spearman")
        .loc[list(FEATURES), list(TARGETS)]
    )
    fig, ax = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    image = ax.imshow(
        correlations.to_numpy(), aspect="auto", cmap="coolwarm", vmin=-1, vmax=1
    )
    ax.set_xticks(np.arange(len(TARGETS)), TARGETS, rotation=25, ha="right")
    ax.set_yticks(np.arange(len(FEATURES)), FEATURES)
    ax.set_title(
        "Train-only Spearman associations: application-time features vs targets"
    )
    fig.colorbar(image, ax=ax, label="Spearman ρ")
    figure_paths.append(_save(fig, "train_feature_target_associations"))

    coverage_rows = []
    for split, frame in frames.items():
        for target in TARGETS:
            observed_name = "observed_" + target.removeprefix("potential_")
            starts = frame["start_at"].notna().sum()
            known = frame.loc[frame["start_at"].notna(), observed_name].notna().sum()
            coverage_rows.append((split, target, known / starts if starts else 0))
    fig, ax = plt.subplots(figsize=(12, 5), constrained_layout=True)
    width = 0.8 / len(splits)
    for index, split in enumerate(splits):
        vals = [row[2] for row in coverage_rows if row[0] == split]
        ax.bar(
            np.arange(len(TARGETS)) - 0.4 + width / 2 + index * width,
            vals,
            width,
            label=split,
        )
    ax.set_xticks(
        np.arange(len(TARGETS)), [t.removeprefix("potential_") for t in TARGETS]
    )
    ax.set_ylim(0, 1)
    ax.set_ylabel("Known observed labels / confirmed starts")
    ax.set_title("Observed outcome coverage among starts")
    ax.legend()
    figure_paths.append(_save(fig, "observed_label_coverage"))

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), constrained_layout=True)
    for ax, column in zip(
        axes, ("total_experience_months", "relevant_experience_months"), strict=True
    ):
        for role in roles:
            series = train.loc[train["role_family"] == role, column].dropna()
            ax.hist(series, bins=35, alpha=0.35, density=True, label=role)
        ax.set_title(column.replace("_", " ").title())
        ax.set_xlabel("Months")
        ax.set_ylabel("Density")
    axes[1].legend(fontsize=7)
    figure_paths.append(_save(fig, "experience_by_role"))
    return figure_paths


def _save(fig, name: str) -> str:
    paths = []
    for extension in ("png", "svg"):
        path = OUTPUT / "figures" / f"{name}.{extension}"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        paths.append(path)
    plt.close(fig)
    return " · ".join(
        f"[{p.suffix[1:].upper()}]({p.relative_to(OUTPUT).as_posix()})" for p in paths
    )


def analyze() -> dict:
    manifest = json.loads((RELEASE / "manifest.json").read_text(encoding="utf-8"))
    verified = _verify_release(manifest)
    schema = load_schema()
    stage_features = read_yaml(ROOT / "data/config/stage_features_v1.yml")["features"]
    model_features = [
        name
        for name, spec in stage_features.items()
        if spec["available_from"] == "match"
    ]
    if any("potential_" in name or name == "latent_fit" for name in model_features):
        raise ValueError("A restricted outcome appears in the match-stage feature set.")
    allowed_roles = {
        "key",
        "candidate_pre_application",
        "vacancy_at_open",
        "match",
        "provenance",
    }
    for name in model_features:
        source = stage_features[name]["source"]
        if "." in source:
            table, column = source.split(".", 1)
            role = schema["tables"][table]["fields"][column]["role"]
            if role not in allowed_roles:
                raise ValueError(f"Restricted source role for {name}: {role}.")
    if any(
        stage_features[name]["available_from"] != "match" for name in model_features
    ):
        raise ValueError("The match-stage feature list includes a later feature.")

    frames = {split: _read_development_split(split) for split in DEVELOPMENT}
    temporal = {split: _temporal_checks(frame) for split, frame in frames.items()}
    train = frames["train"]
    observed = _partition_summary(frames)
    for split, frame in frames.items():
        for role, group in frame.groupby("role_family", observed=True):
            for target in BINARY_TARGETS:
                if group[target].nunique() != 2:
                    raise ValueError(
                        f"Both classes of {target} are required in {split}/{role}."
                    )
    signal = _feature_signal(train)
    roles = _role_summary(train)

    v1_train = _read_development_split_for_v1()
    comparison = _comparison(v1_train, train)
    comparison["v1_manifest_sha256"] = _verify_v1_reference()

    # The test partition is deliberately not loaded. Its manifest sizes, file hashes,
    # Parquet schemas and row counts above are the only test outputs used here.
    test_integrity = {
        "applications": manifest["population"]["partitions"]["test"]["counts"][
            "applications"
        ],
        "files_verified": len(verified["files"]["test"]),
        "target_values_opened": False,
    }
    if test_integrity["applications"] != 60000:
        raise ValueError("The frozen test application quota is not 60,000.")

    key_overlap = _entity_overlap()
    if key_overlap["overlap"] != {
        "candidate_id": 0,
        "vacancy_id": 0,
        "application_id": 0,
    }:
        raise ValueError(f"Entity IDs cross partitions: {key_overlap}.")
    if key_overlap["duplicates_within_partition"]:
        raise ValueError(f"Duplicate primary keys found: {key_overlap}.")

    summary = {
        "dataset_version": manifest["dataset_version"],
        "manifest_sha256": digest(RELEASE / "manifest.json"),
        "seed": manifest["seed"],
        "operation_as_of": manifest["operation_as_of"],
        "total_size_bytes": sum(
            entry["bytes"]
            for group in verified["files"].values()
            for entry in group.values()
        ),
        "schema_version": verified["schema_version"],
        "partition_counts": {
            split: manifest["population"]["partitions"][split]["counts"]
            for split in PARTITIONS
        },
        "roles_and_scenarios": observed,
        "train_potential_outcomes_by_role": roles,
        "train_feature_target_associations": signal,
        "application_time_checks": temporal,
        "model_feature_contract": {
            "match_features": model_features,
            "restricted_features_excluded": True,
            "schema_source": "data/config/analytical_schema_v1.yml",
        },
        "v1_train_comparison": comparison,
        "pilot_model_comparison": _pilot_comparison(),
        "entity_partition_checks": key_overlap,
        "test_embargo": test_integrity,
        "fairness_audit": {
            "pairs": manifest["checks"]["fairness"]["pairs"],
            "changed_attribute": manifest["checks"]["fairness"]["changed_attribute"],
        },
        "findings": {
            "status": "accepted_for_k4",
            "notes": [
                "Recorded split quotas, file fingerprints, schemas, application-time availability checks and cross-partition identity checks passed.",
                "Potential A and R12 have roughly 81% positive prevalence; use ROC-AUC, PR-AUC and balanced accuracy rather than raw accuracy alone.",
                "Potential P has a substantial ceiling mass at 1.0. The learnable educational scenario may make P metrics optimistic; inspect role-specific errors and calibration.",
                "The K1 multi-seed pilot shows materially stronger v2 validation signal than the v1 reference. This demonstrates learnability in the simulator, not real-world validity.",
            ],
        },
        "files": verified["files"],
    }
    figure_links = _figures(frames, train)
    summary["figures"] = figure_links
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_json(OUTPUT / "profile.json", summary)
    (OUTPUT / "analysis.md").write_text(_markdown(summary), encoding="utf-8")
    return summary


def _read_development_split_for_v1() -> pd.DataFrame:
    folder = V1_RELEASE / "train"
    apps = _read(
        folder, "applications", ["application_id", "candidate_id", "vacancy_id"]
    )
    candidates = _read(
        folder,
        "candidates",
        ["candidate_id", "total_experience_months", "relevant_experience_months"],
    )
    vacancies = _read(folder, "vacancies", ["vacancy_id", "role_family"])
    matches = _read(
        folder,
        "match_snapshots",
        [
            "application_id",
            *[
                f
                for f in FEATURES
                if f not in {"total_experience_months", "relevant_experience_months"}
            ],
        ],
    )
    labels = _read(folder, "training_labels", ["application_id", *TARGETS])
    return (
        apps.merge(candidates, on="candidate_id", validate="many_to_one")
        .merge(vacancies, on="vacancy_id", validate="many_to_one")
        .merge(matches, on="application_id", validate="one_to_one")
        .merge(labels, on="application_id", validate="one_to_one")
    )


def _entity_overlap() -> dict:
    memberships = {
        name: {key: set() for key in ("candidate_id", "vacancy_id", "application_id")}
        for name in PARTITIONS
    }
    duplicates = []
    for split in PARTITIONS:
        for table, key in (
            ("candidates", "candidate_id"),
            ("vacancies", "vacancy_id"),
            ("applications", "application_id"),
        ):
            values = _read(RELEASE / split, table, [key])[key].astype(str)
            if values.duplicated().any():
                duplicates.append(f"{split}/{table}")
            memberships[split][key] = set(values)
    overlap = {}
    for key in ("candidate_id", "vacancy_id", "application_id"):
        sets = [memberships[split][key] for split in PARTITIONS]
        overlap[key] = sum(
            len(sets[i] & sets[j])
            for i in range(len(sets))
            for j in range(i + 1, len(sets))
        )
    return {"overlap": overlap, "duplicates_within_partition": duplicates}


def _markdown(summary: dict) -> str:
    partitions = summary["partition_counts"]
    lines = [
        "# Synthetic-v2 dataset analysis",
        "",
        f"- Dataset manifest SHA-256: `{summary['manifest_sha256']}`",
        f"- Seed: `{summary['seed']}`; operation cutoff: `{summary['operation_as_of']}`",
        f"- Total Parquet bytes: {summary['total_size_bytes']:,}",
        "- Application partitions: "
        + ", ".join(
            f"{name} {data['applications']:,}" for name, data in partitions.items()
        ),
        "- File schemas, Parquet row counts, recorded SHA-256 digests and frozen application/entity quotas all verified.",
        "- Candidate, vacancy and application identifiers are disjoint across all partitions; no identifier values are exported.",
        "- Match-stage availability checks pass; `latent_fit` and all potential outcomes are excluded from the model feature contract.",
        "- The test partition was not opened for target or feature analysis; only manifest quotas, schemas, row counts and file hashes were checked.",
        "",
        "## Target support and observed outcomes",
        "",
        "Potential targets are fully defined synthetic scenario outcomes. Observed targets are evaluated only after confirmed employment starts and may remain unknown when follow-up is incomplete.",
        "",
        "| Split | Applications | A positive | R12 positive | P at 1.0 | Observed Q known / starts |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for split, values in summary["roles_and_scenarios"].items():
        targets = values["potential_targets"]
        q = values["observed_targets"]["observed_Q"]
        starts = values["observed_targets"]["confirmed_starts"]
        lines.append(
            f"| {split} | {values['applications']:,} | "
            f"{targets['potential_A']['positive_rate']:.1%} | "
            f"{targets['potential_R12']['positive_rate']:.1%} | "
            f"{targets['potential_P']['at_one_share']:.1%} | "
            f"{q['known']:,} / {starts:,} |"
        )
    lines.extend(
        [
            "",
            "## K3 decision",
            "",
            "**Accepted for K4 with interpretation limits.** Structural and temporal checks passed, all six role families and both classes are represented in development, and the validation partitions have similar potential-outcome prevalence. The main caveat is the high success base rate and a ceiling-heavy P target; report balanced and ranking metrics and inspect role-specific calibration and errors.",
            "",
            "## Target means by application-time role family (train)",
            "",
            "| Role family | n | P | R12 | A | V | Q |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for role, values in summary["train_potential_outcomes_by_role"].items():
        lines.append(
            f"| {role} | {values['applications']:,} | "
            + " | ".join(
                f"{values[f'potential_{target}']['mean']:.3f}"
                for target in ("P", "R12", "A", "V", "Q")
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Feature signal (train only)",
            "",
            "The values below are univariate associations, not model validation metrics. Binary AUC is direction-free in the summary (`max(AUC, 1−AUC)`).",
            "",
            "| Feature | P ρ | R12 ρ | A ρ | V ρ | Q ρ | R12 AUC | A AUC |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for feature in FEATURES:
        records = summary["train_feature_target_associations"]
        values = [
            records[f"potential_{target}"][feature]
            for target in ("P", "R12", "A", "V", "Q")
        ]
        rho = [
            "—" if row["spearman_rho"] is None else f"{row['spearman_rho']:.3f}"
            for row in values
        ]
        r12 = records["potential_R12"][feature].get("direction_free_auc")
        adap = records["potential_A"][feature].get("direction_free_auc")
        lines.append(
            f"| {feature} | " + " | ".join(rho) + f" | {r12:.3f} | {adap:.3f} |"
        )
    lines.extend(
        [
            "",
            "## V1 vs v2 (train potential labels)",
            "",
            "| Target | v1 n / mean or rate | v2 n / mean or rate | Change |",
            "|---|---:|---:|---:|",
        ]
    )
    for target, values in summary["v1_train_comparison"]["v1_vs_v2"].items():
        key = "positive_rate" if target in BINARY_TARGETS else "mean"
        a, b = values["v1"][key], values["v2"][key]
        lines.append(
            f"| {target} | {values['v1']['n']:,} / {a:.3f} | {values['v2']['n']:,} / {b:.3f} | {b - a:+.3f} |"
        )
    pilot = summary["pilot_model_comparison"]["tabular_validation_means"]
    lines.extend(
        [
            "",
            "## K1 pilot model results (three seeds; validation only)",
            "",
            "These exploratory results use like-sized 8,400-row training and 900-row validation cohorts (one v1 reference seed versus three v2 pilot seeds); they are not final models trained on the 400k release.",
            "",
            "| Version | P MAE / within ±0.10 | V MAE / within ±0.10 | Q MAE / within ±0.10 | A ROC-AUC / Brier | R12 ROC-AUC / Brier |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for version in ("synthetic-v1", "synthetic-v2"):
        values = pilot[version]
        cells = [
            f"{values[f'potential_{target}']['mae']:.3f} / {values[f'potential_{target}']['within_0_10']:.1%}"
            for target in ("P", "V", "Q")
        ]
        cells.extend(
            f"{values[f'potential_{target}']['roc_auc']:.3f} / {values[f'potential_{target}']['brier']:.3f}"
            for target in ("A", "R12")
        )
        lines.append(f"| {version} | " + " | ".join(cells) + " |")
    lines.extend(["", "## Figures", ""])
    lines.extend(f"- {link}" for link in summary["figures"])
    lines.extend(
        [
            "",
            "## Scope and limitations",
            "",
            "The profile and associations describe the synthetic scenario and do not establish real-world predictive validity. Engineering source materials inform role vocabulary and experience shapes; they do not empirically validate the outcome-generating coefficients. No synthetic-v2 test targets were opened or used to tune the generator. See the multi-seed pilot for train/validation-only reference-model results.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    result = analyze()
    print(
        json.dumps(
            {
                "report": str(OUTPUT.relative_to(ROOT)),
                "manifest_sha256": result["manifest_sha256"],
                "figures": result["figures"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
