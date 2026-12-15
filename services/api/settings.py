"""Local operator and profile settings with a separate native secret boundary."""

import re
from enum import StrEnum
from typing import Annotated
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Request
from pydantic import Field, model_validator
from sqlalchemy import insert, select, update

from services.api.db.schema import company_profile
from services.api.local_store import LocalModel, Text, engine_for, mutation
from services.api.operations import IdempotencyKey

router = APIRouter(prefix="/v1/settings")
TRUDVSEM_API = "https://opendata.trudvsem.ru/api/v1/vacancies"
DEFAULTS = {
    "display_name": "Организация",
    "timezone": "Europe/Moscow",
    "base_currency": "RUB",
}
CONFIG_KEYS = {
    "market_contact",
    "trudvsem_api_url",
    "cloudflare_enabled",
    "cloudflare_account_id",
    "cloudflare_gateway_id",
    "cloudflare_model",
    "horilla_base_url",
    "plane_base_url",
    "plane_workspace_slug",
    "plane_project_id",
}


class CloudflareModel(StrEnum):
    GEMMA_4 = "@cf/google/gemma-4-26b-a4b-it"
    LLAMA_3_3 = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


def cloudflare_model(preferences: dict) -> CloudflareModel:
    try:
        return CloudflareModel(preferences.get("cloudflare_model"))
    except ValueError:
        return CloudflareModel.GEMMA_4


def horilla_address(value: str) -> str:
    parsed = urlsplit(value)
    if (
        not value.isascii()
        or any(char.isspace() for char in value)
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or not (
            parsed.scheme == "https"
            or parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        )
    ):
        raise ValueError("Horilla requires an HTTPS origin or loopback HTTP.")
    if parsed.port == 0:
        raise ValueError("The Horilla port must be nonzero.")
    return parsed._replace(path="").geturl()


def plane_address(value: str) -> str:
    parsed = urlsplit(value)
    if (
        not value.isascii()
        or any(char.isspace() for char in value)
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or not (
            parsed.scheme == "https"
            or parsed.scheme == "http"
            and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        )
    ):
        raise ValueError("Plane requires an HTTPS origin or loopback HTTP.")
    if parsed.port == 0:
        raise ValueError("The Plane port must be nonzero.")
    return parsed._replace(path="").geturl()


def _trudvsem_address(value: str) -> str:
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    path = parsed.path.removesuffix("/")
    if (
        any(not (33 <= ord(char) <= 126) for char in value)
        or parsed.scheme != "https"
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)*trudvsem\.ru", host)
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or path != "/api/v1/vacancies"
        or "?" in value
        or "#" in value
    ):
        raise ValueError("Укажите HTTPS-адрес /api/v1/vacancies на домене trudvsem.ru.")
    return f"https://{host}{path}"


def trudvsem_api_url(preferences: dict) -> str:
    stored = preferences.get("trudvsem_api_url")
    if isinstance(stored, str):
        try:
            return _trudvsem_address(stored)
        except ValueError:
            pass
    return TRUDVSEM_API


class SettingsUpdate(LocalModel):
    display_name: Text | None = None
    timezone: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    base_currency: Annotated[str, Field(pattern=r"^RUB$")] | None = None
    market_contact: (
        Annotated[str, Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
        | None
    ) = None
    trudvsem_api_url: Annotated[str, Field(max_length=400)] | None = None
    cloudflare_enabled: bool | None = None
    cloudflare_account_id: (
        Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")] | None
    ) = None
    cloudflare_gateway_id: (
        Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")] | None
    ) = None
    cloudflare_model: CloudflareModel | None = None
    horilla_base_url: Annotated[str, Field(max_length=400)] | None = None
    plane_base_url: Annotated[str, Field(max_length=400)] | None = None
    plane_workspace_slug: (
        Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")] | None
    ) = None
    plane_project_id: (
        Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")] | None
    ) = None

    @model_validator(mode="after")
    def validate_settings(self):
        if not self.model_fields_set:
            raise ValueError("Choose at least one setting.")
        if self.timezone:
            try:
                ZoneInfo(self.timezone)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise ValueError("Invalid IANA timezone.") from error
        if self.horilla_base_url is not None:
            self.horilla_base_url = horilla_address(self.horilla_base_url)
        if self.plane_base_url is not None:
            self.plane_base_url = plane_address(self.plane_base_url)
        if self.trudvsem_api_url is not None:
            self.trudvsem_api_url = _trudvsem_address(self.trudvsem_api_url)
        return self


def _profile(db):
    return (
        db.execute(select(company_profile).order_by(company_profile.c.id).limit(1))
        .mappings()
        .one_or_none()
    )


def _view(row):
    profile = {key: row[key] for key in DEFAULTS} if row else DEFAULTS
    preferences = row["settings"] if row else {}
    return (
        profile
        | {
            key: preferences.get(key)
            for key in CONFIG_KEYS
            if key not in {"cloudflare_enabled", "cloudflare_model", "trudvsem_api_url"}
        }
        | {
            "cloudflare_enabled": bool(preferences.get("cloudflare_enabled")),
            "cloudflare_model": cloudflare_model(preferences),
            "trudvsem_api_url": trudvsem_api_url(preferences),
        }
    )


@router.get("")
def read_settings(request: Request):
    with engine_for(request).connect() as db:
        return _view(_profile(db))


@router.patch("")
def save_settings(
    request: Request, body: SettingsUpdate, idempotency_key: IdempotencyKey
):
    def save(db):
        old = _profile(db)
        fields = body.model_dump(exclude_unset=True)
        columns = {
            key: value
            for key, value in fields.items()
            if key in DEFAULTS and value is not None
        }
        settings = (old["settings"] if old else {}) | {
            key: value for key, value in fields.items() if key in CONFIG_KEYS
        }
        statement = (
            update(company_profile)
            .where(company_profile.c.id == old["id"])
            .values(settings=settings, **columns)
            if old
            else insert(company_profile).values(
                **(DEFAULTS | columns), settings=settings
            )
        )
        return _view(db.execute(statement.returning(company_profile)).mappings().one())

    return mutation(request, idempotency_key, body, save)
