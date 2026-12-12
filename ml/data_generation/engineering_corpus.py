"""Build and verify the frozen engineering resume benchmark."""

import argparse
import importlib.metadata
import json
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document

from ml.data_generation.engineering_documents import FORMATS, render_resume
from ml.data_generation.engineering_profiles import (
    CARD_CONFIG,
    PARTITIONS,
    ROLE_CONFIG,
    ROOT,
    SKILL_CONFIG,
    RoleProfile,
    load_role_profiles,
    read_yaml,
)

CASES = ROOT / "data/config/engineering_resume_cases.yml"
DEFAULT_OUTPUT = ROOT / "data/corpus/engineering/v1"
CLASSES = ("exact", "equivalent", "negated", "unconfirmed", "different_task")
CONFIRMED = {"exact", "equivalent"}
LAYOUTS = {
    "development": ("development-chronological", "development-profile"),
    "holdout": ("holdout-project-dossier", "holdout-role-summary"),
}
REFERENCE_MONTH = date(2026, 12, 1)


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def file_digest(path: Path) -> str:
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


def corpus_specs(profiles: list[RoleProfile]) -> list[dict[str, Any]]:
    cases = read_yaml(CASES)["cases"]
    if set(cases) != {profile.required["skill"] for profile in profiles}:
        raise ValueError("The authored cases must cover every required skill.")
    seen = set()
    for skill, variants in cases.items():
        if set(variants) != PARTITIONS:
            raise ValueError(f"Missing corpus partition for {skill}.")
        for partition, kinds in variants.items():
            if set(kinds) != set(CLASSES):
                raise ValueError(
                    f"Incomplete evidence classes for {skill}/{partition}."
                )
            for kind, phrases in kinds.items():
                if len(phrases) != 2:
                    raise ValueError(
                        f"Expected two phrases for {skill}/{partition}/{kind}."
                    )
                for phrase in phrases:
                    if not isinstance(phrase, str) or len(normalize(phrase)) < 40:
                        raise ValueError(
                            f"Invalid evidence phrase for {skill}/{partition}/{kind}."
                        )
                    key = normalize(phrase).casefold()
                    if key in seen:
                        raise ValueError(
                            f"Duplicate authored evidence phrase for {skill}."
                        )
                    seen.add(key)

    rows = []
    for profile in profiles:
        skill = profile.required["skill"]
        for category in CLASSES:
            for variant, evidence in enumerate(
                cases[skill][profile.partition][category]
            ):
                ordinal = len(rows) + 1
                layout = LAYOUTS[profile.partition][(ordinal // 3) % 2]
                kind = FORMATS[(ordinal - 1) % len(FORMATS)]
                rows.append(
                    spec(profile, category, variant, evidence, kind, layout, ordinal)
                )
    return rows


def spec(
    profile: RoleProfile,
    category: str,
    variant: int,
    evidence: str,
    kind: str,
    layout: str,
    ordinal: int,
) -> dict[str, Any]:
    lo, hi = profile.experience_months
    months = lo + 3 + ordinal * 7 % (hi - lo - 2)
    start_year, start_month = divmod(
        REFERENCE_MONTH.year * 12 + REFERENCE_MONTH.month - 1 - months, 12
    )
    city = (
        "Луга, Ленинградская область"
        if "Ленинградская область" in profile.region and ordinal % 3 == 0
        else "Санкт-Петербург"
    )
    identity = f"resume-{ordinal:04d}"
    confirmed = category in CONFIRMED
    return {
        "id": identity,
        "profile_id": profile.id,
        "family": profile.family,
        "track": profile.track,
        "level": profile.level,
        "partition": profile.partition,
        "layout": layout,
        "format": kind,
        "wording_group": f"{profile.partition}/{profile.required['skill']}/{category}/{variant}",
        "fields": {
            "name": f"Тестовый кандидат {ordinal:04d}",
            "email": f"{identity}@prism-ai.example",
            "location": city,
            "desired_role": profile.title,
            "employment_start": f"{start_month + 1:02d}.{start_year}",
            "employment_end": REFERENCE_MONTH.strftime("%m.%Y"),
            "reported_experience_months": months,
            "education": profile.education["text"],
        },
        "required_skill": profile.required["skill"],
        "evidence_excerpt": evidence,
        "evidence_class": category,
        "expected_required_skill_confirmed": confirmed,
        "mismatch_reason": None if confirmed else category,
    }


def layout_resume(row: dict[str, Any]) -> tuple[str, list[str]]:
    fields = row["fields"]
    dates = f"{fields['employment_start']} — {fields['employment_end']}"
    name, city, email = fields["name"], fields["location"], fields["email"]
    role, education = fields["desired_role"], fields["education"]
    proof = row["evidence_excerpt"]
    if row["layout"] == "development-chronological":
        return name, [
            f"Город: {city}\nЭлектронная почта: {email}",
            f"Желаемая должность: {role}",
            f"Опыт работы\nУчебный объект, {dates}\n{proof}",
            f"Образование: {education}",
        ]
    if row["layout"] == "development-profile":
        return "Резюме специалиста", [
            f"Соискатель: {name}\n{city}\n{email}",
            f"Позиция: {role}\nОбучение: {education}",
            f"Профессиональный опыт за период {dates}\n{proof}",
        ]
    if row["layout"] == "holdout-project-dossier":
        return "Профессиональное портфолио", [
            f"Целевая роль\n{role}",
            f"Учебный объект\n{proof}\nПериод работы: {dates}",
            f"Подготовка\n{education}",
            f"Контакт для связи\n{name}\n{email}\n{city}",
        ]
    if row["layout"] == "holdout-role-summary":
        return role, [
            f"{name}\nМестоположение — {city}",
            f"Практические задачи\n{proof}",
            f"Период в должности: {dates}\nДанные об обучении: {education}",
            f"Почта для связи — {email}",
        ]
    raise ValueError(f"Unexpected resume layout: {row['layout']}")


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def build_release(output: Path, rows: list[dict[str, Any]]) -> None:
    output.mkdir(parents=True)
    for partition in sorted(PARTITIONS):
        (output / partition).mkdir()

    for ordinal, record in enumerate(rows, start=1):
        title, paragraphs = layout_resume(record)
        extension, payload = render_resume(record["format"], title, paragraphs, ordinal)
        path = output / record["partition"] / (record["id"] + extension)
        path.write_bytes(payload)
        record["file"] = path.relative_to(output).as_posix()
        record["sha256"] = "sha256:" + sha256(payload).hexdigest()

    files = []
    for partition in sorted(PARTITIONS):
        path = output / partition / "expectations.jsonl"
        path.write_text(
            "".join(
                json_text(record) + "\n"
                for record in rows
                if record["partition"] == partition
            ),
            encoding="utf-8",
        )
        files.append(
            {"file": path.relative_to(output).as_posix(), "sha256": file_digest(path)}
        )

    inputs = (
        CARD_CONFIG,
        ROLE_CONFIG,
        SKILL_CONFIG,
        CASES,
        Path(__file__),
        Path(__file__).with_name("engineering_documents.py"),
        Path(__file__).with_name("engineering_profiles.py"),
    )
    manifest = {
        "version": "engineering-resumes-v1",
        "reference_month": REFERENCE_MONTH.isoformat(),
        "inputs": {p.relative_to(ROOT).as_posix(): file_digest(p) for p in inputs},
        "toolchain": {
            name: importlib.metadata.version(name)
            for name in ("PyMuPDF", "python-docx", "matplotlib", "Pillow")
        },
        "documents": len(rows),
        "count_by_format": dict(Counter(row["format"] for row in rows)),
        "count_by_partition": dict(Counter(row["partition"] for row in rows)),
        "lists": files,
        "command": "./.venv/bin/python -m ml engineering-corpus",
        "scope": "Synthetic eligibility evidence interpretation and resume import. Human review is required for hiring decisions.",
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def read_document(path: Path, kind: str) -> str | None:
    if kind == "txt":
        return path.read_text(encoding="utf-8")
    if kind == "docx":
        document = Document(BytesIO(path.read_bytes()))
        return "\n".join(p.text for p in document.paragraphs)
    with pymupdf.open(path) as pdf:
        if len(pdf) != 1:
            raise ValueError(f"Expected a single page in {path}.")
        page = pdf[0]
        text = page.get_text(sort=True)
        if kind == "scan":
            if text.strip() or len(page.get_images()) != 1:
                raise ValueError(f"Expected an image-only scan in {path}.")
            return None
        return text


def verify_release(output: Path, planned: list[dict[str, Any]]) -> dict[str, Any]:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    for path, fingerprint in manifest["inputs"].items():
        if file_digest(ROOT / path) != fingerprint:
            raise ValueError(f"Frozen corpus input changed: {path}.")
    expected = {record["id"]: record for record in planned}
    groups = defaultdict(lambda: defaultdict(set))
    stats: Counter[str] = Counter()
    coverage = set()
    formats = Counter()
    fixture_ids = set()
    files = set()
    for listing in manifest["lists"]:
        index = output / listing["file"]
        if file_digest(index) != listing["sha256"]:
            raise ValueError(f"Frozen expectations changed: {index}.")
        for line in index.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            identity = record["id"]
            if identity in fixture_ids or record["partition"] != index.parent.name:
                raise ValueError(f"Duplicate or misplaced fixture: {identity}.")
            fixture_ids.add(identity)
            if any(
                record.get(field) != value
                for field, value in expected[identity].items()
                if field not in {"file", "sha256"}
            ):
                raise ValueError(f"Fixture does not match authored case: {identity}.")
            path = output / record["file"]
            if (
                path.parent != index.parent
                or path.stem != identity
                or file_digest(path) != record["sha256"]
            ):
                raise ValueError(f"Fixture file mismatch: {identity}.")
            files.add(path)
            text = read_document(path, record["format"])
            if text is not None:
                found = normalize(text)
                for field, value in record["fields"].items():
                    if (
                        field != "reported_experience_months"
                        and normalize(value) not in found
                    ):
                        raise ValueError(f"Fixture {identity} lost its {field} field.")
                if normalize(record["evidence_excerpt"]) not in found:
                    raise ValueError(f"Fixture {identity} lost the authored evidence.")
            partition = record["partition"]
            for field in ("profile_id", "layout", "wording_group", "evidence_excerpt"):
                groups[field][partition].add(record[field])
            formats[record["format"]] += 1
            stats[partition] += 1
            coverage.add((partition, record["profile_id"], record["evidence_class"]))

    if fixture_ids != expected.keys() or len(coverage) != len(
        {r["profile_id"] for r in planned}
    ) * len(CLASSES):
        raise ValueError("Fixture release is missing IDs or coverage.")
    if files != {
        p for p in output.glob("*/*") if p.suffix in {".pdf", ".docx", ".txt"}
    }:
        raise ValueError("Unexpected resume files in fixture release.")
    for role, splits in groups.items():
        if splits["development"] & splits["holdout"]:
            raise ValueError(f"Benchmarks overlap by {role}.")
    if (
        stats != manifest["count_by_partition"]
        or formats != manifest["count_by_format"]
        or sum(stats.values()) != manifest["documents"]
    ):
        raise ValueError("Manifest counts do not match the release.")
    return {
        "documents": sum(stats.values()),
        "by_partition": dict(stats),
        "by_format": dict(formats),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output == ROOT:
        raise SystemExit("The fixture directory must stay inside the repository.")
    rows = corpus_specs(load_role_profiles())
    if not args.check:
        if output.exists():
            raise SystemExit(
                "The fixture directory exists. Use --check or a different output path."
            )
        build_release(output, rows)
    print(json_text(verify_release(output, rows)))


if __name__ == "__main__":
    main()
