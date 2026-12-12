"""Typed access to the register of approved data sources."""

from datetime import date
from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

REGISTRY_PATH = Path(__file__).resolve().parents[2] / "data/sources/registry.yml"
SourceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: SourceId
    plan_source: int | str
    title: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    url: HttpUrl
    checked_on: date
    version: str = Field(min_length=1)
    version_published_at: str | None = None
    access_status: str = Field(min_length=1)
    terms: str = Field(min_length=1)
    languages: list[str] = Field(min_length=1)
    expected_size: dict[str, int | list[int] | list[str] | None]
    expected_files: list[str]
    expected_fields: list[str] = Field(min_length=1)
    data_origin: str = Field(min_length=1)
    label_origin: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    restrictions: str = Field(min_length=1)
    acquisition: dict[str, str | bool]


class SourceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(ge=1)
    sources: list[Source] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_sources(self) -> Self:
        ids = [source.id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("Source IDs must be unique.")
        return self


def load_source_catalog(path: Path = REGISTRY_PATH) -> SourceCatalog:
    return SourceCatalog.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
