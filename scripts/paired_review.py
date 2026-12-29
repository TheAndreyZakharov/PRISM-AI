"""Reproduce the paired synthetic review without retraining or changing release gates."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import ValidationError

from ml.artifact_io import digest
from services.api.applications import StageCommand
from services.api.matching import _criterion_state

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/synthetic/v2"
REPORT = ROOT / "reports/product/paired-review"
PREDICTIONS = ROOT / ".local/d5/synthetic-v2-candidate/test-predictions.npz"
KEYS = ["role_family", "mandatory_evidence"]
STATES = ["confirmed", "partial", "mismatch", "needs_verification"]


def read(split, table, *columns):
    entry = json.loads((DATA / "manifest.json").read_text())["files"][split][table]
    source = DATA / entry["path"]
    if digest(source) != entry["sha256"]:
        raise ValueError(f"Changed input: {source}")
    return pd.read_parquet(source, columns=list(columns))


def cases(split):
    applications = read(
        split, "applications", "application_id", "vacancy_id", "candidate_id"
    )
    roles = read(split, "vacancies", "vacancy_id", "role_family", "title")
    evidence = read(
        split,
        "match_snapshots",
        "application_id",
        "mandatory_evidence",
        "candidate_document_id",
    )
    return applications.merge(roles, on="vacancy_id", validate="m:1").merge(
        evidence, on="application_id", validate="1:1"
    )


def select(frame):
    chosen = []
    candidates = set()
    vacancies = set()
    for family in sorted(frame.role_family.unique()):
        for state in STATES:
            bucket = frame.loc[
                (frame.role_family == family)
                & (frame.mandatory_evidence == state)
                & ~frame.candidate_id.isin(candidates)
                & ~frame.vacancy_id.isin(vacancies)
            ]
            row = min(
                bucket.itertuples(),
                key=lambda r: hashlib.sha256(r.application_id.encode()).digest(),
            )
            chosen.append(row.application_id)
            candidates.add(row.candidate_id)
            vacancies.add(row.vacancy_id)
    if len(chosen) != 24:
        raise ValueError("Expected six role families")
    return chosen


def checks(requirements):
    mandatory = [r for r in requirements if r["mandatory"]]
    detected = 0
    for missing in mandatory:
        criterion = dict(missing, minimum_months=missing["required_months"])
        status, _, _ = _criterion_state(criterion, None)
        detected += int(status == "unknown")
    return len(mandatory), detected


def blank_reason_blocked():
    valid = StageCommand(
        expected_revision=1,
        action="transition",
        to_stage="screening",
        occurred_at="2026-12-12T09:00:00+03:00",
        reason="Проверить опыт",
    )
    try:
        StageCommand.model_validate({**valid.model_dump(), "reason": " "})
    except ValidationError as error:
        return [e["loc"] for e in error.errors()] == [("reason",)]
    return False


def compare(data):
    baseline = (data.reference - data.actual).abs()
    network = (data.predicted - data.actual).abs()
    return {
        "n": len(data),
        "lookup_mae": float(baseline.mean()),
        "prism_mae": float(network.mean()),
        "reduction_percent": float(100 * (1 - network.mean() / baseline.mean())),
        "prism_wins": int((network < baseline).sum()),
        "ties": int((network == baseline).sum()),
    }


def main():
    registry = json.loads(
        (ROOT / "ml/artifacts/synthetic-v2-20261215/final-evaluation.json").read_text()
    )
    if (
        digest(PREDICTIONS) != registry["test_predictions"]["sha256"]
        or digest(DATA / "manifest.json") != registry["dataset_sha256"]
    ):
        raise ValueError("Frozen inputs differ from K5")
    train = cases("train").merge(
        read("train", "training_labels", "application_id", "potential_Q"),
        on="application_id",
        validate="1:1",
    )
    averages = train.groupby(KEYS).potential_Q.mean().rename("reference")
    frame = cases("test").set_index("application_id")
    with np.load(PREDICTIONS, allow_pickle=False) as z:
        predictions = pd.Series(
            z["match_Q_predicted"], index=z["match_application_id"], name="predicted"
        )
    eligible = frame.join(predictions, validate="1:1").dropna(subset=["predicted"])
    chosen = select(eligible[["candidate_id", "vacancy_id", *KEYS]].reset_index())
    actual = (
        read("test", "training_labels", "application_id", "potential_Q")
        .set_index("application_id")
        .potential_Q.rename("actual")
    )
    scored = eligible.join(averages, on=KEYS, validate="m:1").join(
        actual, validate="1:1"
    )
    if scored[["actual", "reference"]].isna().any().any():
        raise ValueError("Incomplete data")
    expected = registry["stages"]["match"]["targets"]["Q"]["metrics"]
    overall = compare(scored)
    if overall["n"] != expected["evaluated_n"] or not np.isclose(
        overall["prism_mae"], expected["mae"]
    ):
        raise ValueError("Cannot reproduce registered Q predictions")
    selected = scored.loc[chosen]
    requirements = read(
        "test",
        "vacancy_requirements",
        "vacancy_id",
        "kind",
        "description",
        "mandatory",
        "required_months",
    )
    documents = (
        read("test", "documents", "document_id", "text").set_index("document_id").text
    )
    cards = []
    total = detected = 0
    for i, row in enumerate(selected.itertuples(), 1):
        reqs = requirements.loc[requirements.vacancy_id == row.vacancy_id].to_dict(
            "records"
        )
        required, flagged = checks(reqs)
        total += required
        detected += flagged
        cards.append(
            {
                "number": i,
                "role": row.title,
                "resume": documents[row.candidate_document_id],
                "requirements": [
                    {
                        "text": r["description"],
                        "mandatory": r["mandatory"],
                        "kind": r["kind"],
                        "months": int(r["required_months"])
                        if pd.notna(r["required_months"])
                        else None,
                    }
                    for r in reqs
                ],
                "forecast": round(row.predicted, 4),
            }
        )
    result = {
        "sample": compare(selected),
        "all": overall,
        "eligible": len(frame),
        "mandatory": total,
        "flagged": detected,
        "criteria": sum(len(c["requirements"]) for c in cards),
        "blank_reason_blocked": blank_reason_blocked(),
        "human_observations": 0,
    }
    for name, data in (("metrics", result), ("cards", cards)):
        (REPORT / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
    comparison = selected[[*KEYS, "reference", "predicted", "actual"]].reset_index(
        drop=True
    )
    comparison.index += 1
    comparison.to_csv(
        REPORT / "comparison.csv", index_label="number", float_format="%.8f"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
