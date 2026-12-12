"""Load the engineering scenarios and validate their provenance references."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE_CONFIG = ROOT / "data/config/role_profiles.yml"
SKILL_CONFIG = ROOT / "data/config/engineering_skills.yml"
CARD_CONFIG = ROOT / "data/sources/engineering_cards.yml"
PARTITIONS = {"development", "holdout"}
LEVELS = {"associate", "specialist", "senior"}


def read_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class RoleProfile:
    id: str
    family: str
    track: str
    level: str
    partition: str
    title: str
    region: str
    scope: str
    tasks: tuple[str, ...]
    required: dict[str, Any]
    preferred: dict[str, list[str]]
    education: dict[str, Any]
    admission: dict[str, str]
    sources: tuple[str, ...]
    experience_months: tuple[int, int]
    gross_monthly_rub: tuple[int, int]


def check_sources(values: list[str], available: set[str], context: str) -> None:
    if not values or set(values) - available or len(values) != len(set(values)):
        raise ValueError(f"Invalid engineering references for {context}: {values}")


def validate_cards(sourcebook: dict[str, Any], families: set[str]) -> None:
    observed = sourcebook["observed_on"]
    urls = set()
    for source_id, card in sourcebook["cards"].items():
        posted = card.get("published_on") or card.get("updated_on")
        if not isinstance(posted, date) or posted > observed:
            raise ValueError(f"Invalid source date for {source_id}.")
        url = urlsplit(card["url"])
        if card["url"] in urls or url.scheme != "https" or not url.hostname:
            raise ValueError(f"Invalid or duplicate source URL for {source_id}.")
        urls.add(card["url"])
        if card["role"] not in families or card["level"] not in LEVELS:
            raise ValueError(f"Unmapped family or level for {source_id}.")
        if not all(card[field] for field in ("title", "region", "tasks", "experience")):
            raise ValueError(f"Incomplete public vacancy card {source_id}.")
        if pay := card["salary"]:
            hi, lo = pay["max_rub"], pay["min_rub"]
            if lo <= 0 or (hi is not None and hi < lo):
                raise ValueError(f"Invalid observed pay range for {source_id}.")


def load_role_profiles() -> list[RoleProfile]:
    config = read_yaml(ROLE_CONFIG)
    dictionary = read_yaml(SKILL_CONFIG)
    sources = read_yaml(CARD_CONFIG)
    if (
        config["source_cards"] != CARD_CONFIG.relative_to(ROOT).as_posix()
        or config["skill_dictionary"] != SKILL_CONFIG.relative_to(ROOT).as_posix()
    ):
        raise ValueError("Role profiles point to unexpected corpus inputs.")
    families = config["families"]
    validate_cards(sources, set(families))
    available = set(sources["cards"]) | set(sources["references"])
    skills = dictionary["terms"]
    for skill, term in skills.items():
        check_sources(term["sources"], available, skill)
    result = []
    known_ids = set()
    combinations = set()
    coverage = defaultdict(set)
    for item in config["profiles"]:
        identity = item["id"]
        level, partition = item["level"], item["partition"]
        if identity in known_ids or level not in LEVELS or partition not in PARTITIONS:
            raise ValueError(f"Duplicate ID or unknown partition/level: {identity}.")
        combination = (item["family"], item["track"], level)
        if combination in combinations:
            raise ValueError(f"Duplicate family, track and level for {identity}.")
        known_ids.add(identity)
        combinations.add(combination)
        coverage[(item["family"], level)].add(partition)
        family = families[item["family"]]
        track = family["tracks"][item["track"]]
        requirement = track["required"]
        preferred = track["preferred"]
        skill = requirement["skill"]
        if (set(preferred) | {skill}) - skills.keys() or skill in preferred:
            raise ValueError(f"Invalid skill set for {identity}.")
        for refs in (
            track["sources"],
            requirement["sources"],
            family["education"]["sources"],
            *preferred.values(),
        ):
            check_sources(refs, available, identity)
        for key in ("condition", "evidence"):
            if not requirement[key]:
                raise ValueError(f"Missing requirement {key} for {identity}.")
        experience = config["experience"][level]
        lo, hi = experience["min_months"], experience["max_months"]
        base, ceiling = family["monthly_pay_rub"][level]
        if not 0 <= lo <= hi or not 0 < base <= ceiling:
            raise ValueError(f"Invalid experience or pay bounds for {identity}.")
        result.append(
            RoleProfile(
                **item,
                title=track["title"],
                region=family["region"],
                scope=family["scope"],
                tasks=tuple(track["tasks"]),
                required=requirement,
                preferred=preferred,
                education=family["education"],
                admission=config["admission_default"],
                sources=tuple(track["sources"]),
                experience_months=(lo, hi),
                gross_monthly_rub=(base, ceiling),
            )
        )
    expected = {
        (name, track, level)
        for name, family in families.items()
        for track in family["tracks"]
        for level in LEVELS
    }
    if combinations != expected or any(
        folds != PARTITIONS for folds in coverage.values()
    ):
        raise ValueError("Each family and level needs both corpus partitions.")
    if not 30 <= len(result) <= 50:
        raise ValueError("The planned corpus requires 30–50 vacancy profiles.")
    return result
