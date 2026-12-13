"""Translate locally computed prediction evidence into a minimal explanation packet."""

import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from time import monotonic, sleep
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from services.api.integrations.http import request_json
from services.api.settings import CloudflareModel

NETWORK = ThreadPoolExecutor(max_workers=2, thread_name_prefix="prism-explanation")
REQUEST_BUDGET_SECONDS = 20


def _request_until(deadline, url, headers, body):
    future = NETWORK.submit(
        request_json, url, method="POST", headers=headers, body=body, limit=24_000
    )
    try:
        return future.result(timeout=max(0.0, deadline - monotonic()))
    except TimeoutError:
        future.cancel()
        return None


SYSTEM_PROMPT = (
    "Объясни уже вычисленные значения нейросети простым русским языком. "
    "Используй только переданные факты и SHAP-вклады. Не делай выводов о характере, "
    "надёжности, поле, возрасте, здоровье, этничности, семье или иных непереданных "
    "свойствах. Не рекомендуй нанимать или отказывать. При нехватке данных прямо "
    "укажи это. Не пересчитывай прогноз. Верни JSON с полями summary, "
    "positive_evidence, concerns, missing_information, caveat. Для positive_evidence "
    "и concerns передавай массивы объектов с полями text (строка) и "
    "evidence_ids (массив строк из facts). missing_information — массив строк, "
    "даже если пункт один. Если пунктов нет, используй []. summary и caveat — строки. "
    "Q — прогноз качества найма, а соответствие требованиям объясняется отдельными фактами."
)
FIELD_LABELS = {
    "skill_score": "Подтверждённое соответствие по навыкам",
    "experience_score": "Соответствие по релевантному опыту",
    "qualification_score": "Подтверждённые квалификации",
    "text_score": "Смысловое сходство профессиональных данных",
    "assessment_score": "Подтверждённая оценка тестирования",
    "interview_score": "Подтверждённая оценка интервью",
}
KNOWN_ROLES = {
    "equipment_selection",
    "installation",
    "service_commissioning",
    "system_design",
    "technical_procurement",
    "technical_sales",
}
TARGETS = ("P", "R12", "A", "V", "Q", "Q_lower", "Q_upper")
Text = Annotated[str, Field(min_length=1, max_length=1600)]
FactField = Literal[
    "skill_score",
    "experience_score",
    "qualification_score",
    "text_score",
    "assessment_score",
    "interview_score",
]
UnitScore = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Contribution = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Fact(StrictModel):
    fact_id: Annotated[str, Field(pattern=r"^f[1-5]$")]
    field: FactField
    value: UnitScore
    shap_q: Contribution


class Evidence(StrictModel):
    text: Text
    evidence_ids: list[str] = Field(min_length=1, max_length=5)


class Explanation(StrictModel):
    summary: Text
    positive_evidence: list[Evidence] = Field(max_length=5)
    concerns: list[Evidence] = Field(max_length=5)
    missing_information: list[Text] = Field(max_length=5)
    caveat: Text


class ExplanationProvider(Protocol):
    def explain(self, packet: dict, local: Explanation) -> "ExplanationResult": ...


@dataclass(frozen=True)
class ExplanationResult:
    source: Literal["local", "cloudflare"]
    explanation: Explanation
    fallback_reason: str | None = None


def allowed_packet(
    stage: str, role: str, raw: Mapping, scores: Mapping, contributions: Mapping
):
    if stage not in {"match", "screening", "assessment", "interview", "offer"}:
        raise ValueError("Unknown explanation checkpoint.")
    facts = []
    for field, contribution in sorted(
        (
            (key, float(contributions[key]))
            for key in FIELD_LABELS
            if key in contributions
        ),
        key=lambda item: abs(item[1]),
        reverse=True,
    ):
        value = raw.get(field)
        if (
            isinstance(value, bool)
            or not isinstance(value, (float, int))
            or not isfinite(value)
        ):
            continue
        facts.append(
            Fact(
                fact_id=f"f{len(facts) + 1}",
                field=field,
                value=round(float(value), 2),
                shap_q=round(contribution, 3),
            )
        )
        if len(facts) == 5:
            break
    prediction = {
        name: round(float(scores[name]), 2)
        for name in TARGETS
        if name in scores and 0 <= scores[name] <= 1
    }
    return {
        "vacancy": "vacancy-1",
        "role": role if role in KNOWN_ROLES else "technical_role",
        "stage": stage,
        "predictions": prediction,
        "facts": [fact.model_dump(mode="json") for fact in facts],
    }


def local_explanation(packet: dict) -> Explanation:
    positive, concerns = [], []
    for item in packet["facts"]:
        fact = Fact.model_validate(item)
        if not fact.shap_q:
            continue
        direction = "повышает" if fact.shap_q > 0 else "снижает"
        evidence = Evidence(
            text=f"{FIELD_LABELS[fact.field]} {direction} оценку относительно опорного профиля.",
            evidence_ids=[fact.fact_id],
        )
        (positive if fact.shap_q > 0 else concerns).append(evidence)
    return Explanation(
        summary="Пояснение учитывает подтверждённые факты для текущего этапа отбора.",
        positive_evidence=positive,
        concerns=concerns,
        missing_information=[]
        if positive or concerns
        else ["Недостаточно подтверждённых фактов для пояснения."],
        caveat="Вклад описывает прогноз модели. Решение о найме принимает специалист.",
    )


def _retry_after(value):
    if not value:
        return 0.5
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            target = parsedate_to_datetime(value)
            return max(0.0, (target - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return 0.5


class CloudflareExplanation:
    def __init__(self, account, gateway, authorization, model: CloudflareModel):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
        self.headers = {
            "Authorization": authorization,
            "cf-aig-gateway-id": gateway,
            "cf-aig-collect-log": "false",
            "cf-aig-collect-log-payload": "false",
            "cf-aig-skip-cache": "true",
        }
        self.model = model

    def explain(self, packet: dict, local: Explanation) -> ExplanationResult:
        limit = (
            {
                "max_completion_tokens": 600,
                "chat_template_kwargs": {"enable_thinking": False},
            }
            if self.model == CloudflareModel.GEMMA_4
            else {"max_tokens": 600}
        )
        body = {
            "model": self.model,
            **limit,
            "temperature": 0.1,
            "stream": False,
            "seed": 20261030,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(packet, ensure_ascii=False)},
            ],
        }
        deadline = monotonic() + REQUEST_BUDGET_SECONDS
        reply = _request_until(deadline, self.url, self.headers, body)
        if reply and (reply.status in {0, 429} or 500 <= reply.status <= 599):
            delay = _retry_after(reply.retry_after)
            if delay + 8 <= deadline - monotonic():
                sleep(delay)
                reply = _request_until(deadline, self.url, self.headers, body)
        if reply and reply.status in {401, 403}:
            return ExplanationResult("local", local, "credential_rejected")
        if reply is None or reply.status != 200:
            return ExplanationResult("local", local, "gateway_unavailable")
        if (reply.cache_status or "").strip().upper() == "HIT":
            return ExplanationResult("local", local, "gateway_cache_hit")
        try:
            content = reply.data["choices"][0]["message"]["content"]
            parsed = Explanation.model_validate_json(content)
            known = {item["fact_id"] for item in packet["facts"]}
            if any(
                set(item.evidence_ids) - known
                for item in parsed.positive_evidence + parsed.concerns
            ):
                raise ValueError("The provider cited unknown evidence.")
        except (ValueError, TypeError, KeyError, IndexError):
            return ExplanationResult("local", local, "invalid_gateway_response")
        return ExplanationResult("cloudflare", parsed)
