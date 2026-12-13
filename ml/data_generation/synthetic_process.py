"""Simulate causal recruitment stages and capacity-constrained offers."""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from random import Random

from ml.data_generation.synthetic_people import (
    Candidate,
    Vacancy,
    linked_id,
    probability,
)
from ml.data_generation.synthetic_population import (
    Assignment,
    GeneratorConfig,
    SyntheticSplit,
    seeded,
)
from ml.evaluation.definitions import Fact
from ml.evaluation.matching import (
    EvidenceState,
    RequirementEvidence,
    experience_score,
    match_index,
    text_score,
)
from ml.evaluation.quality import clip


@dataclass(slots=True)
class Application:
    assignment: Assignment
    candidate: Candidate
    vacancy: Vacancy
    partition: str
    rng: Random
    cutoff: datetime
    fit: float
    row: dict
    match: dict
    events: list[dict] = field(default_factory=list)
    expenses: list[dict] = field(default_factory=list)
    offer: dict | None = None
    accepted_id: str | None = None
    start: Fact | None = None
    pending: bool = False

    def append(
        self,
        schema: dict,
        kind: str,
        when: datetime,
        *,
        result: str | None = None,
        score: float | None = None,
        state: str = "not_applicable",
    ) -> Fact | None:
        # Allow confirmation to lag the event by up to one working shift.
        available = (
            when
            if kind == "application_received"
            else when + timedelta(minutes=self.rng.randrange(361))
        )
        if available > self.cutoff:
            self.pending = True
            return None
        seq = len(self.events) + 1
        self.events.append(
            {
                "event_id": linked_id(self.assignment.identity, f"event:{seq}"),
                "application_id": self.assignment.identity,
                "partition": self.partition,
                "sequence": seq,
                "event_type": kind,
                "stage": schema["event_stages"][kind],
                "occurred_at": when,
                "available_at": available,
                "result": result,
                "score": score,
                "score_state": "observed" if score is not None else state,
            }
        )
        return Fact(when, available)

    def expense(self, config: GeneratorConfig, kind: str, moment: Fact) -> None:
        costs = config.settings["economics.costs"]
        half = sum(self.vacancy.member.profile.gross_monthly_rub) * 50
        ratio = self.vacancy.midpoint_minor / half
        amount = round(self.rng.uniform(*costs[f"{kind}_cost_rub"]) * ratio * 100)
        self.expenses.append(
            expense_row(
                linked_id(self.assignment.identity, f"expense:{kind}"),
                self.vacancy.member.identity,
                self.partition,
                kind,
                moment,
                amount,
                self.assignment.identity,
            )
        )


@dataclass(frozen=True, slots=True)
class OfferReady:
    application: Application
    earliest: datetime


def expense_row(identity, vacancy, split, kind, fact, amount, app=None):
    return {
        "expense_id": identity,
        "vacancy_id": vacancy,
        "application_id": app,
        "partition": split,
        "incurred_at": fact.occurred_at,
        "available_at": fact.available_at,
        "expense_type": kind,
        "amount_minor": amount,
        "currency": "RUB",
        "rub_amount_minor": amount,
    }


def _evidence(candidate: Candidate, vacancy: Vacancy, cutoff: datetime) -> dict:
    qualifications = []
    skills = []
    months = next(
        (
            r["required_months"]
            for r in vacancy.requirements
            if r["kind"] == "experience"
        ),
        None,
    )
    same_family = candidate.member.profile.family == vacancy.member.profile.family
    relevant = candidate.row["relevant_experience_months"] if same_family else None
    experience = experience_score(months, relevant)
    for requirement in vacancy.requirements:
        skill = requirement["requirement_id"]
        kind = requirement["kind"]
        if kind == "skill":
            state = candidate.skills.get(skill, EvidenceState.NEEDS_VERIFICATION)
            skills.append(
                RequirementEvidence(
                    skill, state, requirement["weight"], requirement["mandatory"]
                )
            )
        if kind == "education":
            state = (
                EvidenceState.NEEDS_VERIFICATION
                if candidate.qualification is None
                else (
                    EvidenceState.CONFIRMED
                    if candidate.qualification
                    else EvidenceState.MISMATCH
                )
            )
            qualifications.append(
                RequirementEvidence(
                    skill, state, requirement["weight"], requirement["mandatory"]
                )
            )
    matched = match_index(
        skills=skills,
        qualifications=qualifications,
        experience=experience,
        text=text_score(True, candidate.vector, vacancy.vector),
    )
    mandatory = [item.state for item in matched.mandatory]
    if months:
        if experience.value is None:
            mandatory.append(EvidenceState.NEEDS_VERIFICATION)
        elif experience.value >= 1:
            mandatory.append(EvidenceState.CONFIRMED)
        else:
            mandatory.append(
                EvidenceState.PARTIAL
                if experience.value > 0
                else EvidenceState.MISMATCH
            )
    priority = (
        EvidenceState.MISMATCH,
        EvidenceState.NEEDS_VERIFICATION,
        EvidenceState.PARTIAL,
        EvidenceState.CONFIRMED,
    )
    return {
        "candidate_document_id": candidate.document["document_id"],
        "vacancy_document_id": vacancy.document["document_id"],
        "requirement_version": 1,
        "cutoff_at": cutoff,
        "available_at": cutoff,
        **{f"{key}_score": score.value for key, score in matched.components.items()},
        "match_score": matched.index.value,
        "mandatory_evidence": next(
            (state.value for state in priority if state in mandatory), "not_applicable"
        ),
    }


def _person_applies(config, assignment, candidate, vacancy, split, cutoff, rng):
    settings = config.settings
    start = vacancy.row["opened_at"]
    horizon = min(cutoff, vacancy.intake_end) - start
    observed_at = start + horizon * rng.random()
    mix = settings["funnel.channel"]
    channel = (
        "sourcing"
        if candidate.scenario == "source_shift"
        else rng.choices(list(mix), weights=list(mix.values()), k=1)[0]
    )
    identity = assignment.identity
    evidence = _evidence(candidate, vacancy, observed_at)
    ability = settings["candidate.ability"]
    if config.outcome_signal:
        signal = config.outcome_signal
        weights = signal["weights"]
        available = {
            name: evidence[f"{name}_score"]
            for name in weights
            if evidence[f"{name}_score"] is not None
        }
        weight_sum = sum(weights[name] for name in available)
        if weight_sum:
            evidence_mean = (
                sum(weights[name] * available[name] for name in available) / weight_sum
            )
        else:
            evidence_mean = signal["fallback_score"]
        normalized_evidence = (evidence_mean - signal["center"]) / signal["half_range"]
        fit = (
            signal["observed_evidence_loading"] * normalized_evidence
            + signal["latent_ability_loading"] * candidate.ability
            + rng.gauss(0, signal["residual_sd"])
        )
    else:
        subordinate = rng.gauss(0, ability["role_residual_sd"])
        fit = candidate.ability + subordinate
    if candidate.member.profile.family != vacancy.member.profile.family:
        fit -= ability["role_residual_sd"]
    app = dict(
        application_id=identity,
        partition=split,
        candidate_id=assignment.candidate_id,
        vacancy_id=assignment.vacancy_id,
        applied_at=observed_at,
        available_at=observed_at,
        channel=channel,
    )
    snapshot = dict(
        evidence,
        snapshot_id=linked_id(identity, "match"),
        application_id=identity,
        partition=split,
    )
    return Application(
        assignment, candidate, vacancy, split, rng, cutoff, fit, app, snapshot
    )


def _delay(app, settings, preceding, stage):
    limits = settings["funnel.stage_delays"][stage]
    return preceding.available_at + timedelta(days=app.rng.randint(*limits))


def _reject(app, schema, previous):
    app.append(schema, "application_rejected", previous.available_at, result="rejected")


def _screen(app, config, schema):
    settings, rng = config.settings, app.rng
    received = app.append(
        schema, "application_received", app.row["applied_at"], result="confirmed"
    )
    contact = app.append(
        schema,
        "first_contact",
        _delay(app, settings, received, "applied_to_contact"),
        result="confirmed",
    )
    if contact is None:
        return None
    weights = settings["funnel.screen"]
    fitted = 0.0
    missing = False
    for key in ("skill", "experience"):
        value = app.match[f"{key}_score"]
        if value is None:
            missing = True
        else:
            fitted += weights[f"{key}_logit_coefficient"] * (value - 0.5)
    if missing:
        fitted += weights["missing_evidence_logit_coefficient"]
    # Screening can react to a noisy lexical signal without treating it as proof.
    lexical = app.match["text_score"]
    if lexical is not None:
        noise = settings["match.noise"]
        fitted += rng.gauss(lexical - 0.5, noise["text_residual_sd"])
        if app.candidate.scenario == "misleading_keywords":
            fitted += noise["false_keyword_score_delta"]
    if (
        app.candidate.scenario == "bias_audit_scenario"
        and app.row["channel"] == "referral"
    ):
        fitted += weights["skill_logit_coefficient"]
    if app.candidate.scenario == "role_complexity":
        fitted -= weights["skill_logit_coefficient"] / 2
    advanced = rng.random() < probability(weights["base_probability"], fitted)
    review = app.append(
        schema,
        "screening_result",
        _delay(app, settings, contact, "contact_to_screen"),
        result="passed" if advanced else "failed",
    )
    if review is not None:
        app.expense(config, "screening", review)
        if not advanced:
            _reject(app, schema, review)
    return review if advanced else None


def _assessment(app, config, schema, review) -> tuple[Fact | None, float | None]:
    settings, rng = config.settings, app.rng
    stage = settings["funnel.assessment"]
    if rng.random() >= stage["assigned_share"]:
        return app.append(
            schema, "assessment_skipped", review.available_at, result="skipped"
        ), None
    assigned = app.append(
        schema,
        "assessment_assigned",
        review.available_at,
        result="advanced",
        state="not_reached",
    )
    if assigned is None:
        return None, None
    complete = rng.random() < stage["completion_probability"]
    score = (
        clip(
            rng.gauss(
                stage["score_center"] + app.fit * stage["score_residual_sd"],
                stage["score_residual_sd"],
            )
        )
        if complete
        else None
    )
    passed = score is not None and score >= 0.5
    result = "passed" if passed else ("failed" if complete else "no_show")
    exam = app.append(
        schema,
        "assessment_result",
        _delay(app, settings, assigned, "assessment"),
        result=result,
        score=score,
        state="not_reached",
    )
    if exam:
        app.expense(config, "assessment", exam)
        if not passed:
            _reject(app, schema, exam)
    return (exam, score) if passed else (None, None)


def _interview(app, config, schema, assessment, score) -> OfferReady | None:
    settings, rng = config.settings, app.rng
    stage = settings["funnel.interview"]
    shift = (
        0.0 if score is None else (score - 0.5) * stage["assessment_logit_coefficient"]
    )
    if rng.random() >= probability(stage["base_probability"], shift):
        _reject(app, schema, assessment)
        return None
    invite = app.append(
        schema,
        "interview_scheduled",
        assessment.available_at,
        result="advanced",
        state="not_reached",
    )
    if invite is None:
        return None
    showed = rng.random() < stage["show_probability"]
    signal = (
        clip(
            rng.gauss(
                stage["score_center"] + app.fit * stage["score_residual_sd"],
                stage["score_residual_sd"],
            )
        )
        if showed
        else None
    )
    interview = app.append(
        schema,
        "interview_result",
        _delay(app, settings, invite, "interview"),
        result="confirmed" if showed else "no_show",
        score=signal,
        state="not_reached",
    )
    if interview is None:
        return None
    app.expense(config, "interview", interview)
    offer = settings["funnel.offer"]
    slope = (
        0.0 if signal is None else (signal - 0.5) * offer["interview_logit_coefficient"]
    )
    if score is not None:
        slope += (score - 0.5) * offer["assessment_logit_coefficient"]
    if not showed or rng.random() >= probability(offer["base_probability"], slope):
        _reject(app, schema, interview)
        return None
    return OfferReady(app, _delay(app, settings, interview, "offer"))


def application_progress(
    config,
    schema,
    split: SyntheticSplit,
    people,
    vacancies,
    cutoff,
    profile,
    progress=None,
):
    apps = {}
    queues = {vacancy_id: [] for vacancy_id in vacancies}
    for index, item in enumerate(split.assignments, start=1):
        rng = seeded(config, profile, item.identity + ":application")
        app = _person_applies(
            config,
            item,
            people[item.candidate_id],
            vacancies[item.vacancy_id],
            split.name,
            cutoff,
            rng,
        )
        apps[item.identity] = app
        review = _screen(app, config, schema)
        if review is not None:
            assessment, score = _assessment(app, config, schema, review)
            if assessment is not None:
                ready = _interview(app, config, schema, assessment, score)
                if ready is not None:
                    queues[item.vacancy_id].append(ready)
        if progress is not None and (
            index % 500 == 0 or index == len(split.assignments)
        ):
            progress(index, len(split.assignments))
    return apps, queues


def start_delay(quantiles: dict, target: int, cap: int, rng: Random) -> int:
    """Sample the frozen HRMD shape, rescaled to the reviewed scenario median."""
    points = sorted((int(k) / 100, v) for k, v in quantiles.items())
    p = rng.random()
    index = bisect_right([left for left, _ in points], p)
    if index == 0:
        value = points[0][1]
    else:
        low, a = points[index - 1]
        high, b = points[index]
        value = a + (b - a) * (p - low) / (high - low)
    return min(cap, max(0, round(value * target / quantiles["50"])))


def _offer(
    app: Application, send_at: datetime, config, schema, quantiles
) -> tuple[datetime | None, bool]:
    settings, rng = config.settings, app.rng
    sent = app.append(schema, "offer_sent", send_at, result="advanced")
    if sent is None:
        return None, False
    app.expense(config, "offer_admin", sent)
    offer_id = linked_id(app.assignment.identity, "offer")
    salary = app.vacancy.midpoint_minor
    app.offer = {
        "offer_id": offer_id,
        "application_id": app.assignment.identity,
        "partition": app.partition,
        "sent_at": sent.occurred_at,
        "sent_available_at": sent.available_at,
        "salary_minor": salary,
        "salary_currency": "RUB",
    }
    decision_at = _delay(app, settings, sent, "acceptance")
    acceptance = settings["funnel.accept"]
    pay_gap = (salary - app.candidate.row["salary_expectation_minor"]) / salary
    shift = pay_gap * acceptance["pay_gap_logit_coefficient"]
    if rng.random() < settings["candidate.mobility"]["cross_family_application_share"]:
        shift += acceptance["competing_offer_logit_coefficient"]
    if rng.random() >= probability(acceptance["base_probability"], shift):
        declined = app.append(schema, "offer_declined", decision_at, result="withdrawn")
        if declined is None:
            return None, False
        app.offer.update(
            declined_at=declined.occurred_at,
            declined_available_at=declined.available_at,
        )
        app.append(
            schema, "application_withdrawn", declined.available_at, result="withdrawn"
        )
        return declined.available_at, False

    accepted = app.append(schema, "offer_accepted", decision_at, result="confirmed")
    if accepted is None:
        return None, False
    app.accepted_id = offer_id
    app.offer.update(
        accepted_at=accepted.occurred_at, accepted_available_at=accepted.available_at
    )
    start_cfg = settings["funnel.start"]
    delay_cfg = settings["funnel.start_delay"]
    draw = start_delay(
        quantiles,
        delay_cfg["simulation_median_days"],
        delay_cfg["simulation_max_days"],
        rng,
    )
    delay = max(draw, app.candidate.available_in_days)
    pending_start = accepted.available_at + timedelta(days=delay)
    if (
        rng.random() < start_cfg["withdrawal_before_start_share"]
        or rng.random() >= start_cfg["base_start_probability"]
    ):
        ended = app.append(
            schema,
            "offer_revoked",
            accepted.available_at + timedelta(days=delay // 2),
            result="withdrawn",
        )
        if ended is None:
            return None, False
        app.offer.update(
            revoked_at=ended.occurred_at, revoked_available_at=ended.available_at
        )
        app.append(
            schema, "application_withdrawn", ended.available_at, result="withdrawn"
        )
        return ended.available_at, False

    app.start = app.append(
        schema, "employment_started", pending_start, result="confirmed"
    )
    return (app.start.available_at, True) if app.start else (None, False)


def schedule_offers(
    config, schema, vacancy: Vacancy, queue: list[OfferReady], quantiles: dict
) -> None:
    # A slot is unavailable until its last decision is confirmed.
    open_slots = [vacancy.row["available_at"]] * vacancy.row["headcount"]
    reserved = 0
    confirmed_starts = []
    for ready in sorted(
        queue, key=lambda item: (item.earliest, item.application.assignment.identity)
    ):
        app = ready.application
        if not open_slots:
            if reserved:
                app.pending = True
            else:
                app.append(
                    schema,
                    "application_rejected",
                    max(ready.earliest, *confirmed_starts),
                    result="rejected",
                )
            continue
        slot = min(open_slots)
        open_slots.remove(slot)
        next_open, started = _offer(
            app, max(ready.earliest, slot), config, schema, quantiles
        )
        if started:
            confirmed_starts.append(next_open)
        elif next_open is None:
            reserved += 1
        else:
            open_slots.append(next_open)
