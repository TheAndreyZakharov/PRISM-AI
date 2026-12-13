"""Publish checked D3 validation-selection metrics, curves and model comparisons."""

import argparse
import csv
import fcntl
import json
import re
import tempfile
from collections import defaultdict
from datetime import datetime
from itertools import product
from pathlib import Path

import numpy as np

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_evidence import digest, write_json
from ml.evaluation.definitions import quality_definitions
from ml.evaluation.model_charts import (
    comparison_chart,
    learning_chart,
    paired_model_charts,
    predictions_chart,
    ranking_chart,
    trial_chart,
)
from ml.evaluation.prediction import vacancy_leader_changes
from ml.evaluation.prediction import vacancy_ranking_curve as _ranking
from ml.features.release import DEFAULT_RELEASE
from ml.modeling.compare_multitask import compare as paired_multitask
from ml.modeling.efficiency_report import render as render_efficiency
from ml.modeling.experiment_inventory import inventory
from ml.modeling.matrices import load_stage, tabular_matrix
from ml.modeling.stage_comparison import COMPONENTS, WEIGHT_FIELDS
from ml.modeling.stage_data import PROTOCOL_FILE, _release_inputs
from ml.modeling.vacancy_forecasts import (
    _snapshot_rows,
    predict_vacancy_component,
    vacancy_targets,
)
from ml.training.baselines import measure, portable_predict

LOCAL = ROOT / ".local" / "d3"
REPORTS = ROOT / "reports"
FOLD = "validation_select"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _by_role(kind: str, family, actual, predicted) -> dict:
    return {
        value.decode("ascii"): measure(
            kind, actual[family == value], predicted[family == value]
        )
        for value in np.unique(family)
    }


class Cohort:
    def __init__(self, data: Path, stage: str):
        self.records, self.schema = load_stage(data, FOLD, stage)
        self.columns = {
            name: index for index, name in enumerate(self.schema["target_columns"])
        }
        self.numeric = tabular_matrix(
            self.records, self.schema["category_sizes"]
        ).astype(np.float64)

    def select(self, origin: str, heads: list[str]) -> np.ndarray:
        values = self.records[origin]
        return np.isfinite(values[:, [self.columns[name] for name in heads]]).any(
            axis=1
        )

    def actual(self, origin: str, target: str) -> np.ndarray:
        return self.records[origin][:, self.columns[target]]


def _weight_sensitivity(
    cohort: Cohort, prediction: dict, actual: np.ndarray
) -> tuple[dict, dict]:
    definitions = quality_definitions()
    forecasts = np.column_stack([prediction[component] for component in COMPONENTS])
    outcomes = np.column_stack(
        [cohort.actual("potential", component) for component in COMPONENTS]
    )
    vacancies = cohort.records["vacancy_id"]
    result = {}
    canonical = np.asarray(
        [definitions["quality_weights_v1"][name] for name in WEIGHT_FIELDS]
    )
    expected = forecasts @ canonical
    stored = prediction["Q"]
    # Serialized components and the weighted result were evaluated in float32.
    tolerance = 4 * float(np.finfo(stored.dtype).eps)
    np.testing.assert_allclose(expected, stored, atol=tolerance, rtol=0)
    if np.any((forecasts < 0) | (forecasts > 1)):
        raise ValueError("The quality component predictions are outside [0, 1].")
    for name, config in definitions["sensitivity_weights"].items():
        weights = np.asarray([config[key] for key in WEIGHT_FIELDS])
        scores = forecasts @ weights
        reweighted_outcome = outcomes @ weights
        result[name] = {
            "weights": config,
            "own_target": measure("regression", reweighted_outcome, scores),
            "own_target_ranking": _ranking(reweighted_outcome, scores, vacancies),
            "canonical_ranking": _ranking(actual, scores, vacancies),
            "leader_changes": vacancy_leader_changes(stored, scores, vacancies),
        }
    return result, {
        "absolute_tolerance": tolerance,
        "maximum_absolute_difference": float(np.max(np.abs(expected - stored))),
    }


def _row(stage, target, family, origin, seed, metrics, primary, folder):
    return {
        "stage": stage,
        "target": target,
        "family": family,
        "label_origin": origin,
        "seed": seed,
        "metric": primary,
        "value": metrics[primary],
        "evaluated_rows": metrics["evaluated_n"],
        "output": str(folder),
    }


def _classical(stage, runs, cohort, targets, source, output):
    for name in runs:
        current, target, family = name.split("-", maxsplit=2)
        if current != stage:
            continue
        base = source / name
        model = _read(base / "manifest.json")
        folder = Path("classical") / name
        destination = output / folder
        destination.mkdir(parents=True)
        kind, primary = (targets[target][key] for key in ("kind", "primary"))
        diagnostics = []
        actual = cohort.actual("potential", target)
        for fit in model["refits"]:
            seed = fit["seed"]
            scores = np.load(base / f"seed-{seed}-validation.npy", allow_pickle=False)
            if scores.shape != actual.shape or not np.isfinite(scores).all():
                raise ValueError(f"Incomplete classical predictions at {name}/{seed}.")
            diagnostics.append((str(seed), kind, actual, scores))
            if target == "Q":
                fit["vacancy_ranking"] = _ranking(
                    actual, scores, cohort.records["vacancy_id"]
                )
            yield _row(
                stage,
                target,
                family,
                "potential",
                seed,
                fit["metrics"],
                primary,
                folder,
            )
        write_json(destination / "metrics.json", model)
        predictions_chart(destination / "predictions.svg", diagnostics)
        trial_chart(destination / "tuning.svg", primary, model["trials"])
        if target == "Q":
            ranking_chart(
                destination / "ranking.svg",
                {str(fit["seed"]): fit["vacancy_ranking"] for fit in model["refits"]},
            )


def _neural(stage, runs, cohort, targets, source, output):
    for name in runs:
        base = source / name
        model = _read(base / "manifest.json")
        if model["stage"] != stage:
            continue
        origin, family, seed = (
            model[key] for key in ("label_origin", "family", "seed")
        )
        folder = Path("neural") / name
        destination = output / folder
        destination.mkdir(parents=True)
        keep = cohort.select(origin, model["targets"])
        if model["validation_rows"] != keep.sum():
            raise ValueError(f"Changed observed-outcome cohort at {name}.")
        diagnostics = []
        with np.load(
            base / "validation-predictions.npz", allow_pickle=False
        ) as predictions:
            if set(predictions.files) != set(model["validation_metrics"]):
                raise ValueError(f"Changed prediction heads at {name}.")
            for target, metrics in model["validation_metrics"].items():
                actual, scores = (
                    cohort.actual(origin, target)[keep],
                    predictions[target],
                )
                if scores.shape != actual.shape or not np.isfinite(scores).all():
                    raise ValueError(
                        f"Incomplete neural predictions at {name}/{target}."
                    )
                diagnostics.append((target, targets[target]["kind"], actual, scores))
                yield _row(
                    stage,
                    target,
                    family,
                    origin,
                    seed,
                    metrics,
                    targets[target]["primary"],
                    folder,
                )
            if origin == "potential":
                actual = cohort.actual(origin, "Q")
                model["vacancy_ranking"] = _ranking(
                    actual, predictions["Q"], cohort.records["vacancy_id"]
                )
                if set(COMPONENTS) <= set(predictions.files):
                    model["quality_weight_sensitivity"], model["quality_formula"] = (
                        _weight_sensitivity(cohort, predictions, actual)
                    )
                label = (
                    "Canonical weights"
                    if "quality_weight_sensitivity" in model
                    else "Direct Q"
                )
                curves = {label: model["vacancy_ranking"]}
                curves.update(
                    {
                        name: group["canonical_ranking"]
                        for name, group in model.get(
                            "quality_weight_sensitivity", {}
                        ).items()
                    }
                )
                ranking_chart(destination / "ranking.svg", curves)
        write_json(destination / "metrics.json", model)
        predictions_chart(destination / "predictions.svg", diagnostics)
        learning_chart(
            destination / "epochs.svg",
            model["records"],
            {
                target: targets[target]["primary"]
                for target in model["validation_metrics"]
            },
        )


def _baselines(stage, manifest, cohort, targets, source, output, origin):
    for key, spec in manifest["results"].items():
        current, target, family = key.split("/")
        if current != stage:
            continue
        path = (source / spec["path"]).resolve()
        if not path.is_relative_to(source) or digest(path) != spec["sha256"]:
            raise ValueError(f"Changed portable baseline at {key}.")
        group = "baselines" if origin == "potential" else "observed-baselines"
        folder = Path(group) / f"{stage}-{target}-{family}"
        destination = output / folder
        destination.mkdir(parents=True)
        kind, primary = (targets[target][key] for key in ("kind", "primary"))
        labels = cohort.actual(origin, target)
        known = np.isfinite(labels)
        actual = labels[known]
        if spec["validation_rows"] != len(actual):
            raise ValueError(f"Changed {origin} baseline cohort at {key}.")
        scores = portable_predict(_read(path)["parameters"], cohort.numeric[known])
        metrics = measure(kind, actual, scores)
        if metrics != spec["metric"]:
            raise ValueError(f"Changed {origin} baseline metrics at {key}.")
        result = {
            **spec,
            "by_role": _by_role(
                kind, cohort.records["role_family"][known], actual, scores
            ),
        }
        if origin == "potential" and target == "Q":
            result["vacancy_ranking"] = _ranking(
                actual, scores, cohort.records["vacancy_id"][known]
            )
            ranking_chart(
                destination / "ranking.svg", {family: result["vacancy_ranking"]}
            )
        write_json(destination / "metrics.json", result)
        predictions_chart(
            destination / "predictions.svg", [(target, kind, actual, scores)]
        )
        yield _row(stage, target, family, origin, None, metrics, primary, folder)


def _vacancy(stage, manifest, cohort, outcomes, source, output):
    path = source / f"{stage}.json"
    spec = manifest["results"][stage]
    if digest(path) != spec["artifact_sha256"]:
        raise ValueError(f"Changed vacancy forecasting artifact at {stage}.")
    selected = _snapshot_rows(cohort.records, outcomes)
    expected = np.asarray(
        [outcomes[key][:2] for key in cohort.records["vacancy_id"][selected]]
    )
    if len(expected) != spec["selection_filled_vacancies"]:
        raise ValueError(f"Changed vacancy forecasting cohort at {stage}.")
    folder = Path("vacancy") / stage
    destination = output / folder
    destination.mkdir(parents=True)
    model = _read(path)
    features = cohort.numeric[selected]
    for target, index in (("cost", 0), ("time", 1)):
        diagnostics = []
        for family in ("dummy", "ridge", "huber"):
            key = f"{target}/{family}"
            scores = predict_vacancy_component(model["models"][key], features)
            diagnostics.append((family, "regression", expected[:, index], scores))
            yield _row(
                stage,
                target,
                family,
                "confirmed_fills",
                None,
                spec["metrics"][key],
                "mae",
                folder,
            )
        predictions_chart(destination / f"{target}.svg", diagnostics)
    write_json(destination / "metrics.json", spec)


def _overview(output: Path, rows: list[dict], stages: list[str]) -> list[str]:
    series = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        if row["value"] is not None:
            key = (row["target"], row["label_origin"], row["metric"])
            series[key][row["family"]][row["stage"]].append(row["value"])
    (output / "comparisons").mkdir()
    links = []
    for (target, origin, metric), families in sorted(series.items()):
        path = f"comparisons/{origin}-{target}.svg"
        comparison_chart(output / path, stages, metric, families)
        links.append(f"- [{origin.replace('_', ' ')} · {target} · {metric}]({path})")
    return links


def _index(
    output: Path,
    rows: list[dict],
    pending: dict,
    comparison_links: list[str],
    dataset_version: str,
) -> None:
    lines = [
        "# Recruitment model development comparison",
        "",
        f"Cohort — {dataset_version} `validation_select`.",
        "Binary scores are pre-calibration probabilities. The 0.50 confusion cutoff is diagnostic.",
        "Potential and observed outcomes have separate target definitions and denominators.",
        "Actual-versus-predicted panels show logarithmic binned counts.",
        "",
        f"Scheduled runs pending — {pending['classical']} classical studies and {pending['neural']} neural fits.",
        "",
        "[Per-seed comparison](comparison.csv) · [Verified schedule and seed summaries](inventory.json)",
        "[Report checksums](manifest.json)",
        "",
        "## Comparisons by checkpoint",
        "",
        "Markers show seed means. Error bars show one sample standard deviation where multiple seed fits are available.",
        "",
        *comparison_links,
        "",
        "## Model diagnostics",
        "",
    ]
    folders = dict.fromkeys(row["output"] for row in rows)
    for name in folders:
        artifacts = sorted((output / name).glob("*.svg"))
        links = " · ".join(f"[{path.stem}]({name}/{path.name})" for path in artifacts)
        lines.append(f"- **{name}** · [metrics]({name}/metrics.json) · {links}")
    (output / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _report_index(index: Path, output: Path) -> str:
    sections = re.split(r"(?m)(?=^## )", index.read_text(encoding="utf-8"))
    entry = (output / "index.md").relative_to(index.parent).as_posix()
    section = next(
        (number for number, text in enumerate(sections) if text.startswith("## D3 ")),
        None,
    )
    if section is None:
        raise ValueError("The report index is missing its D3 section.")
    heading = sections[section]
    sections[section] = (
        f"{heading.rstrip()}\n- [Сравнение моделей {output.name}]({entry})\n\n"
    )
    return "".join(sections).rstrip() + "\n"


def _publish_report(staged: Path, destination: Path, index: Path) -> None:
    with (staged.parent.parent / ".publish.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if destination.exists():
            raise FileExistsError(f"A report already exists at {destination}.")
        updated_index = staged.parent / "report-index.md"
        updated_index.write_text(_report_index(index, destination), encoding="utf-8")
        staged.rename(destination)
        try:
            updated_index.replace(index)
        except OSError:
            destination.rename(staged)
            raise


def run(
    data,
    classical,
    neural,
    baselines,
    vacancy,
    output,
    *,
    partial,
    observed_baselines=None,
    publish=True,
):
    if output.exists():
        raise FileExistsError(f"A report already exists at {output}.")
    protocol = read_yaml(PROTOCOL_FILE)
    full = inventory(data, classical, neural)
    pending = {kind: len(full[kind]["pending"]) for kind in ("classical", "neural")}
    if any(pending.values()) and not partial:
        raise ValueError(
            f"Scheduled development comparisons remain incomplete: {pending}."
        )
    if not partial and observed_baselines is None:
        raise ValueError("The full report requires the observed-outcome baselines.")
    baseline_sources = {"potential": baselines}
    if observed_baselines is not None:
        baseline_sources["observed"] = observed_baselines
    references = {
        origin: _read(source / "manifest.json")
        for origin, source in baseline_sources.items()
    }
    cost_time = _read(vacancy / "manifest.json")
    release_path = DEFAULT_RELEASE / "manifest.json"
    data_hash = full["stage_data_sha256"]
    stages = protocol["checkpoints"]
    targets = protocol["application_targets"]
    baseline_tasks = {
        f"{stage}/{target}/{family}"
        for stage, target, family in product(stages, targets, ("dummy", "linear"))
    }
    if (
        any(
            reference["stage_data_sha256"] != data_hash
            or reference["protocol_sha256"] != digest(PROTOCOL_FILE)
            or reference.get("label_origin", "potential") != origin
            or set(reference["results"]) != baseline_tasks
            for origin, reference in references.items()
        )
        or cost_time["stage_matrices_sha256"] != data_hash
        or cost_time["release_sha256"] != digest(release_path)
        or set(cost_time["results"]) != set(stages)
    ):
        raise ValueError(
            "Baseline and vacancy models must cover all tasks on the same development inputs."
        )
    release = _read(release_path)
    _release_inputs(release, FOLD)
    outcomes = vacancy_targets(FOLD, datetime.fromisoformat(release["operation_as_of"]))
    destination = output
    if not partial and publish:
        staging_root = LOCAL / "reports"
        staging_root.mkdir(parents=True, exist_ok=True)
        staging = Path(
            tempfile.mkdtemp(prefix=f"{output.name}.partial-", dir=staging_root)
        )
        output = staging / destination.name
        print(f"Rendering the complete comparison at {output}.", flush=True)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "inventory.json", full)
    rows = []
    for stage in stages:
        cohort = Cohort(data, stage)
        for origin, reference in references.items():
            rows.extend(
                _baselines(
                    stage,
                    reference,
                    cohort,
                    targets,
                    baseline_sources[origin],
                    output,
                    origin,
                )
            )
        rows.extend(
            _classical(
                stage,
                full["classical"]["completed"],
                cohort,
                targets,
                classical,
                output,
            )
        )
        rows.extend(
            _neural(stage, full["neural"]["completed"], cohort, targets, neural, output)
        )
        rows.extend(_vacancy(stage, cost_time, cohort, outcomes, vacancy, output))
        print(f"{stage}: aggregate development diagnostics rendered.", flush=True)
    with (output / "comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    comparison_links = _overview(output, rows, stages)
    if not any(
        name.startswith("potential-") and "multitask_ft_transformer" in name
        for name in full["neural"]["pending"]
    ):
        paired = paired_multitask(data, neural)
        write_json(output / "paired-stages.json", paired)
        comparison_links.append(
            "- Matched applications · [all paired metrics and coverage](paired-stages.json). The charts show 95% paired bootstrap intervals."
        )
        for target, metric, filename in paired_model_charts(output, paired):
            comparison_links.append(
                f"  - [{target} · {metric.replace('_', ' ')}]({filename})"
            )
    if not partial:
        render_efficiency(
            data,
            neural,
            baselines,
            vacancy,
            output / "efficiency",
            stages,
            require_all=True,
        )
        comparison_links.append(
            "- Vacancy efficiency · [component forecasts, historical coverage and metrics](efficiency/metrics.json)"
        )
        for stage in stages:
            comparison_links.append(
                f"  - {stage} · [potential quality](efficiency/{stage}-potential.svg) · [observed quality](efficiency/{stage}-observed.svg)"
            )
    _index(output, rows, pending, comparison_links, release["dataset_version"])
    write_json(
        output / "manifest.json",
        {
            "stage_data_sha256": data_hash,
            "validation_fold": FOLD,
            "pending": pending,
            "files": {
                path.relative_to(output).as_posix(): digest(path)
                for path in sorted(output.rglob("*"))
                if path.is_file()
            },
        },
    )
    if not partial and publish:
        _publish_report(output, destination, REPORTS / "index.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    for name, default in (
        ("data", "stage-data-v1"),
        ("classical", "classical-v1"),
        ("neural", "neural-v1"),
        ("baselines", "full-baselines-v1"),
        ("vacancy", "vacancy-models-v1"),
    ):
        parser.add_argument(f"--{name}", type=Path, default=LOCAL / default)
    parser.add_argument(
        "--partial", action="store_true", help="Write an interim local report."
    )
    parser.add_argument("--output", type=Path, help="Write directly to a new D3 path.")
    parser.add_argument(
        "--observed-baselines", type=Path, default=LOCAL / "observed-baselines-v1"
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        raise SystemExit("Run IDs require lowercase letters, digits and hyphens.")
    inputs = [
        getattr(args, field).resolve()
        for field in ("data", "classical", "neural", "baselines", "vacancy")
    ]
    observed_baselines = args.observed_baselines.resolve()
    if any(not path.is_relative_to(LOCAL) for path in (*inputs, observed_baselines)):
        raise SystemExit("Use project-local D3 training inputs.")
    parent = LOCAL / "reports" if args.partial else REPORTS / "models" / "training"
    output = args.output.resolve() if args.output else parent.resolve() / args.run_id
    if not output.is_relative_to(LOCAL if args.output else ROOT):
        raise SystemExit("Report output must stay inside the project.")
    run(
        *inputs,
        output,
        partial=args.partial,
        publish=args.output is None,
        observed_baselines=(
            None
            if args.partial and not observed_baselines.exists()
            else observed_baselines
        ),
    )


if __name__ == "__main__":
    main()
