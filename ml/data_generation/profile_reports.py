"""Run versioned B4 profiles from the locked inventory and source folds."""

import argparse
import csv
import html
import importlib.metadata
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from plotly.offline import get_plotlyjs

from ml.data_generation.profile_charts import plot_diagnostics, plot_profile, write_json
from ml.data_generation.profile_inputs import (
    ROOT,
    SPLIT_RELEASE,
    iter_records,
    verified_inputs,
)
from ml.data_generation.profile_notebooks import emit_index
from ml.data_generation.profile_statistics import (
    ProfileFrame,
    aggregate_profile,
    prepare,
)
from ml.data_generation.source_catalog import load_source_catalog
from ml.data_generation.source_diagnostics import run_diagnostics, token_shape_frame
from ml.data_generation.source_inventory import INVENTORY, sha256_file

POLICY = ROOT / "data/sources/profile_policy.yml"
REPORTS = ROOT / "reports"
PACKAGES = (
    "numpy",
    "pandas",
    "scipy",
    "scikit-learn",
    "catboost",
    "matplotlib",
    "seaborn",
    "plotly",
    "ipykernel",
    "nbconvert",
    "openpyxl",
)
VERSIONED_CODE = (
    "profile_reports.py",
    "profile_notebooks.py",
    "profile_charts.py",
    "profile_statistics.py",
    "profile_inputs.py",
    "source_diagnostics.py",
    "source_splits.py",
)


def date_for_report() -> str:
    # The client timezone is also the project timezone.
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()


def digest(path: Path) -> str:
    return "sha256:" + sha256_file(path)


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def fold_frame(
    entry: dict[str, Any],
    inventory: list[Any],
    policy: dict[str, Any],
    fold: str = "train",
    *,
    temporal: bool = False,
) -> ProfileFrame:
    frame = pd.DataFrame.from_records(
        iter_records(ROOT, entry, inventory, fold, temporal=temporal)
    )
    expected = entry["temporal"]["counts"][fold] if temporal else entry["counts"][fold]
    if len(frame) != expected:
        raise ValueError(f"Fold row count mismatch: {entry['id']} ({fold}).")
    return prepare(frame, policy)


def validate_diagnostic_fields(frame: ProfileFrame, policy: dict[str, Any]) -> None:
    blocked = {
        name
        for role in ("id", "protected/audit", "unknown", "target")
        for name in policy["roles"].get(role, [])
    }
    accepted = set(frame.features()) - blocked - {f"{name}__words" for name in blocked}
    features = set(policy["diagnostic"]["features"])
    if not features or features - accepted:
        raise ValueError(
            f"Forbidden or unconfigured diagnostic fields: {sorted(features - accepted)}"
        )


def local_profiles(
    entry: dict[str, Any],
    inventory: list[Any],
    rules: dict[str, Any],
    minimum: int,
    table_dir: Path,
    source_title: str,
    seed: int,
    run_id: str,
    output_root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    policy = rules[entry["id"]]
    train = fold_frame(entry, inventory, policy)
    payload = aggregate_profile(train, policy, minimum)
    write_json(table_dir / "profile.json", payload)
    pd.DataFrame(payload["fields"]).to_csv(
        table_dir / "field_dictionary.csv", index=False
    )
    pd.DataFrame(payload["associations"]).to_csv(
        table_dir / "associations.csv", index=False
    )
    pd.DataFrame(payload["conditional"]).drop(columns=["bins"], errors="ignore").to_csv(
        table_dir / "conditional_summary.csv", index=False
    )
    title = f"{source_title} · {entry['id']} · {entry['inputs'][0]['version'][:16]} · train n={payload['rows']:,}"
    charts = plot_profile(table_dir, title, payload)
    paths = [dict(chart, path=table_dir) for chart in charts]

    diagnostic = None
    diagnostic_path = None
    if "diagnostic" in policy:
        task = policy["diagnostic"]
        diagnostic_train = (
            token_shape_frame(train, task) if "token_columns" in task else train
        )
        validate_diagnostic_fields(diagnostic_train, policy)
        temporal = (
            (
                fold_frame(entry, inventory, policy, temporal=True),
                fold_frame(entry, inventory, policy, "validation", temporal=True),
            )
            if (entry.get("temporal") or {}).get("status") == "ready"
            else None
        )
        diagnostic = run_diagnostics(
            train,
            fold_frame(entry, inventory, policy, "validation_select"),
            fold_frame(entry, inventory, policy, "validation_calibration"),
            fold_frame(entry, inventory, policy, "test"),
            policy["diagnostic"],
            seed,
            temporal,
        )
        location = (
            output_root / "models" / "source-diagnostic" / f"{run_id}-{entry['id']}"
        )
        location.mkdir(parents=True)
        write_json(location / "evaluation.json", diagnostic)
        diagnostic_path = relative(location / "evaluation.json")
        if diagnostic["status"] == "completed":
            plots = plot_diagnostics(
                location,
                f"{source_title} · {entry['id']} · {run_id} · test n={diagnostic['counts']['test']:,}",
                diagnostic,
            )
            paths.extend(dict(chart, path=location) for chart in plots)

    table = {
        "id": entry["id"],
        "train_rows": payload["rows"],
        "duplicate_rows": payload["duplicate_rows"],
        "fields": len(payload["fields"]),
        "inputs": entry["inputs"],
        "split_manifest": relative(SPLIT_RELEASE),
        "split_sha256": entry["membership_sha256"],
        "profile": relative(table_dir / "profile.json"),
        "dictionary": relative(table_dir / "field_dictionary.csv"),
        "associations": relative(table_dir / "associations.csv"),
        "diagnostic": diagnostic_path,
        "diagnostic_status": diagnostic["status"]
        if diagnostic
        else "no_supervised_table_target",
        "design_limitations": [
            entry["limitation"],
            policy.get("limitation")
            or (policy.get("diagnostic") or {}).get("limitation"),
        ],
        "charts": [
            {
                "kind": item["name"],
                "png": relative(item["path"] / f"{item['name']}.png"),
                "svg": relative(item["path"] / f"{item['name']}.svg"),
                "data": relative(item["path"] / f"{item['name']}.json"),
            }
            for item in paths
        ],
    }
    return table, paths


def make_page(
    directory: Path, manifest: dict[str, Any], charts: list[dict[str, Any]]
) -> None:
    def safe(value: Any) -> str:
        return html.escape(str(value), quote=True)

    navigation = []
    for table in manifest["tables"]:
        links = []
        for label, key in [
            ("Profile JSON", "profile"),
            ("Fields CSV", "dictionary"),
            ("Associations CSV", "associations"),
            ("Diagnostic evaluation", "diagnostic"),
        ]:
            if path := table[key]:
                href = safe(os.path.relpath(ROOT / path, directory))
                links.append(f'<a href="{href}">{label}</a>')
        items = "".join(
            f"<li>{safe(lim)}</li>" for lim in table["design_limitations"] if lim
        )
        navigation.append(
            f"<section><h2>{safe(table['id'])}</h2><p>{table['train_rows']:,} training rows · "
            f"{table['fields']} fields · {table['duplicate_rows']:,} repeated complete rows.</p>"
            f"<p>{' · '.join(links)}</p><ul>{items}</ul></section>"
        )
    figures = []
    for number, plot in enumerate(charts, start=1):
        path = plot["path"]
        name = plot["name"]
        rel = safe(os.path.relpath(path, directory))
        links = " · ".join(
            f'<a href="{rel}/{safe(name)}.{ext}">{ext.upper()}</a>'
            for ext in ("png", "svg", "json")
        )
        figure = plot["figure"].to_html(
            full_html=False,
            include_plotlyjs=False,
            div_id=f"chart-{number}",
            config={"displaylogo": False, "responsive": True},
        )
        figures.append(
            f'<section><div class="chart">{figure}</div><p class="formats">{links}</p></section>'
        )
    banner = (
        "<p>Published reference only. Its values are not fitted to row-level source records.</p>"
        if not manifest["tables"]
        else ""
    )
    style = """
    :root{color:#223146;background:#f3f5f8;font:16px system-ui,sans-serif;line-height:1.55}
    body{max-width:1360px;margin:0 auto;padding:32px}header,section{background:#fff;border:1px solid #dee4ec;
    border-radius:14px;padding:22px;margin-bottom:20px}header{border-top:5px solid #945335}
    h1,h2{margin:0 0 8px}a{color:#7c452c}li{margin:3px 0}.formats{font-size:.9rem}
    .chart{min-width:0}summary{cursor:pointer}
    """
    plotly = f"<script>{get_plotlyjs()}</script>" if charts else ""
    html_file = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        f'content="width=device-width, initial-scale=1"><title>{safe(manifest["source_id"])}</title>'
        f"<style>{style}</style>{plotly}</head><body>"
        f"<header><h1>{safe(manifest['title'])}</h1><p>{safe(manifest['source_id'])} · {safe(manifest['run_id'])} · "
        f"{safe(manifest['created_on'])}</p><p>{safe(manifest['purpose'])}</p><p>{safe(manifest['restriction'])}</p>"
        f'<p><a href="manifest.json">Manifest and versions</a></p>{banner}</header>'
        f"{''.join(navigation)}{''.join(figures)}</body></html>"
    )
    cleaned = re.sub(r"[ \t]+$", "", html_file, flags=re.MULTILINE)
    (directory / "source_profile.html").write_text(cleaned + "\n", encoding="utf-8")


def summary_evidence(path: Path, tables: list[dict[str, Any]], run_id: str) -> None:
    columns = [
        "source_id",
        "run_id",
        "table",
        "field",
        "statistic",
        "conditioning",
        "value",
        "n",
        "ci_low",
        "ci_high",
        "generator_status",
        "limitation",
    ]
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for manifest in tables:
            for table in manifest["tables"]:
                payload = json.loads(
                    (ROOT / table["profile"]).read_text(encoding="utf-8")
                )
                base = {
                    "source_id": manifest["source_id"],
                    "run_id": run_id,
                    "table": table["id"],
                    "generator_status": "review_in_b6",
                    "limitation": manifest["restriction"],
                }
                for field, groups in payload["categories"].items():
                    for stats in groups:
                        writer.writerow(
                            dict(
                                base,
                                field=field,
                                statistic=f"frequency · {stats['level']}",
                                value=stats["share"],
                                n=stats["n"],
                                ci_low=stats["interval"][0],
                                ci_high=stats["interval"][1],
                            )
                        )
                for field, stats in payload["numeric"].items():
                    if stats["count"]:
                        low, high = stats["median_interval_95"] or (None, None)
                        writer.writerow(
                            dict(
                                base,
                                field=field,
                                statistic="train_median",
                                value=stats["percentiles"]["50"],
                                n=stats["count"],
                                ci_low=low,
                                ci_high=high,
                            )
                        )
                for stats in payload["conditional"]:
                    if stats["type"] == "label_rate":
                        value, n, (low, high) = (
                            stats["rate"],
                            stats["n"],
                            stats["interval"],
                        )
                        name = f"conditional_frequency · {stats['target']}={stats['label']}"
                    else:
                        summary = stats["summary"]
                        value, n = summary["percentiles"]["50"], summary["count"]
                        low, high = summary["median_interval_95"] or (None, None)
                        name = f"conditional_median · {stats['target']}"
                    writer.writerow(
                        dict(
                            base,
                            field=stats["field"],
                            statistic=name,
                            conditioning=stats["group"],
                            value=value,
                            n=n,
                            ci_low=low,
                            ci_high=high,
                        )
                    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source", action="append")
    parser.add_argument("--created-on", type=date.fromisoformat)
    parser.add_argument(
        "--local", action="store_true", help="Write acceptance runs to .local."
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        raise SystemExit("Invalid run ID.")
    output_root = ROOT / ".local/b4-smoke" if args.local else REPORTS
    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    release, inventory = verified_inputs()
    by_source = defaultdict(list)
    for entry in release["tables"]:
        by_source[entry["source_id"]].append(entry)
    inventory_raw = json.loads(INVENTORY.read_text(encoding="utf-8"))
    entries = load_source_catalog().sources
    acquired = {record["source_id"] for record in inventory_raw["artifacts"]}
    requested = set(args.source or acquired)
    if requested - acquired:
        raise SystemExit(f"No verified artifacts: {sorted(requested - acquired)}")
    items = [entry for entry in entries if entry.id in requested]
    generated = []
    for source in items:
        directory = output_root / "datasets" / source.id / args.run_id
        directory.mkdir(parents=True)
        print(f"Profiling {source.id}", flush=True)
        tables, charts = [], []
        for entry in by_source[source.id]:
            print(f"  {entry['id']}", flush=True)
            table_dir = directory / entry["id"]
            table_dir.mkdir()
            table, figures = local_profiles(
                entry,
                inventory,
                policy["tables"],
                policy["min_group_size"],
                table_dir,
                source.id,
                policy["seed"],
                args.run_id,
                output_root,
            )
            tables.append(table)
            charts.extend(figures)
        manifest = {
            "source_id": source.id,
            "title": source.title,
            "run_id": args.run_id,
            "created_on": args.created_on.isoformat()
            if args.created_on
            else date_for_report(),
            "purpose": source.purpose,
            "restriction": source.restrictions,
            "source_terms": source.terms,
            "artifacts": [
                dict(
                    {
                        key: item[key]
                        for key in (
                            "url",
                            "file",
                            "sha256",
                            "version",
                            "obtained_on",
                            "bytes",
                        )
                    },
                    rows=sum(t["rows"] for t in item["tables"]),
                )
                for item in inventory_raw["artifacts"]
                if item["source_id"] == source.id
            ],
            "profile_policy": relative(POLICY),
            "policy_sha256": digest(POLICY),
            "toolchain": {name: importlib.metadata.version(name) for name in PACKAGES},
            "python_version": sys.version.split()[0],
            "code_sha256": {
                name: digest(Path(__file__).with_name(name)) for name in VERSIONED_CODE
            },
            "command": f"./.venv/bin/python -m ml profile --run-id {args.run_id} --source {source.id}"
            + (" --local" if args.local else ""),
            "tables": tables,
            "reference_only": not tables,
        }
        make_page(directory, manifest, charts)
        write_json(directory / "manifest.json", manifest)
        generated.append(manifest)
    evidence_folder = output_root / "source-evidence" / args.run_id
    evidence_folder.mkdir(parents=True, exist_ok=True)
    name = (
        "source_evidence.csv"
        if not args.source
        else f"source_evidence_{'-'.join(sorted(requested))}.csv"
    )
    summary_evidence(evidence_folder / name, generated, args.run_id)
    if not args.local:
        emit_index(
            args.run_id,
            [
                (
                    manifest,
                    ROOT
                    / "notebooks"
                    / "datasets"
                    / manifest.parent.parent.name
                    / f"{args.run_id}.ipynb",
                )
                for manifest in sorted(
                    (REPORTS / "datasets").glob(f"*/{args.run_id}/manifest.json")
                )
            ],
        )
    print(
        f"Created {len(generated)} reports. Evidence: {relative(evidence_folder / name)}",
        flush=True,
    )


if __name__ == "__main__":
    main()
