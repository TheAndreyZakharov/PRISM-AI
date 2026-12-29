"""Freeze synthetic identities and application assignments before creating their events."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from itertools import accumulate
from math import isclose, isfinite
from pathlib import Path
from random import Random
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ml.data_generation.analytical_schema import SCHEMA_PATH, load_schema
from ml.data_generation.engineering_profiles import (
    ROLE_CONFIG,
    ROOT,
    SKILL_CONFIG,
    RoleProfile,
    load_role_profiles,
    read_yaml,
)
from ml.data_generation.generator_evidence import (
    digest,
    encode,
    load_evidence,
    resolve_settings,
)

CONFIG = ROOT / "data/config/generator.yml"
V2_CONFIG = ROOT / "data/config/generator_v2.yml"
RECEIPT = ROOT / "reports/synthetic/v1/population_manifest.json"


@dataclass(frozen=True, slots=True)
class GeneratorConfig:
    config_path: Path
    quality_path: Path
    version: str
    seed: int
    settings: dict[str, Any]
    outcome_signal: dict[str, Any]
    sizes: dict[str, dict[str, int]]
    split_weights: dict[str, int]
    active_profiles: tuple[RoleProfile, ...]
    experience: dict[str, Any]
    fingerprints: dict[str, str]


@dataclass(frozen=True, slots=True)
class Member:
    identity: str
    profile: RoleProfile


@dataclass(frozen=True, slots=True)
class Assignment:
    identity: str
    candidate_id: str
    vacancy_id: str


@dataclass(frozen=True, slots=True)
class SyntheticSplit:
    name: str
    candidates: tuple[Member, ...]
    vacancies: tuple[Member, ...]
    assignments: tuple[Assignment, ...]


@dataclass(frozen=True, slots=True)
class Population:
    profile: str
    splits: tuple[SyntheticSplit, ...]
    fairness_pair_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExperienceDraw:
    months: int
    support: int
    basis: str


def apportion(total: int, weights: dict[str, int | float]) -> dict[str, int]:
    """Allocate an exact total with stable largest-remainder rounding."""
    exact = {key: Fraction(str(weight)) for key, weight in weights.items()}
    mass = sum(exact.values())
    if total < 0 or not exact or any(value < 0 for value in exact.values()) or not mass:
        raise ValueError(
            "Allocation requires nonnegative weights with positive mass and a nonnegative total."
        )
    quotas = {k: total * w / mass for k, w in exact.items()}
    result = {k: int(amount) for k, amount in quotas.items()}
    remaining = total - sum(result.values())
    ordered = sorted(quotas, key=lambda k: (result[k] - quotas[k], k))
    for key in ordered[:remaining]:
        result[key] += 1
    return result


def load_generator(
    config_path: Path = CONFIG, *, seed_override: int | None = None
) -> GeneratorConfig:
    config_path = config_path.resolve()
    if not config_path.is_relative_to(ROOT):
        raise ValueError("Generator configuration must be inside the repository.")
    spec = read_yaml(config_path)
    policy = load_evidence()
    input_groups = spec["parameter_groups"]
    if set(input_groups) != policy["parameter_groups"].keys() or len(
        input_groups
    ) != len(set(input_groups)):
        raise ValueError(
            "The generator configuration must cite each reviewed parameter group exactly once."
        )
    keys = [key for group in input_groups for key in policy["parameter_groups"][group]]
    settings = resolve_settings(policy, keys)
    for key, value in spec.get("overrides", {}).items():
        if key not in settings:
            raise ValueError(f"Unregistered generator override: {key}.")
        settings[key] = value
    if seed_override is not None:
        settings["population.release"] = {
            **settings["population.release"],
            "seed": seed_override,
        }
    approved = settings["population.release"]
    quota = settings["population.partition"]
    paths = {
        "analytical_schema": SCHEMA_PATH,
        "role_profiles": ROLE_CONFIG,
        "skill_dictionary": SKILL_CONFIG,
    }
    if any(
        spec[key] != path.relative_to(ROOT).as_posix() for key, path in paths.items()
    ):
        raise ValueError("The generator must load the frozen schema and role inputs.")
    if (
        list(quota) != load_schema()["partitions"]
        or sum(quota.values()) != approved["applications"]
    ):
        raise ValueError(
            "Generator partition quotas disagree with the analytical contract."
        )

    receipt = (ROOT / spec["evidence_release"]).resolve()
    if not receipt.is_relative_to(ROOT) or not receipt.is_file():
        raise ValueError("The B6 evidence receipt is missing.")
    evidence = json.loads(receipt.read_text(encoding="utf-8"))
    if evidence["release"] != policy["release"]:
        raise ValueError("The generator policy and the B6 evidence receipt differ.")
    for relative, fingerprint in evidence["inputs"].items():
        if digest(ROOT / relative) != fingerprint:
            raise ValueError(f"Changed B6 evidence input: {relative}.")
    probes = receipt.with_name("measurements.json")
    if digest(probes) != evidence["files"]["measurements.json"]:
        raise ValueError("The source measurements differ from the B6 evidence receipt.")
    measurement = policy["parameters"]["candidate.experience"]["measurement"]
    experience = json.loads(probes.read_text(encoding="utf-8"))[measurement]
    if (
        experience["field"] != settings["candidate.experience"]["source_column"]
        or experience["fold"] != "train"
    ):
        raise ValueError("Experience sampling requires the approved training profile.")

    active = tuple(
        sorted(
            (
                p
                for p in load_role_profiles()
                if p.partition == spec["role_profile_partition"] == "development"
            ),
            key=lambda p: p.id,
        )
    )
    expected_slots = {
        (family, level)
        for family in settings["role.family"]["weights"]
        for level in settings["role.level"]
    }
    if {(p.family, p.level) for p in active} != expected_slots:
        raise ValueError(
            "Development role profiles must cover every family and seniority slot."
        )
    release_profile = spec.get("release_profile", "release")
    release_source = spec["profiles"][release_profile]
    uses_evidence = release_source.get("from_evidence", False)
    uses_scenario_config = release_source.get("from_scenario_config", False)
    if uses_evidence == uses_scenario_config or (
        uses_scenario_config and "population.release" not in spec.get("overrides", {})
    ):
        raise ValueError(
            "A release population must explicitly use evidence or a versioned scenario config."
        )
    sizes = {
        release_profile: {
            "candidates": approved["candidates"],
            "vacancies": approved["vacancies"],
            "applications": approved["applications"],
            "fairness_pairs": settings["experiment.fairness"]["pair_count"],
        },
        "acceptance": spec["profiles"]["acceptance"],
    }
    accepted = sizes["acceptance"]
    if accepted.keys() != sizes[release_profile].keys() or any(
        not 0 < v < sizes[release_profile][k] for k, v in accepted.items()
    ):
        raise ValueError(
            "The acceptance profile must reserve smaller positive cohorts."
        )
    outcome_signal = spec.get("outcome_signal", {})
    if outcome_signal:
        weights = outcome_signal.get("weights", {})
        if (
            set(weights) != {"skill", "experience", "qualification"}
            or any(not isfinite(value) or value < 0 for value in weights.values())
            or not isclose(sum(weights.values()), 1.0)
            or not 0 < outcome_signal.get("half_range", 0) <= 1
            or not all(
                isfinite(outcome_signal.get(key, float("nan")))
                for key in (
                    "center",
                    "fallback_score",
                    "observed_evidence_loading",
                    "latent_ability_loading",
                    "residual_sd",
                )
            )
            or not 0 <= outcome_signal["fallback_score"] <= 1
            or outcome_signal["observed_evidence_loading"] < 0
            or outcome_signal["latent_ability_loading"] < 0
            or outcome_signal["residual_sd"] < 0
        ):
            raise ValueError("Invalid v2 professional-evidence outcome signal.")
    quality_path = (
        ROOT / spec.get("quality_labels", "data/config/quality_labels_v1.yml")
    ).resolve()
    if not quality_path.is_relative_to(ROOT) or not quality_path.is_file():
        raise ValueError("The quality-label config must be inside the repository.")
    fingerprints = {
        path.relative_to(ROOT).as_posix(): digest(path)
        for path in (
            config_path,
            quality_path,
            receipt,
            *paths.values(),
            Path(__file__),
        )
    }
    return GeneratorConfig(
        config_path,
        quality_path,
        spec["version"],
        approved["seed"],
        settings,
        outcome_signal,
        sizes,
        quota,
        active,
        experience,
        fingerprints,
    )


def seeded(config: GeneratorConfig, profile: str, domain: str) -> Random:
    return Random(f"{config.seed}:{config.version}:{profile}:{domain}")


def synthetic_id(config: GeneratorConfig, profile: str, kind: str, index: int) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            f"https://prism-ai.example/synthetic/{config.version}/{profile}/{config.seed}/{kind}/{index}",
        )
    )


def _partition_ids(
    config: GeneratorConfig, profile: str, kind: str
) -> dict[str, tuple[str, ...]]:
    count = config.sizes[profile][kind]
    ids = [synthetic_id(config, profile, kind, i) for i in range(count)]
    seeded(config, profile, f"split-{kind}").shuffle(ids)
    quotas = apportion(count, config.split_weights)
    ordered = {}
    first = 0
    for split in config.split_weights:
        end = first + quotas[split]
        ordered[split] = tuple(ids[first:end])
        first = end
    return ordered


def _members(config, ids, random):
    profiles = defaultdict(list)
    for row in config.active_profiles:
        profiles[row.family, row.level].append(row)
    families = apportion(len(ids), config.settings["role.family"]["weights"])
    chosen = []
    for family, total in families.items():
        for level, count in apportion(total, config.settings["role.level"]).items():
            chosen.extend(random.choice(profiles[family, level]) for _ in range(count))
    random.shuffle(chosen)
    return tuple(
        Member(identity, role) for identity, role in zip(ids, chosen, strict=True)
    )


def _by_family(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row.profile.family].append(row.identity)
    return groups


def _draw_pair(pool, openings, intensity, seen, cap, random):
    for _ in range(48):
        vacancy = random.choices(openings, cum_weights=intensity, k=1)[0]
        candidate = random.choice(pool)
        if len(seen[candidate]) < cap and vacancy not in seen[candidate]:
            return candidate, vacancy
    for candidate in pool:
        if len(seen[candidate]) < cap:
            for vacancy in openings:
                if vacancy not in seen[candidate]:
                    return candidate, vacancy
    raise ValueError("The application plan exhausted an eligible candidate pool.")


def _assign(config, candidates, vacancies, number, random):
    family = config.settings["role.family"]
    cap = config.settings["population.arrival"]["repeat_application_cap"]
    candidate_groups, vacancy_groups = _by_family(candidates), _by_family(vacancies)
    quotas = apportion(number, family["weights"])
    pairs = []
    seen = defaultdict(set)
    residual = {}
    for key, quota in quotas.items():
        people, openings = candidate_groups[key], vacancy_groups[key]
        if (
            not 0 < len(openings) <= len(people) <= quota
            or quota
            < Fraction(str(family["minimum_share_per_family_per_partition"])) * number
        ):
            raise ValueError(f"Too few eligible identities or applications for {key}.")
        for i, candidate in enumerate(people):
            vacancy = openings[i % len(openings)]
            seen[candidate].add(vacancy)
            pairs.append((candidate, vacancy))
        residual[key] = quota - len(people)

    cross_total = round(
        number * config.settings["candidate.mobility"]["cross_family_application_share"]
    )
    cross = apportion(cross_total, residual)
    for key, left in residual.items():
        openings = vacancy_groups[key]
        external = [
            identity
            for family_id, identities in candidate_groups.items()
            if family_id != key
            for identity in identities
        ]
        if cross[key] > left:
            raise ValueError(
                f"Cross-family assignments exceed remaining applications for {key}."
            )
        gamma = config.settings["population.arrival"]["applicant_volume_gamma_shape"]
        intensity = list(accumulate(random.gammavariate(gamma, 1.0) for _ in openings))
        scope = [True] * cross[key] + [False] * (left - cross[key])
        random.shuffle(scope)
        for outside in scope:
            candidate, vacancy = _draw_pair(
                external if outside else candidate_groups[key],
                openings,
                intensity,
                seen,
                cap,
                random,
            )
            seen[candidate].add(vacancy)
            pairs.append((candidate, vacancy))
    random.shuffle(pairs)
    return pairs


def freeze_population(config: GeneratorConfig, profile: str) -> Population:
    candidate_ids = _partition_ids(config, profile, "candidates")
    vacancy_ids = _partition_ids(config, profile, "vacancies")
    application_ids = _partition_ids(config, profile, "applications")
    splits = []
    for split in config.split_weights:
        candidates = _members(
            config,
            candidate_ids[split],
            seeded(config, profile, split + "-candidate-roles"),
        )
        vacancies = _members(
            config,
            vacancy_ids[split],
            seeded(config, profile, split + "-vacancy-roles"),
        )
        pairs = _assign(
            config,
            candidates,
            vacancies,
            len(application_ids[split]),
            seeded(config, profile, split + "-applications"),
        )
        assignments = tuple(
            Assignment(identity, *pair)
            for identity, pair in zip(application_ids[split], pairs, strict=True)
        )
        splits.append(SyntheticSplit(split, candidates, vacancies, assignments))
    audit = tuple(
        synthetic_id(config, profile, "fairness", i)
        for i in range(config.sizes[profile]["fairness_pairs"])
    )
    return Population(profile, tuple(splits), audit)


def draw_experience(
    config: GeneratorConfig, role: RoleProfile, random: Random
) -> ExperienceDraw:
    band = config.experience["bands"][role.level]
    low, high = role.experience_months
    histogram = [(month, n) for month, n in band["histogram"] if low <= month <= high]
    support = sum(n for _, n in histogram)
    if support < config.settings["experiment.smoothing"]["minimum_support"]:
        return ExperienceDraw(
            random.randint(low, high), support, "scenario_band_backoff"
        )
    months, counts = zip(*histogram, strict=True)
    return ExperienceDraw(
        random.choices(months, weights=counts, k=1)[0],
        support,
        "screening_train_seniority_band",
    )


def _digest_rows(rows):
    state = sha256()
    for row in rows:
        state.update(encode(row).encode("utf-8") + b"\n")
    return "sha256:" + state.hexdigest()


def verify_population(
    config: GeneratorConfig, population: Population
) -> dict[str, Any]:
    profile = population.profile
    sizes = config.sizes[profile]
    report = {}
    identities: set[str] = set()
    active = {item.id: item for item in config.active_profiles}
    if tuple(s.name for s in population.splits) != tuple(config.split_weights):
        raise ValueError("The population does not contain the declared partitions.")
    for split in population.splits:
        people = {member.identity: member.profile for member in split.candidates}
        openings = {member.identity: member.profile for member in split.vacancies}
        app_ids = {row.identity for row in split.assignments}
        rows = {
            "candidates": split.candidates,
            "vacancies": split.vacancies,
            "applications": split.assignments,
        }
        split_keys = people.keys() | openings.keys() | app_ids
        if len(split_keys) != sum(map(len, rows.values())) or identities & split_keys:
            raise ValueError(f"Colliding identities in {split.name}.")
        identities.update(split_keys)
        if any(
            active.get(role.id) != role
            for role in (*people.values(), *openings.values())
        ):
            raise ValueError(f"An unapproved role profile is present in {split.name}.")
        for name, items in rows.items():
            if len(items) != apportion(sizes[name], config.split_weights)[split.name]:
                raise ValueError(f"Invalid {name} quota in {split.name}.")
        for row in split.assignments:
            if row.candidate_id not in people or row.vacancy_id not in openings:
                raise ValueError(
                    f"An application in {split.name} crosses an entity partition."
                )
        pairs = {(row.candidate_id, row.vacancy_id) for row in split.assignments}
        if len(pairs) != len(split.assignments):
            raise ValueError(f"Duplicate candidate-vacancy pair in {split.name}.")
        candidate_load = Counter(candidate for candidate, _ in pairs)
        if (
            candidate_load.keys() != people.keys()
            or {vacancy for _, vacancy in pairs} != openings.keys()
        ):
            raise ValueError(f"An allocated entity is unused in {split.name}.")
        if (
            max(candidate_load.values())
            > config.settings["population.arrival"]["repeat_application_cap"]
        ):
            raise ValueError(
                f"A candidate exceeds the application cap in {split.name}."
            )
        family_counts = Counter(openings[v].family for _, v in pairs)
        if family_counts != apportion(
            len(pairs), config.settings["role.family"]["weights"]
        ):
            raise ValueError(f"An application family quota changed in {split.name}.")
        outside = sum(people[c].family != openings[v].family for c, v in pairs)
        if outside != round(
            len(pairs)
            * config.settings["candidate.mobility"]["cross_family_application_share"]
        ):
            raise ValueError(f"The cross-family quota changed in {split.name}.")
        report[split.name] = {
            "counts": {name: len(items) for name, items in rows.items()},
            "applications_by_family": dict(sorted(family_counts.items())),
            "cross_family_applications": outside,
            "maximum_applications_per_candidate": max(candidate_load.values()),
            "identity_sha256": {
                "candidates": _digest_rows(
                    (row.identity, row.profile.id) for row in split.candidates
                ),
                "vacancies": _digest_rows(
                    (row.identity, row.profile.id) for row in split.vacancies
                ),
                "applications": _digest_rows(
                    (row.identity, row.candidate_id, row.vacancy_id)
                    for row in split.assignments
                ),
            },
        }
    audit = set(population.fairness_pair_ids)
    if (
        len(audit) != len(population.fairness_pair_ids)
        or len(audit) != sizes["fairness_pairs"]
        or identities & audit
    ):
        raise ValueError("The fairness namespace is not isolated.")
    return {
        "version": config.version,
        "population_profile": profile,
        "seed": config.seed,
        "inputs": config.fingerprints,
        "partitions": report,
        "fairness": {
            "pairs": len(audit),
            "identity_sha256": _digest_rows(population.fairness_pair_ids),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile", choices=("release", "acceptance"), default="release"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    default = (
        RECEIPT
        if args.profile == "release"
        else ROOT / ".local/c3/population_acceptance.json"
    )
    path = (args.output or default).resolve()
    if not path.is_relative_to(ROOT):
        raise SystemExit("The population receipt must stay inside the repository.")
    if args.profile == "acceptance" and path == RECEIPT:
        raise SystemExit("The acceptance profile must use its own receipt path.")
    config = load_generator()
    result = verify_population(config, freeze_population(config, args.profile))
    content = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.check:
        if path.read_text(encoding="utf-8") != content:
            raise SystemExit(
                "The frozen population does not match the published receipt."
            )
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as out:
            out.write(content)
    counts = {
        name: rows["counts"]["applications"]
        for name, rows in result["partitions"].items()
    }
    print(
        f"Population {args.profile} verified: {counts}. Separate audit pairs: {result['fairness']['pairs']}."
    )


if __name__ == "__main__":
    main()
