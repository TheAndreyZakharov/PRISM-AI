"""Build the reviewed parameter register from frozen source profiles and design choices."""

import argparse
import csv
import importlib.metadata
import io
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from ml.data_generation.engineering_profiles import ROOT, read_yaml
from ml.data_generation.generator_source_review import collect_measurements
from ml.data_generation.source_catalog import load_source_catalog
from ml.data_generation.source_inventory import INVENTORY, sha256_file

POLICY = ROOT / "data/config/generator_evidence.yml"
REPORT = ROOT / "reports/source-evidence/b6-v1"
FIELDS = (
    "parameter",
    "kind",
    "unit",
    "population",
    "scenario_setting",
    "observed_statistic",
    "observed_value",
    "n",
    "ci_low",
    "ci_high",
    "references",
    "rationale",
    "limitation",
)
KINDS = {"plan", "scenario", "market_scope", "profile_shape"}


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
        + "\n",
        encoding="utf-8",
    )


def digest(path: Path) -> str:
    return "sha256:" + sha256_file(path)


def local_reference(reference: str) -> Path:
    name, _, heading = reference.partition("#")
    path = ROOT / name
    if not path.resolve().is_relative_to(ROOT) or not path.is_file():
        raise ValueError(f"Missing or external evidence path: {reference}.")
    if heading:
        headers = [
            line.lstrip("# ")
            for line in path.read_text(encoding="utf-8").splitlines()
            if re.match(r"^#+ ", line)
        ]
        if not any(
            re.sub(r"[^\w \-]", "", title.casefold()).replace(" ", "-") == heading
            for title in headers
        ):
            raise ValueError(f"Missing evidence heading: {reference}.")
    return path


def load_evidence() -> dict[str, Any]:
    policy = read_yaml(POLICY)
    keys = Counter(
        key for values in policy["parameter_groups"].values() for key in values
    )
    parameters = policy["parameters"]
    if set(keys) != set(parameters) or any(times != 1 for times in keys.values()):
        raise ValueError(
            "Parameter groups must cover the entire register exactly once."
        )
    for name, entry in parameters.items():
        if entry["kind"] not in KINDS or not all(
            entry[k] for k in ("unit", "population", "setting", "basis", "rationale")
        ):
            raise ValueError(f"Missing evidence metadata for {name}.")
        if (entry["kind"] == "profile_shape") != ("measurement" in entry):
            raise ValueError(f"Incompatible measurement and evidence type for {name}.")
        for path in entry["basis"]:
            local_reference(path)
    if set(policy["source_decisions"]) != {
        source.id for source in load_source_catalog().sources
    }:
        raise ValueError("Every inventoried or considered source needs a disposition.")
    local_reference(policy["source_observations"])
    local_reference(policy["source_release"])
    return policy


def resolve_settings(
    policy: dict[str, Any], keys: list[str]
) -> dict[str, dict[str, Any]]:
    """Return declared settings to a downstream generator configuration."""
    entries = policy["parameters"]
    if missing := set(keys) - entries.keys():
        raise ValueError(f"Unregistered generator inputs: {sorted(missing)}.")
    return {key: entries[key]["setting"] for key in keys}


def rows(policy, measurements):
    for name, entry in policy["parameters"].items():
        row = {
            "parameter": name,
            "kind": entry["kind"],
            "unit": entry["unit"],
            "population": entry["population"],
            "scenario_setting": encode(entry["setting"]),
            "references": encode(entry["basis"]),
            "rationale": entry["rationale"],
            "limitation": entry.get("limitation", ""),
        }
        measurement = entry.get("measurement")
        if measurement == "experience_months":
            m = measurements[measurement]
            observed = {level: value["n"] for level, value in m["bands"].items()}
            observed["outside_configured_bands"] = m["above_configured_bands"]
            profile = json.loads((ROOT / entry["basis"][0]).read_text(encoding="utf-8"))
            observed["source_median_years"] = profile["numeric"]["experience_years"][
                "percentiles"
            ]["50"]
            observed["source_median_interval_95_years"] = profile["numeric"][
                "experience_years"
            ]["median_interval_95"]
            row.update(
                observed_statistic="empirical counts by month and scenario band",
                observed_value=encode(observed),
                n=m["n"],
            )
        elif measurement == "hrmd_hire_to_join":
            measured = measurements[measurement]["stats"][
                entry["setting"]["source_field"]
            ]
            lo, hi = measured["median_interval_95"]
            row.update(
                observed_statistic="median recorded hire to join",
                observed_value=measured["median"],
                n=measured["n"],
                ci_low=lo,
                ci_high=hi,
            )
        elif measurement:
            raise ValueError(f"Unknown generator measurement: {measurement}.")
        yield row


def external_rows(measurements):
    ashby = measurements["ashby_first_fill"]
    for group in ("by_seniority_days", "by_role_type_days"):
        for cohort, value in sorted(ashby[group].items()):
            yield {
                "parameter": f"reference.ashby.{cohort}",
                "kind": "external_comparison",
                "unit": "calendar days",
                "population": f"Ashby {cohort} vacancies",
                "observed_statistic": ashby["published_metric"],
                "observed_value": value,
                "references": encode(
                    [
                        ashby["url"],
                        "reports/datasets/ashby-recops-2026/b4-v4/manifest.json",
                    ]
                ),
                "rationale": "Published median retained as its own benchmark.",
                "limitation": "The local event is effective offer acceptance. No sample size or interval is supplied for these chart medians.",
            }
    workbook = measurements["hrmd_hire_to_join"]
    for metric, unit in [
        ("source_posting_to_hire_days", "calendar days"),
        ("Recruitment Cost", "unconfirmed source currency"),
    ]:
        data = workbook["stats"][metric]
        yield {
            "parameter": f"reference.hrmd.{metric.lower().replace(' ', '_')}",
            "kind": "external_comparison",
            "unit": unit,
            "population": "HRMD successful train records",
            "observed_statistic": "median",
            "observed_value": data["median"],
            "n": data["n"],
            "ci_low": data["median_interval_95"][0],
            "ci_high": data["median_interval_95"][1],
            "references": encode(
                ["reports/datasets/hrmd-recruitment/b4-v4/hrmd/profile.json"]
            ),
            "rationale": "Keep observed timing and cost as scope-specific checks.",
            "limitation": workbook["restriction"],
        }


def csv_text(fields, records) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return stream.getvalue()


def source_rows(policy):
    for source in load_source_catalog().sources:
        entry = policy["source_decisions"][source.id]
        profile = ROOT / "reports/datasets" / source.id / "b4-v4/manifest.json"
        if source.id == "engineering-market-b5":
            profile = ROOT / "reports/datasets/engineering-market-b5/v1/summary.json"
        yield {
            "source_id": source.id,
            "version": source.version,
            "status": source.access_status,
            "url": str(source.url),
            "review": entry["use"],
            "scope": entry["scope"],
            "profile": profile.relative_to(ROOT).as_posix()
            if profile.is_file()
            else "",
        }


def report_files(policy, measurements) -> dict[str, str]:
    source_evidence = csv_text(
        FIELDS, (*rows(policy, measurements), *external_rows(measurements))
    )
    source_review = csv_text(
        ("source_id", "version", "status", "url", "review", "scope", "profile"),
        source_rows(policy),
    )
    return {"source_evidence.csv": source_evidence, "source_uses.csv": source_review}


def input_digests(policy):
    referenced = {
        local_reference(ref)
        for entry in policy["parameters"].values()
        for ref in entry["basis"]
        if not ref.startswith("docs/")
    }
    referenced |= {
        ROOT / source["profile"] for source in source_rows(policy) if source["profile"]
    }
    referenced |= {
        local_reference(policy[key])
        for key in ("source_observations", "source_release")
    }
    referenced |= {
        POLICY,
        INVENTORY,
        ROOT / "data/sources/registry.yml",
        Path(__file__),
        Path(__file__).with_name("generator_source_review.py"),
    }
    return {
        path.relative_to(ROOT).as_posix(): digest(path) for path in sorted(referenced)
    }


def summary_text(policy, measurements, output):
    workbook = measurements["hrmd_hire_to_join"]["counts"]
    x = measurements["experience_months"]
    counts = ", ".join(f"{key} n={data['n']:,}" for key, data in x["bands"].items())
    config_link = os.path.relpath(POLICY, output)
    lines = [
        "# Основания для параметров генератора v1",
        "",
        f"Проверено {len(policy['parameters'])} групп входных настроек и {len(policy['source_decisions'])} источников. "
        "В каждом параметре зафиксированы область применения, единица, основание и смысл допущения.",
        "",
        f"[Политика]({config_link}) · [Сводка параметров](source_evidence.csv) · [Решения по источникам](source_uses.csv) · "
        "[Измерения и калибровка](measurements.json) · [Манифест](manifest.json)",
        "",
        "- Опыт берёт форму распределения по месяцам из обучающей части screening-200k. "
        f"Поддержка по используемым диапазонам {counts}. Для {x['above_configured_bands']} значений выше верхней границы сохраняется отдельный счётчик.",
        f"- Во всех {workbook['rows']} строках HRMD наблюдаются принятый оффер и даты найма и выхода. "
        "Распределение задержки между двумя датами используется как форма для синтетического интервала, масштаб которого задаёт сценарий.",
        "- Сроки из отчёта Ashby приведены с исходной конечной точкой. В PRISM-AI срок рассчитывается до вступившего в силу принятия оффера.",
        "- Двоичные задачи проверены внутри источников. Для разных объёмов независимой калибровки применены isotonic и Platt. Их вероятности остаются диагностическими.",
        "- Доли ролей, этапы воронки, затраты в рублях и оконные исходы после найма помечены как проектные допущения. Во время генерации эти значения связываются с операционными определениями и контролями выпуска.",
        "",
    ]
    return "\n".join(lines)


def build_report(policy, output):
    threshold = policy["parameters"]["experiment.calibration"]["setting"][
        "isotonic_min_per_class"
    ]
    measurements = collect_measurements(threshold)
    output.mkdir(parents=True)
    for name, content in report_files(policy, measurements).items():
        (output / name).write_text(content, encoding="utf-8")
    write_json(output / "measurements.json", measurements)
    (output / "summary.md").write_text(
        summary_text(policy, measurements, output), encoding="utf-8"
    )
    manifest = {
        "release": policy["release"],
        "reviewed_on": policy["reviewed_on"],
        "parameters": len(policy["parameters"]),
        "sources": len(policy["source_decisions"]),
        "inputs": input_digests(policy),
        "python": sys.version.split()[0],
        "toolchain": {
            name: importlib.metadata.version(name)
            for name in ("numpy", "scikit-learn", "PyYAML", "openpyxl")
        },
        "files": {path.name: digest(path) for path in sorted(output.iterdir())},
        "command": "./.venv/bin/python -m ml generator-evidence",
    }
    write_json(output / "manifest.json", manifest)


def verify_report(policy, output):
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest["inputs"] != input_digests(policy)
        or manifest["release"] != policy["release"]
    ):
        raise ValueError("Evidence inputs or release have changed.")
    if manifest["parameters"] != len(policy["parameters"]) or manifest[
        "sources"
    ] != len(policy["source_decisions"]):
        raise ValueError("Evidence coverage differs from the reviewed policy.")
    if {path.name for path in output.iterdir()} != set(manifest["files"]) | {
        "manifest.json"
    }:
        raise ValueError("Unexpected files in the evidence release.")
    for name, fingerprint in manifest["files"].items():
        if digest(output / name) != fingerprint:
            raise ValueError(f"Unexpected change to evidence file {name}.")
    measurements = json.loads(
        (output / "measurements.json").read_text(encoding="utf-8")
    )
    for name, expected in report_files(policy, measurements).items():
        if expected != (output / name).read_text(encoding="utf-8"):
            raise ValueError(f"Inconsistent source review: {name}.")
    print(
        f"Verified {manifest['parameters']} generator parameter entries and {manifest['sources']} reviewed sources."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=REPORT)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output == ROOT:
        raise SystemExit("The evidence directory must stay inside the repository.")
    policy = load_evidence()
    if not args.check:
        if output.exists():
            raise SystemExit(
                "Evidence release already exists. Use --check or choose a new output path."
            )
        build_report(policy, output)
    verify_report(policy, output)


if __name__ == "__main__":
    main()
