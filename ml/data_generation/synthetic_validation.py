"""Check event order, evidence cutoffs and counterfactual isolation."""

from collections import Counter, defaultdict
from hashlib import sha256
from math import isclose

from ml.evaluation.quality import aggregate_quality

TERMINAL = {"employment_started", "application_rejected", "application_withdrawn"}
NEXT = {
    "application_received": {"first_contact"},
    "first_contact": {"screening_result"},
    "assessment_assigned": {"assessment_result"},
    "assessment_skipped": {"interview_scheduled", "application_rejected"},
    "interview_scheduled": {"interview_result"},
    "offer_sent": {"offer_accepted", "offer_declined"},
    "offer_accepted": {"offer_revoked", "employment_started"},
    "offer_declined": {"application_withdrawn"},
    "offer_revoked": {"application_withdrawn"},
}


def _successors(event):
    kind, result = event["event_type"], event["result"]
    if kind == "screening_result":
        return (
            {"assessment_assigned", "assessment_skipped"}
            if result == "passed"
            else {"application_rejected"}
        )
    if kind == "assessment_result":
        return (
            {"interview_scheduled", "application_rejected"}
            if result == "passed"
            else {"application_rejected"}
        )
    if kind == "interview_result":
        return (
            {"offer_sent", "application_rejected"}
            if result == "confirmed"
            else {"application_rejected"}
        )
    return NEXT.get(kind, set())


def _quality(row, prefix):
    return aggregate_quality(
        *(row.get(f"{prefix}_{suffix}") for suffix in ("P", "R12", "A", "V"))
    ).total


def _audit_offers(offers, events, applications, vacancies, cutoff):
    slots = defaultdict(Counter)
    for offer in offers:
        app_id = offer["application_id"]
        vacancy_id = applications[app_id]["vacancy_id"]
        timeline = events[app_id]
        by_type = {e["event_type"]: e for e in timeline}
        for field in ("sent", "accepted", "declined", "revoked"):
            event = by_type.get("offer_" + field)
            occurred = offer.get(field + "_at")
            available = offer.get(field + "_available_at")
            if (occurred is not None) != (event is not None) or (
                available is not None
            ) != (event is not None):
                raise ValueError("Offer timestamps must match recorded events.")
            if event and (
                occurred != event["occurred_at"]
                or available != event["available_at"]
                or available > cutoff
            ):
                raise ValueError("Offer evidence disagrees with the timeline.")
        slot = slots[vacancy_id]
        slot[offer["sent_available_at"]] += 1
        for action in ("declined", "revoked"):
            if when := offer.get(action + "_available_at"):
                slot[when] -= 1
        if (
            offer.get("accepted_at")
            and offer.get("declined_at")
            or offer.get("revoked_at")
            and not offer.get("accepted_at")
        ):
            raise ValueError("Inconsistent offer decisions.")
    for vacancy, changes in slots.items():
        occupied = 0
        for when in sorted(changes):
            occupied += changes[when]
            if not 0 <= occupied <= vacancies[vacancy]["headcount"]:
                raise ValueError("Offer activity exceeds vacancy capacity.")


def audit_partition(rows: dict, cutoff) -> dict:
    applications = {item["application_id"]: item for item in rows["applications"]}
    vacancies = {item["vacancy_id"]: item for item in rows["vacancies"]}
    candidates = {item["candidate_id"]: item for item in rows["candidates"]}
    snapshots = {item["application_id"]: item for item in rows["match_snapshots"]}
    labels = {item["application_id"]: item for item in rows["training_labels"]}
    observed = {item["application_id"]: item for item in rows["employment_outcomes"]}
    offer_by_id = {item["offer_id"]: item for item in rows["offers"]}
    events = defaultdict(list)
    for fact in rows["application_events"]:
        events[fact["application_id"]].append(fact)
    if (
        not applications.keys()
        == snapshots.keys()
        == events.keys()
        == labels.keys()
        == observed.keys()
    ):
        raise ValueError(
            "Application records, snapshots, events and outcomes must cover the same IDs."
        )
    if len(snapshots) != len(rows["match_snapshots"]):
        raise ValueError(
            "A generated application must have a single initial evidence snapshot."
        )
    if not set(candidates) == {
        app["candidate_id"] for app in applications.values()
    } or not set(vacancies) == {app["vacancy_id"] for app in applications.values()}:
        raise ValueError("Generated entities must be attached to applications.")

    last_vacancy_fact = {}
    stage_counts, terminal_counts, scenario_counts, score_counts = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    outcome_counts = Counter()
    hires = Counter()
    offers_by_app = Counter(item["application_id"] for item in rows["offers"])
    for aid, app in applications.items():
        vacancy_id = app["vacancy_id"]
        opening = vacancies[vacancy_id]
        candidate = candidates[app["candidate_id"]]
        snapshot = snapshots[aid]
        if (
            not max(opening["available_at"], candidate["available_at"])
            <= app["applied_at"]
            <= app["available_at"]
            <= cutoff
        ):
            raise ValueError("Application facts are outside their evidence window.")
        if (
            snapshot["cutoff_at"] != app["available_at"]
            or not snapshot["cutoff_at"] <= snapshot["available_at"] <= cutoff
        ):
            raise ValueError(
                "Initial match snapshot is not aligned with the application."
            )
        timeline = sorted(events[aid], key=lambda row: row["sequence"])
        if (
            timeline[0]["event_type"] != "application_received"
            or timeline[0]["occurred_at"] != app["applied_at"]
        ):
            raise ValueError("Missing or inconsistent application entry event.")
        previous = None
        for index, fact in enumerate(timeline, 1):
            if (
                fact["sequence"] != index
                or not fact["occurred_at"] <= fact["available_at"] <= cutoff
            ):
                raise ValueError("Invalid generated event record or availability.")
            if previous and (
                fact["occurred_at"] < previous["available_at"]
                or fact["event_type"] not in _successors(previous)
            ):
                raise ValueError(
                    "A generated transition precedes its evidence or skips a stage."
                )
            kind = fact["event_type"]
            stage_counts[kind] += 1
            score_counts[fact["score_state"]] += 1
            if kind == "assessment_skipped" and (
                fact.get("score") is not None or fact["score_state"] != "not_applicable"
            ):
                raise ValueError("Skipped assessment must not expose a score.")
            if fact.get("result") == "no_show" and (
                fact.get("score") is not None or fact["score_state"] != "not_reached"
            ):
                raise ValueError("Missing stage attendance cannot create a score.")
            previous = fact
        last = timeline[-1]
        last_vacancy_fact[vacancy_id] = max(
            last["available_at"],
            last_vacancy_fact.get(vacancy_id, opening["available_at"]),
        )
        terminal_counts[
            last["event_type"] if last["event_type"] in TERMINAL else "in_progress"
        ] += 1

        label = labels[aid]
        outcome = observed[aid]
        hired = last["event_type"] == "employment_started"
        hires[vacancy_id] += hired
        scenario_counts[label["generator_scenario"]] += 1
        if (
            label["hire_decision"] != hired
            or (outcome.get("start_at") is not None) != hired
        ):
            raise ValueError("Hire label and observed start disagree.")
        if label["as_of"] != cutoff or outcome["as_of"] != cutoff:
            raise ValueError("Outcomes must share the declared release cutoff.")
        if offers_by_app[aid] != sum(f["event_type"] == "offer_sent" for f in timeline):
            raise ValueError("Generated offer record is incomplete.")
        if hired:
            offer = offer_by_id.get(outcome.get("accepted_offer_id"))
            if (
                not offer
                or offer["application_id"] != aid
                or offer.get("accepted_at") is None
                or (outcome["start_at"], outcome["start_available_at"])
                != (last["occurred_at"], last["available_at"])
            ):
                raise ValueError(
                    "Employment start must match a confirmed event and accepted offer."
                )
        elif any(
            value is not None
            for key, value in outcome.items()
            if key not in {"application_id", "partition", "as_of", "accepted_offer_id"}
        ):
            raise ValueError(
                "Applications without starts cannot have measured employment outcomes."
            )
        if not isclose(
            label["potential_Q"], _quality(label, "potential"), abs_tol=1e-12
        ):
            raise ValueError(
                "Potential outcomes have inconsistent quality aggregation."
            )
        if outcome.get("observed_Q") != _quality(outcome, "observed"):
            raise ValueError("Observed outcomes have inconsistent quality aggregation.")
        for target in ("P", "R12", "A", "V", "Q"):
            if outcome.get("observed_" + target) is not None:
                outcome_counts[target] += 1

    if any(row["available_at"] > cutoff for row in rows["vacancy_cost_events"]):
        raise ValueError("A cost is recorded after the release date.")
    if not set(vacancies).issubset(
        {
            row["vacancy_id"]
            for row in rows["vacancy_cost_events"]
            if row["expense_type"] == "posting"
        }
    ):
        raise ValueError("Posting costs must cover every vacancy.")
    statuses = Counter()
    for vid, vacancy in vacancies.items():
        closed = vacancy.get("close_available_at")
        if closed is not None:
            if not last_vacancy_fact[vid] <= closed <= cutoff:
                raise ValueError("Vacancy is closed outside its observable lifecycle.")
            if (vacancy.get("close_status") == "filled") != (
                hires[vid] == vacancy["headcount"]
            ):
                raise ValueError(
                    "Vacancy fill status differs from confirmed headcount."
                )
        complete = vacancy.get("costs_coverage_available_at")
        if complete is not None and (
            closed is None or not closed <= complete <= cutoff
        ):
            raise ValueError("Vacancy cost coverage is outside its closed cohort.")
        statuses[vacancy.get("close_status") or "open"] += 1
    _audit_offers(rows["offers"], events, applications, vacancies, cutoff)
    return {
        "stage_events": dict(stage_counts),
        "terminal_states": dict(terminal_counts),
        "scenario_counts": dict(scenario_counts),
        "score_availability": dict(score_counts),
        "observed_labels": {
            target: outcome_counts[target] for target in ("P", "R12", "A", "V", "Q")
        },
        "vacancy_states": dict(statuses),
        "matched_scores": sum(
            item.get("match_score") is not None for item in snapshots.values()
        ),
        "unique_applications": len(applications),
    }


def audit_fairness(rows: list[dict], expected_pairs: int) -> dict:
    pairs = defaultdict(list)
    for row in rows:
        pairs[row["pair_id"]].append(row)
    if len(pairs) != expected_pairs:
        raise ValueError("The audit population does not match the reserved pair count.")
    for items in pairs.values():
        if len(items) != 2 or {row["variant"] for row in items} != {0, 1}:
            raise ValueError("Every audit pair requires both variants.")
        base, protected = [], []
        for row in items:
            text, delimiter, note = row["controlled_text"].rpartition("\n")
            signature = "sha256:" + sha256(text.encode("utf-8")).hexdigest()
            if (
                not delimiter
                or note != f"Возраст — {row['changed_value']} лет."
                or row["changed_attribute"] != "age"
                or signature != row["professional_signature"]
            ):
                raise ValueError(
                    "An audit profile lacks a controlled protected attribute or matching professional facts."
                )
            base.append((text, row["scenario_key"]))
            protected.append(row["changed_value"])
        if base[0] != base[1] or protected[0] == protected[1]:
            raise ValueError("An audit pair changes more or less than one attribute.")
    return {"pairs": len(pairs), "variants": len(rows), "changed_attribute": "age"}
