"""Keep professional content while removing explicit personal labels and contacts."""

import re

_PERSONAL_LINE = re.compile(
    r"^\s*(?:возраст|дата рождения|год рождения|пол|семейное положение|ф\s*\.?\s*и\s*\.?\s*о\.?"
    r"|имя и фамилия|гражданство|национальность|религия|состояние здоровья|домашний адрес"
    r"|адрес проживания|телефон|почта|электронная почта|контакты"
    r"|age|date of birth|birth date|gender|sex|marital status|name|full name|citizenship"
    r"|nationality|religion|health status|home address|phone|e-mail|email)"
    r"\s*(?:[:=–—-]|\d)",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"(?<![\w@])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def professional_text(text: str | None) -> str | None:
    if text is None:
        return None
    known = [
        _EMAIL.sub("", line).rstrip()
        for line in text.splitlines()
        if not _PERSONAL_LINE.match(line)
    ]
    return "\n".join(known).strip() or None
