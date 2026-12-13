"""Render synthetic release charts using only the saved aggregate profile."""

import argparse
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from ml.artifact_io import atomic_json, digest, write_json
from ml.data_generation.engineering_profiles import ROOT
from ml.data_generation.profile_charts import ACCENT, DARK, plt, save


def _experience(data: dict, directory: Path) -> str:
    bands = data["source_reference"]["experience_shape_by_seniority"]
    figure, axes = plt.subplots(1, len(bands), figsize=(14, 4))
    for ax, (name, profile) in zip(axes, bands.items(), strict=True):
        for key, label, color in (
            ("source", "Source train", DARK),
            ("synthetic", "Synthetic train", ACCENT),
        ):
            values = np.array(profile[f"{key}_histogram"]) / profile[f"{key}_n"]
            ax.step(profile["months"], values, where="mid", color=color, label=label)
        ax.set_title(f"{name.capitalize()} · KS {profile['ks']:.03f}")
        ax.set_xlabel("Total experience, months")
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("Fraction per month")
    axes[0].legend(fontsize=8)
    figure.suptitle("Empirical experience distributions by seniority band")
    key = "experience_overlay"
    save(figure, directory, key)
    return key


def _coverage(data: dict, directory: Path) -> str:
    figure, axes = plt.subplots(1, 2, figsize=(14, 5.3))
    partitions = data["partitions"]
    roles = list(partitions["train"]["families"])
    positions = np.arange(len(roles))
    width = 0.18
    for index, (partition, item) in enumerate(partitions.items()):
        counts = item["families"]
        total = item["counts"]["applications"]
        ratios = [100 * counts[role] / total for role in roles]
        axes[0].bar(
            positions + (index - 1.5) * width,
            ratios,
            width=width,
            label=partition.replace("_", " "),
        )
    axes[0].set_xticks(
        positions, [name.replace("_", " ") for name in roles], rotation=28, ha="right"
    )
    axes[0].set_ylabel("Applications, percent of partition")
    axes[0].set_title("Coverage by engineering family")
    axes[0].legend(fontsize=8)
    role_funnel = data["funnel_by_role"]
    steps = list(next(iter(role_funnel.values())))
    for role, rates in role_funnel.items():
        fractions = np.array([rates[step]["fraction"] for step in steps])
        bounds = np.array([rates[step]["ci_95"] for step in steps]).T
        axes[1].errorbar(
            np.arange(len(steps)),
            fractions,
            yerr=[fractions - bounds[0], bounds[1] - fractions],
            marker="o",
            alpha=0.75,
            label=role.replace("_", " "),
        )
    axes[1].set_xticks(
        np.arange(len(steps)),
        [step.replace("_", " ") for step in steps],
        rotation=28,
        ha="right",
    )
    axes[1].set_title("Train stage completion given the preceding event")
    axes[1].set_ylabel("Conditional fraction with 95% interval")
    axes[1].legend(fontsize=7, loc="best")
    figure.suptitle("Engineering role allocation and recruitment event coverage")
    key = "roles_and_funnel"
    save(figure, directory, key)
    return key


def _numeric(data: dict, directory: Path) -> str:
    pairs = data["train_correlations"]
    columns = sorted({name for pair in pairs for name in pair.split(" / ")})
    values = np.eye(len(columns))
    for pair, correlation in pairs.items():
        a, b = pair.split(" / ")
        i, j = columns.index(a), columns.index(b)
        values[i, j] = values[j, i] = correlation["rho"]
    figure, ax = plt.subplots(figsize=(8, 7))
    image = ax.imshow(values, vmin=-1, vmax=1, cmap="RdBu")
    display = [name.replace("_", " ") for name in columns]
    ax.set_xticks(range(len(columns)), display, rotation=30, ha="right")
    ax.set_yticks(range(len(columns)), display)
    for i, row in enumerate(values):
        for j, value in enumerate(row):
            if np.isfinite(value):
                ax.text(
                    j,
                    i,
                    f"{value:+.2f}",
                    ha="center",
                    va="center",
                    color="white" if abs(value) > 0.65 else "black",
                )
    figure.colorbar(image, ax=ax, label="Spearman ρ", shrink=0.8)
    figure.suptitle(
        "Synthetic train: rank associations for initial scores and potential Q"
    )
    key = "numeric_associations"
    save(figure, directory, key)
    return key


def _outcomes(data: dict, directory: Path) -> str:
    figure, axes = plt.subplots(1, 2, figsize=(14, 6))
    stage = data["stage_events"]
    names, values = zip(*sorted(stage.items(), key=lambda item: item[1]))
    axes[0].barh([name.replace("_", " ") for name in names], values, color=DARK)
    axes[0].set_title("Confirmed recruiting events in train")
    axes[0].set_xlabel("Event records")
    missing = data["missingness"]
    fields = sorted(
        missing, key=lambda name: missing[name]["missing"] / missing[name]["rows"]
    )
    axes[1].barh(
        [name.replace("_", " ") for name in fields],
        [100 * missing[name]["missing"] / missing[name]["rows"] for name in fields],
        color=ACCENT,
    )
    axes[1].set_title("Missing input and outcome fields in train")
    axes[1].set_xlabel("Missing, percent of eligible records")
    figure.suptitle("Stage frequencies and coverage of observed evidence")
    key = "events_and_missingness"
    save(figure, directory, key)
    return key


def render(profile: Path, directory: Path) -> None:
    data = json.loads(profile.read_text(encoding="utf-8"))
    directory.mkdir(parents=True, exist_ok=True)
    charts = [
        _experience(data, directory),
        _coverage(data, directory),
        _numeric(data, directory),
        _outcomes(data, directory),
    ]
    fragments = []
    for index, chart in enumerate(charts):
        svg = (directory / f"{chart}.svg").read_text(encoding="utf-8")
        fragments.append(
            f'<section aria-label="Release chart {index + 1}">{svg[svg.index("<svg") :]}</section>'
        )
    (directory / "realism.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>PRISM-AI synthetic data v1</title>"
        "<style>body{font:16px system-ui;margin:2rem auto;max-width:76rem;padding:0 1rem}"
        "svg{width:100%;height:auto}</style><h1>PRISM-AI synthetic data v1</h1>"
        + "".join(fragments)
        + "</html>\n",
        encoding="utf-8",
    )


def publish(release: Path) -> Path:
    """Render and index a new immutable report for a release manifest."""
    from ml.data_generation.profile_synthetic_release import profile

    checksum = digest(release / "manifest.json")
    run = checksum.split(":", 1)[1][:16]
    root = ROOT / "reports"
    runs = root / "synthetic" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    destination = runs / run
    index = root / "index.md"
    target = (destination / "realism.html").relative_to(root).as_posix()
    lock = ROOT / ".local" / "synthetic-report-index.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if not destination.exists():
            with TemporaryDirectory(dir=runs, prefix=".render-") as staging:
                temporary = Path(staging) / run
                temporary.mkdir()
                write_json(temporary / "profile.json", profile(release))
                render(temporary / "profile.json", temporary)
                atomic_json(
                    temporary / "manifest.json",
                    {
                        "dataset_manifest_sha256": checksum,
                        "dataset": release.relative_to(ROOT).as_posix(),
                    },
                )
                temporary.rename(destination)
        metadata = json.loads((destination / "manifest.json").read_text())
        if metadata["dataset_manifest_sha256"] != checksum:
            raise ValueError("Report run ID collision.")
        contents = index.read_text(encoding="utf-8")
        if f"]({target})" not in contents:
            marker = "\n## D1 —"
            entry = f"\n- [Выпуск {run}]({target}) · [Профиль](synthetic/runs/{run}/profile.json)\n"
            if marker not in contents:
                raise ValueError("The report index is missing the D1 heading.")
            updated = contents.replace(marker, entry + marker, 1)
            with TemporaryDirectory(dir=root, prefix=".index-") as staging:
                temporary = Path(staging) / "index.md"
                temporary.write_text(updated, encoding="utf-8")
                temporary.replace(index)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--release", type=Path)
    args = parser.parse_args()
    if args.release and not (args.profile or args.output):
        release = args.release.resolve()
        if not release.is_relative_to(ROOT):
            parser.error("Use a dataset inside the repository.")
        print(publish(release))
        return
    if args.release or not (args.profile and args.output):
        parser.error("Specify --release or the pair --profile and --output.")
    profile, directory = args.profile.resolve(), args.output.resolve()
    if not profile.is_relative_to(ROOT) or not directory.is_relative_to(ROOT):
        raise SystemExit("Keep synthetic release reports within the repository.")
    render(profile, directory)


if __name__ == "__main__":
    main()
