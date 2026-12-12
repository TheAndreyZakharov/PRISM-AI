"""Execute one aggregate-only evidence notebook per profiled source."""

import argparse
import json
import os
import re
from pathlib import Path

import nbformat
from nbclient import NotebookClient

from ml.data_generation.source_inventory import ROOT


def notebook_for(manifest_file: Path) -> nbformat.NotebookNode:
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    book = nbformat.v4
    manifest_path = manifest_file.relative_to(ROOT).as_posix()
    title = f"# {manifest['title']}\n\nRun **{manifest['run_id']}**, dated {manifest['created_on']}."
    scope = (
        f"{manifest['purpose']}\n\n"
        f"Fields and folds are locked in `{manifest['profile_policy']}`. "
        "This notebook reads only generated aggregate artifacts from the versioned source profile. "
        "It does not open the raw dataset."
    )
    setup = f"""import json
import os
import sys
from pathlib import Path

from IPython.display import Markdown, display

root = Path(os.environ["PRISM_ROOT"])
assert Path(sys.executable) == root / ".venv/bin/python"
manifest_path = root / {json.dumps(manifest_path)}
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
print(manifest["source_id"], manifest["run_id"], "kernel", sys.version.split()[0])"""
    provenance = """lines = ["| Version | Bytes | Rows inventoried |", "|---|---:|---:|"]
for artifact in manifest["artifacts"]:
    lines.append(
        f"| {artifact['version']} | {artifact['bytes']:,} | {artifact['rows']:,} |"
    )
display(Markdown("\\n".join(lines)))
print("Fields policy", manifest["policy_sha256"])"""
    aggregate = """lines = [
    "| Table | Train rows | Fields | Duplicate complete rows | Diagnostic |",
    "|---|---:|---:|---:|---|",
]
for table in manifest["tables"]:
    profile = json.loads((root / table["profile"]).read_text(encoding="utf-8"))
    lines.append(
        f"| {table['id']} | {profile['rows']:,} | {len(profile['fields'])} | "
        f"{profile['duplicate_rows']:,} | {table['diagnostic_status']} |"
    )
if not manifest["tables"]:
    lines.append("| Reference snapshot | — | — | — | no learned parameters |")
display(Markdown("\\n".join(lines)))"""
    metrics = """for table in manifest["tables"]:
    if not table["diagnostic"]:
        continue
    result = json.loads((root / table["diagnostic"]).read_text(encoding="utf-8"))
    if result["status"] != "completed":
        print(table["id"], result["status"])
        continue
    print(table["id"], result["target"], result["counts"])
    for model, stages in result["models"].items():
        summary = stages["test"]
        scores = {
            key: round(summary[key], 5)
            for key in ("balanced_accuracy", "brier_sum_over_classes", "mae", "rmse")
            if key in summary
        }
        print(model, "held-out", scores)"""
    end = (
        "## Interpretation\n\n"
        f"{manifest['restriction']}\n\n"
        "These aggregates are candidates for the evidence review on B6. "
        "The report does not establish that an available column transfers to the synthetic cohort. "
        "Inspect the companion HTML and the field dictionary for the plots and accepted transformations."
    )
    return book.new_notebook(
        metadata={
            "kernelspec": {
                "display_name": "PRISM-AI (.venv)",
                "language": "python",
                "name": "prism-ai",
            }
        },
        cells=[
            book.new_markdown_cell(title),
            book.new_markdown_cell(scope),
            book.new_code_cell(setup),
            book.new_code_cell(provenance),
            book.new_code_cell(aggregate),
            book.new_code_cell(metrics),
            book.new_markdown_cell(end),
        ],
    )


def link(path: Path, label: str) -> str:
    return f"[{label}]({os.path.relpath(path, ROOT / 'reports')})"


def emit_index(run_id: str, profiles: list[tuple[Path, Path]]) -> None:
    index = ROOT / "reports/index.md"
    key = f"## B4 — {run_id}"
    body = [key, "", "Профили рассчитаны на обучающих выборках из манифеста B3.", ""]
    for manifest_path, notebook_path in profiles:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        interactive = link(
            manifest_path.with_name("source_profile.html"), "интерактивный отчёт"
        )
        notebook = (
            link(notebook_path, "ноутбук")
            if notebook_path.exists()
            else "ноутбук в работе"
        )
        metadata = link(manifest_path, "манифест")
        body.append(
            f"- **{manifest['source_id']}** · {interactive} · {notebook} · {metadata}"
        )
        for table in manifest["tables"]:
            chart = table["charts"][0]
            outputs = [
                link(ROOT / table["profile"], "профиль JSON"),
                link(ROOT / table["dictionary"], "словарь полей CSV"),
                link(ROOT / chart["png"], "PNG"),
                link(ROOT / chart["svg"], "SVG"),
            ]
            if table["diagnostic"]:
                outputs.append(link(ROOT / table["diagnostic"], "метрики моделей"))
            body.append(f"  - {table['id']} · " + " · ".join(outputs))
    evidence = ROOT / "reports/source-evidence" / run_id / "source_evidence.csv"
    if evidence.exists():
        body.extend(["", link(evidence, "Сводная таблица наблюдений для B6")])
    old = (
        index.read_text(encoding="utf-8")
        if index.exists()
        else "# Индекс отчётов PRISM-AI\n"
    )
    replacement = "\n".join(body) + "\n"
    if key in old.splitlines():
        head, tail = old.split(key + "\n", 1)
        next_section = re.search(r"^## ", tail, flags=re.MULTILINE)
        following = tail[next_section.start() :] if next_section else ""
        updated = head + replacement + ("\n" + following if following else "")
    else:
        updated = old.rstrip() + "\n\n" + replacement
    index.write_text(updated, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        raise SystemExit("Invalid run ID.")
    reports = ROOT / (".local/b4-smoke" if args.local else "reports")
    notebooks = ROOT / (".local/b4-smoke/notebooks" if args.local else "notebooks")
    files = sorted((reports / "datasets").glob(f"*/{args.run_id}/manifest.json"))
    if not files:
        raise SystemExit(f"No completed profiles for {args.run_id}.")
    paths = []
    for manifest in files:
        source_id = manifest.parent.parent.name
        folder = notebooks / "datasets" / source_id
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / f"{args.run_id}.ipynb"
        if destination.exists():
            existing = nbformat.read(destination, as_version=4)
            code_cells = [cell for cell in existing.cells if cell.cell_type == "code"]
            if not code_cells or any(
                cell.execution_count is None for cell in code_cells
            ):
                raise ValueError(f"Incomplete existing notebook: {destination}")
        else:
            print(f"Executing {source_id} notebook", flush=True)
            client = NotebookClient(
                notebook_for(manifest),
                timeout=90,
                resources={"metadata": {"path": str(ROOT)}},
            )
            executed = client.execute()
            with destination.open("x", encoding="utf-8") as stream:
                nbformat.write(executed, stream)
        paths.append((manifest, destination))
    if not args.local:
        emit_index(args.run_id, paths)
    print(f"Verified {len(paths)} executed source notebooks.", flush=True)


if __name__ == "__main__":
    main()
