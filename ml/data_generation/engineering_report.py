"""Publish an aggregate report and executed notebook for corpus release v1."""

import csv
import html
import os
import re
from collections import Counter
from typing import Any

import nbformat
from nbclient import NotebookClient
from plotly.offline import get_plotlyjs

from ml.data_generation.engineering_corpus import (
    DEFAULT_OUTPUT,
    corpus_specs,
    file_digest,
    verify_release,
)
from ml.data_generation.engineering_profiles import (
    CARD_CONFIG,
    ROOT,
    load_role_profiles,
    read_yaml,
)
from ml.data_generation.profile_charts import bars, panels, write_json

REPORT = ROOT / "reports/datasets/engineering-market-b5/v1"
NOTEBOOK = ROOT / "notebooks/datasets/engineering-market-b5/v1.ipynb"


def save_summary(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    counts = Counter(
        (
            row["family"],
            row["level"],
            row["partition"],
            row["evidence_class"],
            row["format"],
        )
        for row in rows
    )
    table = [(*key, count) for key, count in sorted(counts.items())]
    with (REPORT / "coverage.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            ["family", "level", "partition", "evidence", "format", "documents"]
        )
        writer.writerows(table)
    return table


def render_page(summary: dict[str, Any], data: list[tuple[Any, ...]]) -> None:
    families = sorted({family for family, *_ in data})
    counts = {
        family: {
            split: sum(n for f, _, s, _, _, n in data if f == family and s == split)
            for split in ("development", "holdout")
        }
        for family in families
    }
    chart = panels(
        REPORT,
        "partition_coverage",
        "engineering-market-b5 · v1 · annotated documents by family",
        counts,
        bars,
    )
    figure = chart["figure"].to_html(
        full_html=False, include_plotlyjs=False, div_id="corpus-chart"
    )
    cells = "".join(
        f"<li>{html.escape(key)} · {value}</li>"
        for key, value in summary["by_format"].items()
    )
    link = os.path.relpath(DEFAULT_OUTPUT / "manifest.json", REPORT)
    vocab = os.path.relpath(ROOT / "data/config/engineering_skills.yml", REPORT)
    page = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PRISM-AI · Отраслевой корпус v1</title>
<style>
body{{font:16px/1.55 system-ui,sans-serif;background:#f3f5f8;color:#223146;margin:0}}
main{{max-width:1200px;margin:auto;padding:32px}}
section,header{{background:#fff;border-radius:14px;padding:22px;margin-bottom:20px;border:1px solid #dee4ec}}
header{{border-top:5px solid #945335}}a{{color:#7c452c}}h1,h2{{margin:0 0 7px}}
</style><script>{get_plotlyjs()}</script></head>
<body><main><header><h1>Отраслевой корпус PRISM-AI</h1>
<p>Выпуск v1 · {summary["documents"]} синтетических резюме, 36 профилей, 6 семейств ролей.</p>
<p><a href="{link}">Манифест корпуса</a> · <a href="{vocab}">Словарь</a> · <a href="coverage.csv">Покрытие CSV</a></p></header>
<section><h2>Форматы</h2><ul>{cells}</ul></section>
<section><h2>Разбиение по ролевым семействам</h2>{figure}
<p><a href="partition_coverage.png">PNG 300 dpi</a> · <a href="partition_coverage.svg">SVG</a> · <a href="partition_coverage.json">Данные графика</a></p></section>
<section><h2>Ручная разметка</h2>
<p>На каждом профиле представлены точное подтверждение, допустимая переформулировка, отрицание,
неподтверждённый навык и похожее слово в другом действии. Разметка описывает проверку обязательного навыка.</p>
<p>Опрессовка водой подтверждает гидравлическое испытание, если названа готовая система.
Обжим пресс-фитинга относится к соединению труб. «ВК» раскрывается по контексту.
Подбор насоса, его монтаж и продажа проверяются раздельно.</p></section>
<section><h2>Область применения</h2>
<p>Источники описывают рыночные аналоги. Подтверждено направление деятельности ООО «Термоцентр».
Критерии отбора самой организации остаются неизвестны.</p>
<p>Результаты выпуска подтверждают состав и границы проверочного набора.
Оценка будущих парсера и модели выполняется отдельно на holdout.</p></section>
</main></body></html>
"""
    (REPORT / "source_profile.html").write_text(
        re.sub(r"[ \t]+$", "", page, flags=re.MULTILINE), encoding="utf-8"
    )


def run_notebook() -> None:
    book = nbformat.v4
    notebook = book.new_notebook(
        metadata={
            "kernelspec": {
                "display_name": "PRISM-AI (.venv)",
                "language": "python",
                "name": "prism-ai",
            }
        },
        cells=[
            book.new_markdown_cell(
                "# Engineering resume corpus v1\n\n"
                "Verify the frozen sample, partition coverage and source scope. "
                "The input paths and their hashes appear in the corpus manifest."
            ),
            book.new_code_cell(
                "import csv\nimport json\nimport os\nimport sys\nfrom collections import Counter\n"
                "from pathlib import Path\n\n"
                'root = Path(os.environ["PRISM_ROOT"])\n'
                'assert Path(sys.executable) == root / ".venv/bin/python"\n'
                'report = root / "reports/datasets/engineering-market-b5/v1"\n'
                'summary = json.loads((report / "summary.json").read_text(encoding="utf-8"))\n'
                "print(summary)"
            ),
            book.new_code_cell(
                "families = Counter()\n"
                'with (report / "coverage.csv").open(encoding="utf-8", newline="") as stream:\n'
                "    for row in csv.DictReader(stream):\n"
                '        families[(row["family"], row["partition"])] += int(row["documents"])\n'
                "assert len(families) == 12 and set(families.values()) == {30}\n"
                "for (family, partition), count in sorted(families.items()):\n"
                "    print(family, partition, count)"
            ),
            book.new_markdown_cell(
                "## Interpretation\n\n"
                "Both partitions cover each scenario family. These labels record what the authored "
                "text supports about a required skill. They are not outcomes of recruitment."
            ),
        ],
    )
    NOTEBOOK.parent.mkdir(parents=True, exist_ok=True)
    executed = NotebookClient(
        notebook, timeout=60, resources={"metadata": {"path": str(ROOT)}}
    ).execute()
    with NOTEBOOK.open("x", encoding="utf-8") as stream:
        nbformat.write(executed, stream)


def main() -> None:
    if REPORT.exists() or NOTEBOOK.exists():
        raise SystemExit(
            "The B5 report or notebook already exists. Preserve the released version."
        )
    rows = corpus_specs(load_role_profiles())
    summary = verify_release(DEFAULT_OUTPUT, rows)
    REPORT.mkdir(parents=True)
    summary["source_cards"] = len(read_yaml(CARD_CONFIG)["cards"])
    summary["distinct_authored_phrases"] = len({row["wording_group"] for row in rows})
    summary["corpus_manifest"] = (
        DEFAULT_OUTPUT.relative_to(ROOT).as_posix() + "/manifest.json"
    )
    summary["corpus_manifest_sha256"] = file_digest(DEFAULT_OUTPUT / "manifest.json")
    write_json(REPORT / "summary.json", summary)
    coverage = save_summary(rows)
    render_page(summary, coverage)
    run_notebook()
    print(f"Verified report and executed notebook for {summary['documents']} resumes.")


if __name__ == "__main__":
    main()
