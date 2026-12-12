"""Write synthetic engineering inputs for an isolated desktop acceptance run."""

import argparse
import json
from hashlib import file_digest
from pathlib import Path

import pymupdf
from docx import Document

ROOT = Path(__file__).resolve().parents[1]


def write_inputs(destination: Path) -> None:
    inputs = {
        "resume-confirmed-scan.pdf": {
            "name": "Инженер Тестов",
            "email": "confirmed@example.test",
            "experience": "Опыт работы: проектирование ВК, январь 2023 — декабрь 2025.",
            "skills": "Навыки: AutoCAD, проектирование ВК.",
            "expectation": "Confirmed professional criterion with documented experience.",
        },
        "resume-equivalent.docx": {
            "name": "Анна Синтетическая",
            "email": "equivalent@example.test",
            "experience": "Опыт работы: внутренние системы водоснабжения, два года.",
            "skills": "Навыки: разработка внутренних систем водоснабжения.",
            "expectation": "Acceptable equivalent when the documented work is reviewed.",
        },
        "resume-term-only.txt": {
            "name": "Павел Макетов",
            "email": "term-only@example.test",
            "experience": "Опыт работы: административная поддержка, один год.",
            "skills": "Навыки: просмотр презентации о проектировании ВК.",
            "expectation": "Term present with insufficient professional evidence.",
        },
    }
    destination.mkdir(parents=True, exist_ok=False)
    for name, payload in inputs.items():
        lines = [
            f"Имя: {payload['name']}",
            f"Email: {payload['email']}",
            payload["experience"],
            payload["skills"],
        ]
        target = destination / name
        if target.suffix == ".pdf":
            with pymupdf.open() as original:
                page = original.new_page(width=960, height=480)
                page.insert_font(
                    fontname="FixtureCyrillic", fontbuffer=pymupdf.Font("cjk").buffer
                )
                for row, line in enumerate(lines, 1):
                    page.insert_text(
                        (48, 58 * row), line, fontname="FixtureCyrillic", fontsize=22
                    )
                raster = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
            with pymupdf.open() as document:
                page = document.new_page(width=960, height=480)
                page.insert_image(page.rect, stream=raster)
                document.save(target, no_new_id=True)
        elif target.suffix == ".docx":
            document = Document()
            for line in lines:
                document.add_paragraph(line)
            document.save(target)
        else:
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with target.open("rb") as stream:
            payload["sha256"] = file_digest(stream, "sha256").hexdigest()

    role = destination / "vacancy-water-engineer.txt"
    role.write_text(
        "Название: Инженер по внутренним системам водоснабжения\n"
        "Профиль: Проектирование ВК\n"
        "Город: Санкт-Петербург\n"
        "Обязательные навыки: Проектирование ВК\n"
        "Желательные навыки: AutoCAD\n",
        encoding="utf-8",
    )
    (destination / "damaged-resume.pdf").write_bytes(b"%PDF-1.4\n")
    (destination / "manifest.json").write_text(
        json.dumps(
            {
                "origin": "synthetic",
                "fixture_version": "independent-v1",
                "resumes": inputs,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", help="Name of a new acceptance run")
    args = parser.parse_args()
    if (
        not args.run_id.isascii()
        or not args.run_id.replace("-", "").replace("_", "").isalnum()
    ):
        parser.error("Use a run ID with ASCII letters, digits, hyphens or underscores.")
    destination = ROOT / ".local" / "acceptance" / args.run_id / "inputs"
    write_inputs(destination)
    print(destination.relative_to(ROOT))


if __name__ == "__main__":
    main()
