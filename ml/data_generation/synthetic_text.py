"""Independent Russian document templates for the synthetic recruitment release."""

import re
from collections import Counter
from hashlib import sha256
from random import Random

from ml.data_generation.engineering_profiles import RoleProfile

RESUME_OPENINGS = (
    "О себе и профессиональной практике",
    "Опыт по инженерным проектам",
    "Профессиональное резюме",
    "Проекты и самостоятельные задачи",
    "Работа с инженерными системами",
    "Краткий обзор профессиональных задач",
)
RESUME_SECTIONS = (
    "Выполненные работы",
    "Что делал на объектах",
    "Задачи из проектной практики",
    "Опыт работы с оборудованием",
)
VACANCY_OPENINGS = (
    "Задачи на инженерных проектах",
    "Работа в проектной группе",
    "Описание позиции в техническом подразделении",
    "Поиск специалиста для объектов эксплуатации",
    "Работа с инженерными системами зданий",
    "Открытая позиция в отделе инженерной сантехники",
)
VACANCY_SECTIONS = (
    "Рабочие обязанности",
    "Что предстоит делать",
    "Задачи на объектах",
    "Зона ответственности",
)
VARIANT_COUNT = len(RESUME_OPENINGS) * len(RESUME_SECTIONS)
TOKEN = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


def vacancy_text(
    role: RoleProfile, variant: int, required: str, experience: int
) -> str:
    heading, section = divmod(variant, len(VACANCY_SECTIONS))
    offset = heading % len(role.tasks)
    tasks = role.tasks[offset:] + role.tasks[:offset]
    return "\n".join(
        (
            role.title,
            f"{VACANCY_OPENINGS[heading]}. Регион — {role.region}.",
            f"{VACANCY_SECTIONS[section]}. " + ". ".join(tasks) + ".",
            f"Обязательный навык — {required}. Релевантный стаж от {experience} мес.",
            f"Пример подтверждения — {role.required['evidence']}.",
        )
    )


def resume_text(
    role: RoleProfile,
    variant: int,
    evidence: list[str],
    experience: int | None,
    qualification: bool | None,
) -> str:
    heading, section = divmod(variant, len(RESUME_SECTIONS))
    body = [
        RESUME_OPENINGS[heading],
        f"Профессиональный профиль — {role.title}. Регион — {role.region}.",
        f"{RESUME_SECTIONS[section]}. " + ". ".join(evidence) + ".",
    ]
    if experience is not None:
        body.append(f"Стаж по профилю — {experience} мес.")
    if qualification is True:
        body.append("Подтверждено профильное техническое образование.")
    elif qualification is False:
        body.append("Профильное образование отсутствует.")
    return "\n".join(body)


def typo(phrase: str, rng: Random) -> str:
    candidates = [word for word in TOKEN.finditer(phrase) if len(word.group()) > 5]
    if not candidates:
        return phrase
    word = rng.choice(candidates)
    at = rng.randrange(word.start() + 1, word.end() - 1)
    return phrase[:at] + phrase[at + 1 :]


def lexical_vector(text: str | None) -> list[float] | None:
    if text is None:
        return None
    result = [0.0] * 64
    for word, count in Counter(TOKEN.findall(text.lower().replace("ё", "е"))).items():
        key = sha256(word.encode("utf-8")).digest()[0] % len(result)
        result[key] += count
    return result
