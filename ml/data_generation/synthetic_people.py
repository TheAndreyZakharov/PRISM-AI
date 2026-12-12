"""Generate observable candidate and vacancy facts before the application timeline."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import exp, log
from random import Random
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from ml.data_generation.engineering_profiles import SKILL_CONFIG, RoleProfile, read_yaml
from ml.data_generation.synthetic_population import (
    GeneratorConfig,
    Member,
    draw_experience,
)
from ml.data_generation.synthetic_text import (
    VARIANT_COUNT,
    lexical_vector,
    resume_text,
    typo,
    vacancy_text,
)
from ml.evaluation.matching import EvidenceState


@dataclass(frozen=True, slots=True)
class Candidate:
    member: Member
    row: dict
    document: dict
    skills: dict[str, EvidenceState]
    qualification: bool | None
    ability: float
    vector: list[float] | None
    scenario: str
    available_in_days: int
    experience_basis: str
    experience_support: int


@dataclass(frozen=True, slots=True)
class Vacancy:
    member: Member
    row: dict
    document: dict
    requirements: list[dict]
    intake_end: datetime
    vector: list[float]
    midpoint_minor: int


def linked_id(parent: str, purpose: str) -> str:
    return str(uuid5(UUID(parent), purpose))


def probability(base: float, shift: float) -> float:
    log_odds = log(base / (1 - base)) + max(-40.0, min(shift, 40.0))
    return 1 / (1 + exp(-log_odds))


def generation_window(config: GeneratorConfig) -> tuple[datetime, datetime]:
    zone = ZoneInfo("Europe/Moscow")
    end = date.fromisoformat(
        config.settings["employment.observation"]["observation_cutoff"]
    )
    span = config.settings["population.arrival"]["opening_span_days"]
    return (
        datetime.combine(end - timedelta(days=span - 1), time.min, zone),
        datetime.combine(end, time.max, zone),
    )


def _document(identity, split, owner, kind, text, available):
    return {
        "document_id": linked_id(identity, kind),
        "partition": split,
        owner: identity,
        "version": 1,
        "available_at": available,
        "document_type": kind,
        "language": "ru",
        "text": text,
        "text_state": "present" if text is not None else "unknown",
    }


def _skills(
    role: RoleProfile,
    terms: dict,
    settings: dict,
    rng: Random,
    ability: float,
    scenario: str,
) -> tuple[dict[str, EvidenceState], list[str]]:
    main = role.required["skill"]
    required = settings["candidate.qualification"]
    noise = settings["text.missingness"]
    chance = probability(required["role_skill_evidence_base"], ability)
    if scenario == "scarce_skills":
        chance /= 2
    phrases, evidence = [], {}
    for skill in (main, *sorted(role.preferred)):
        term = terms[skill]
        word = (
            rng.choice(term["aliases"])
            if rng.random() < required["verified_equivalent_share"]
            else term["name"]
        )
        if skill == main and (
            scenario == "misleading_keywords"
            or rng.random() < noise["wrong_context_share"]
        ):
            state, phrase = (
                EvidenceState.MISMATCH,
                f"Знакомился с упоминаниями «{word}» при согласовании чужих работ",
            )
        elif rng.random() < chance:
            state, phrase = (
                EvidenceState.CONFIRMED,
                f"Самостоятельная работа — {word.lower()}",
            )
        elif rng.random() < chance:
            state, phrase = (
                EvidenceState.PARTIAL,
                f"Работа под проверкой наставника — {word.lower()}",
            )
        elif rng.random() < 0.5:
            state, phrase = (
                EvidenceState.MISMATCH,
                f"Практического опыта по направлению «{word}» нет",
            )
        else:
            state, phrase = (
                EvidenceState.NEEDS_VERIFICATION,
                f"Знаком с направлением «{word}», сведения о проектах уточняются",
            )
        phrases.append(
            typo(phrase, rng) if rng.random() < noise["typo_variant_share"] else phrase
        )
        evidence[skill] = state
    return evidence, phrases


def candidates(
    config: GeneratorConfig, members: tuple[Member, ...], split: str, rng: Random
) -> dict[str, Candidate]:
    settings = config.settings
    origin, _ = generation_window(config)
    scenario_weights = settings["experiment.scenarios"]
    terms = read_yaml(SKILL_CONFIG)["terms"]
    templates = settings["text.variants"]
    if not templates["min_variants"] <= VARIANT_COUNT <= templates["max_variants"]:
        raise ValueError("Synthetic template variants are outside the reviewed bounds.")
    indexes: Counter[str] = Counter()
    result = {}
    for member in members:
        role = member.profile
        scenario = rng.choices(
            list(scenario_weights), weights=list(scenario_weights.values()), k=1
        )[0]
        ability_cfg = settings["candidate.ability"]
        ability = rng.gauss(
            ability_cfg["candidate_fit_mean"], ability_cfg["candidate_fit_sd"]
        )
        draw = draw_experience(config, role, rng)
        total = draw.months
        relevant = round(
            total
            * rng.uniform(
                *settings["candidate.qualification"]["relevant_experience_share_bounds"]
            )
        )
        missing = settings["text.missingness"]
        if (
            rng.random() < missing["missing_employment_dates"]
            or scenario == "incomplete_documents"
        ):
            total = relevant = None
        qualification = (
            None
            if rng.random() < missing["missing_qualification_proof"]
            else rng.random()
            < settings["candidate.qualification"]["qualification_evidence_base"]
        )
        evidence, phrases = _skills(role, terms, settings, rng, ability, scenario)
        variant = indexes[role.id] % VARIANT_COUNT
        indexes[role.id] += 1
        text = (
            None
            if rng.random() < missing["missing_resume_text"]
            else resume_text(role, variant, phrases, relevant, qualification)
        )
        if text is None:
            evidence = {skill: EvidenceState.NEEDS_VERIFICATION for skill in evidence}
        midpoint = sum(role.gross_monthly_rub) / 2
        expectation = round(
            midpoint
            * rng.uniform(
                *settings["candidate.mobility"]["expected_pay_to_role_midpoint"]
            )
            * 100
        )
        identity = member.identity
        row = {
            "candidate_id": identity,
            "partition": split,
            "available_at": origin,
            "role_family": role.family,
            "seniority": role.level,
            "region": role.region,
            "total_experience_months": total,
            "relevant_experience_months": relevant,
            "qualification_codes": None
            if qualification is None
            else (["technical_education"] if qualification else []),
            "salary_expectation_minor": expectation,
            "salary_currency": "RUB",
        }
        result[identity] = Candidate(
            member,
            row,
            _document(identity, split, "candidate_id", "resume", text, origin),
            evidence,
            qualification,
            ability,
            lexical_vector(text),
            scenario,
            rng.randint(*settings["candidate.mobility"]["availability_delay_days"]),
            draw.basis,
            draw.support,
        )
    return result


def vacancies(
    config: GeneratorConfig, members: tuple[Member, ...], split: str, rng: Random
) -> dict[str, Vacancy]:
    settings = config.settings
    origin, cutoff = generation_window(config)
    arrival = settings["population.arrival"]
    weights = settings["role.requirements"]
    capacity = settings["funnel.capacity"]
    terms = read_yaml(SKILL_CONFIG)["terms"]
    variants: Counter[str] = Counter()
    result = {}
    for member in members:
        role, identity = member.profile, member.identity
        opened = origin + timedelta(
            days=rng.randrange(arrival["opening_span_days"]), hours=9
        )
        intake_end = opened + timedelta(
            days=rng.randint(
                arrival["min_time_open_days"], arrival["max_time_open_days"]
            )
        )
        pay_lo, pay_hi = role.gross_monthly_rub
        midpoint = (pay_lo + pay_hi) / 2
        center = rng.triangular(pay_lo, pay_hi, midpoint)
        low = round((pay_lo + center) * 50)
        high = round((pay_hi + center) * 50)
        mandatory = role.required["skill"]
        common = {
            "vacancy_id": identity,
            "partition": split,
            "version": 1,
            "available_at": opened,
        }
        requirements = [
            dict(
                common,
                requirement_id=mandatory,
                kind="skill",
                description=terms[mandatory]["name"],
                mandatory=True,
                weight=weights["mandatory_weight_share"],
            )
        ]
        preferred = sorted(role.preferred)
        for skill in preferred:
            requirements.append(
                dict(
                    common,
                    requirement_id=skill,
                    kind="skill",
                    description=terms[skill]["name"],
                    mandatory=False,
                    weight=(1 - weights["mandatory_weight_share"]) / len(preferred),
                )
            )
        months = role.experience_months[0]
        if months:
            requirements.append(
                dict(
                    common,
                    requirement_id="relevant_experience",
                    kind="experience",
                    description=f"Релевантный стаж от {months} мес.",
                    mandatory=True,
                    weight=1.0,
                    required_months=months,
                )
            )
        requirements.append(
            dict(
                common,
                requirement_id="technical_education",
                kind="education",
                description=role.education["text"],
                mandatory=role.education["status"] == "scenario_required",
                weight=1.0,
            )
        )
        variant = variants[role.id] % VARIANT_COUNT
        variants[role.id] += 1
        text = vacancy_text(role, variant, terms[mandatory]["name"], months)
        row = {
            "vacancy_id": identity,
            "partition": split,
            "available_at": opened,
            "opened_at": opened,
            "role_profile_id": role.id,
            "role_family": role.family,
            "role_track": role.track,
            "seniority": role.level,
            "region": role.region,
            "title": role.title,
            "salary_min_minor": low,
            "salary_max_minor": high,
            "salary_currency": "RUB",
            "headcount": rng.choices(
                capacity["headcount_choices"], weights=capacity["shares"], k=1
            )[0],
        }
        result[identity] = Vacancy(
            member,
            row,
            _document(identity, split, "vacancy_id", "vacancy", text, opened),
            requirements,
            intake_end,
            lexical_vector(text),
            round(center * 100),
        )
        if opened > cutoff:
            raise ValueError("Vacancy is outside the declared generation window.")
    return result
