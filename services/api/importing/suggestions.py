"""Extract reviewable fields and stable keys from private import drafts."""

import json
import re
from hashlib import sha256
from unicodedata import normalize

EMAIL = re.compile(r"(?<![\w.@])[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,.]+", re.I)
PHONE = re.compile(r"(?<![\w\d.])(?:\+?\d[ ()\-\t]*){10,15}(?![\d.])")
SENSITIVE = re.compile(
    r"^\s*(?:пол|возраст|дата рождения|семейное положение|дети|здоровье|"
    r"национальность|религия|гражданство|gender|age|date of birth|"
    r"marital status|nationality|religion|health)\b",
    re.I,
)
SECTIONS = {
    "display_name": ("имя", "фио", "ф. и. о.", "ф.и.о.", "name", "full name"),
    "role": ("должность", "желаемая должность", "позиция", "role", "position"),
    "experience": (
        "опыт",
        "опыт работы",
        "work experience",
        "employment",
        "experience",
    ),
    "dates": ("период", "даты", "период работы", "dates"),
    "education": ("образование", "education", "qualifications"),
    "skills": ("навыки", "ключевые навыки", "компетенции", "skills", "key skills"),
    "certifications": ("сертификаты", "сертификация", "certifications", "certificates"),
    "languages": ("языки", "знание языков", "languages"),
    "projects": ("проекты", "projects"),
}
VACANCY_SECTIONS = {
    "title": ("вакансия", "должность", "название", "title", "position"),
    "role_family": ("профиль", "семейство", "семейство должности", "role family"),
    "department": ("подразделение", "отдел", "department"),
    "seniority": ("уровень", "seniority"),
    "location": ("город", "локация", "место работы", "location", "city"),
    "work_format": ("формат", "формат работы", "work format"),
    "mandatory_skills": (
        "обязательно",
        "обязательные навыки",
        "требования",
        "required",
    ),
    "desired_skills": ("желательно", "преимущества", "желательные навыки", "preferred"),
}
TABLE_COLUMNS = {
    **VACANCY_SECTIONS,
    "external_id": ("код", "идентификатор", "id", "external id", "код вакансии"),
    "description": ("описание", "description", "обязанности"),
    "team": ("команда", "team"),
    "salary_min_minor": ("оклад от (коп.)", "salary min minor"),
    "salary_max_minor": ("оклад до (коп.)", "salary max minor"),
    "salary_currency": ("валюта", "currency"),
}


def canonical(value: str) -> str:
    return " ".join(normalize("NFKC", value).casefold().replace("ё", "е").split())


def vacancy_content_hash(fields: dict) -> str:
    content = {
        key: str(value).strip()
        for key, value in fields.items()
        if key != "external_id" and value is not None and str(value).strip()
    }
    return sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def normalized_email(value: str | None) -> str | None:
    return normalize("NFKC", value).strip().casefold() if value else None


def normalized_phone(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", normalize("NFKC", value or ""))
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    return digits if 10 <= len(digits) <= 15 else None


def _label_map(fields: dict[str, tuple[str, ...]]) -> dict[str, str]:
    return {
        canonical(label): key
        for key, labels in fields.items()
        for label in (key, *labels)
    }


def _sections(text: str, definitions: dict[str, tuple[str, ...]]) -> dict[str, str]:
    labels = _label_map(definitions)
    sections: dict[str, list[str]] = {}
    active = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if SENSITIVE.match(line):
            active = None
            continue
        label, separator, value = line.partition(":")
        key = labels.get(canonical(label))
        if key is not None:
            active = (
                key
                if key not in {"display_name", "title", "role", "role_family"}
                else None
            )
            if value.strip():
                sections.setdefault(key, []).append(value.strip())
        elif active and (not separator or len(label) > 30):
            sections.setdefault(active, []).append(line)
        else:
            active = None
    return {key: "\n".join(lines)[:10_000] for key, lines in sections.items()}


def resume_fields(text: str) -> dict[str, str]:
    fields = _sections(text, SECTIONS)
    email, phone = EMAIL.search(text), PHONE.search(text)
    if email:
        fields["email"] = email.group().strip(".:").lower()[:254]
    if phone:
        fields["phone"] = phone.group().strip()
    if not fields.get("display_name"):
        first = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if re.fullmatch(r"[А-ЯЁ][а-яё-]+(?:\s+[А-ЯЁ][а-яё-]+){1,2}", first) and not any(
            part in canonical(first)
            for part in ("резюме", "инженер", "мастер", "монтажник")
        ):
            fields["display_name"] = first
    return fields


def vacancy_fields(text: str) -> dict[str, str]:
    fields = _sections(text, VACANCY_SECTIONS)
    fields["description"] = "\n".join(
        line for line in text.splitlines() if not SENSITIVE.match(line)
    )[:30_000]
    return fields


def default_column_mapping(columns: tuple[str, ...] | list[str]) -> dict[str, str]:
    labels = _label_map(TABLE_COLUMNS)
    mapping = {}
    for name in columns:
        field = labels.get(canonical(name))
        if field and field not in mapping:
            mapping[field] = name
    return mapping


def map_row(
    columns: list[str], values: list[str], mapping: dict[str, str]
) -> dict[str, str]:
    cells = dict(zip(columns, values, strict=False))
    return {
        field: cells[column] for field, column in mapping.items() if cells.get(column)
    }
