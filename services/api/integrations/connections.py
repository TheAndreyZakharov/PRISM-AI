"""Explicit service diagnostics using a request-bound native credential."""

import json
import re
from hashlib import sha256

from fastapi import APIRouter, Request
from sqlalchemy import update

from services.api.db.schema import company_profile
from services.api.integrations.http import request_json
from services.api.local_store import LocalModel, engine_for
from services.api.operations import ApiError
from services.api.settings import (
    CloudflareModel,
    _profile,
    cloudflare_model,
    horilla_address,
)

router = APIRouter(prefix="/v1/integrations")


def credential(request: Request, target: str) -> str:
    header = request.headers.get("X-PRISM-Integration-Authorization", "")
    if not re.fullmatch(r"Bearer [!-~]{8,8192}", header):
        raise ApiError(
            401,
            "integration_secret_required",
            "Добавьте или обновите токен в Keychain.",
        )
    if request.headers.get("X-PRISM-Integration-Target") != target:
        raise ApiError(
            409,
            "integration_target_changed",
            "Настройки подключения изменились. Проверьте их и повторите действие.",
        )
    return header


def preferences(request: Request) -> dict:
    with engine_for(request).connect() as db:
        row = _profile(db)
        return row["settings"] if row else {}


def checked(reply, expected=200):
    if reply.status in {401, 403}:
        raise ApiError(
            403, "integration_access_denied", "Сервис отклонил токен или права доступа."
        )
    if reply.status == 429:
        raise ApiError(
            429,
            "integration_rate_limit",
            "Сервис ограничил частоту запросов. Повторите проверку позже.",
        )
    if reply.status != expected or not isinstance(reply.data, dict):
        raise ApiError(
            502,
            "integration_unavailable",
            "Сервис недоступен или вернул неожиданный ответ.",
        )
    return reply.data


class CloudflareProbe(LocalModel):
    confirm_gateway_privacy: bool = False


def gateway_fingerprint(config: dict) -> str:
    fields = (
        config.get("cloudflare_account_id"),
        config.get("cloudflare_gateway_id"),
        cloudflare_model(config),
    )
    return sha256(json.dumps(fields).encode("utf-8")).hexdigest()


def cloudflare_reviewed(config: dict) -> bool:
    return bool(
        config.get("cloudflare_enabled")
        and config.get("cloudflare_privacy_verification") == gateway_fingerprint(config)
    )


@router.post("/cloudflare/check")
def check_cloudflare(request: Request, body: CloudflareProbe | None = None):
    config = preferences(request)
    account = config.get("cloudflare_account_id")
    gateway = config.get("cloudflare_gateway_id")
    if not account or not gateway:
        raise ApiError(
            422,
            "integration_config_required",
            "Сохраните Account ID и Gateway ID в настройках.",
        )
    token = credential(request, f"{account}/{gateway}")
    model = cloudflare_model(config)
    completion = (
        {
            "max_completion_tokens": 64,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if model == CloudflareModel.GEMMA_4
        else {"max_tokens": 32}
    )
    reply = request_json(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
        method="POST",
        headers={
            "Authorization": token,
            "cf-aig-gateway-id": gateway,
            "cf-aig-collect-log": "false",
            "cf-aig-collect-log-payload": "false",
            "cf-aig-skip-cache": "true",
        },
        body={
            "model": model,
            "stream": False,
            **completion,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": 'Return exactly {"status":"ok"} for this synthetic connection test.',
                }
            ],
        },
    )
    response = checked(reply)
    if (reply.cache_status or "").strip().upper() == "HIT":
        raise ApiError(
            502,
            "integration_cache_hit",
            "Cloudflare вернул сохранённый ответ. Проверьте кэш AI Gateway.",
        )
    try:
        content = response["choices"][0]["message"]["content"]
        probe = json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError):
        probe = None
    if probe != {"status": "ok"}:
        raise ApiError(
            502,
            "integration_invalid_response",
            "Cloudflare не вернул ожидаемый JSON для проверочного запроса.",
        )
    if body and body.confirm_gateway_privacy:
        with engine_for(request).begin() as db:
            profile = _profile(db)
            latest = profile["settings"] if profile else {}
            if gateway_fingerprint(config) != gateway_fingerprint(latest):
                raise ApiError(
                    409,
                    "integration_target_changed",
                    "Настройки изменились. Повторите проверку.",
                )
            db.execute(
                update(company_profile)
                .where(company_profile.c.id == profile["id"])
                .values(
                    settings=latest
                    | {"cloudflare_privacy_verification": gateway_fingerprint(config)}
                )
            )
    return {"provider": "cloudflare", "status": "connected", "model": model}


@router.post("/horilla/check")
def check_horilla(request: Request):
    address = preferences(request).get("horilla_base_url")
    if not address:
        raise ApiError(
            422, "integration_config_required", "Сохраните адрес Horilla в настройках."
        )
    try:
        address = horilla_address(address)
    except ValueError:
        raise ApiError(
            422, "integration_config_required", "Проверьте адрес Horilla в настройках."
        ) from None
    token = credential(request, address)
    data = checked(
        request_json(
            f"{address}/api/v1/base/companies/",
            headers={"Authorization": token},
            query={"page_size": 1},
        )
    )
    if not isinstance(data.get("results"), list):
        raise ApiError(
            502,
            "integration_invalid_response",
            "Horilla вернула ответ неизвестного формата.",
        )
    return {"provider": "horilla", "status": "connected"}
