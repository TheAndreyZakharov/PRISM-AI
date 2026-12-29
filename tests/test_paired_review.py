"""Exercise all mandatory omissions in isolated copies of the released case cards."""

import json
import time
from datetime import UTC, datetime
from uuid import uuid4

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from scripts.paired_review import REPORT, ROOT, compare
from services.api.db.profile import prepare_database
from services.api.main import create_app


def test_scoring_summary():
    table = pd.read_csv(REPORT / "comparison.csv")
    assert (
        len(table) == 24
        and len(table.groupby(["role_family", "mandatory_evidence"])) == 24
    )
    expected = json.loads((REPORT / "metrics.json").read_text())["sample"]
    assert compare(table) == pytest.approx(expected)


def test_each_missing_evidence_is_visible(tmp_path):
    cards = json.loads((REPORT / "cards.json").read_text())
    metrics = json.loads((REPORT / "metrics.json").read_text())
    database = prepare_database(tmp_path, ROOT / "alembic.ini")
    with TestClient(
        create_app(database, "review-test"),
        base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer review-test"},
    ) as client:

        def send(method, path, body=None, status=201):
            key = str(uuid4())
            for _ in range(4):
                reply = client.request(
                    method, "/v1/" + path, json=body, headers={"Idempotency-Key": key}
                )
                if reply.status_code != 429:
                    break
                time.sleep(reply.json()["retry_after_seconds"])
            assert reply.status_code == status, reply.text[:320]
            return reply.json()

        count = 0
        for card in cards:
            criteria = [
                dict(
                    key=f"field{i}",
                    kind=r["kind"],
                    mandatory=r["mandatory"],
                    minimum_months=r["months"],
                    label=r["text"],
                    weight=1,
                )
                for i, r in enumerate(card["requirements"])
            ]
            role = send(
                "POST",
                "vacancies",
                {
                    "title": card["role"],
                    "role_family": "fixture",
                    "requirements": {
                        "criteria": criteria,
                        "applicable_stages": ["screening"],
                        "reason": "Контроль пропусков",
                    },
                },
            )["id"]
            send("PATCH", f"vacancies/{role}", {"status": "open"}, 200)
            for missing in criteria:
                if not missing["mandatory"]:
                    continue
                count += 1
                person = send(
                    "POST",
                    "candidates",
                    {"display_name": f"Проверка {count}", "source": "fixture"},
                )["id"]
                application = send(
                    "POST",
                    "applications",
                    {
                        "candidate_id": person,
                        "vacancy_id": role,
                        "source": "fixture",
                        "applied_at": datetime.now(UTC).isoformat(),
                    },
                )["id"]
                path = f"applications/{application}/match"
                for criterion in sorted(criteria, key=lambda r: r == missing):
                    if criterion == missing:
                        fields = send("GET", path, status=200)["criteria"]
                        assert [
                            f["criterion_key"]
                            for f in fields
                            if f["status"] == "unknown"
                        ] == [missing["key"]]
                    proof = {
                        "expected_revision": 1,
                        "criterion_key": criterion["key"],
                        "status": "unmet",
                        "source": "fixture",
                        "author": "Эксперт",
                        "basis": "Контрольное значение",
                    }
                    if criterion == missing:
                        send("POST", path + "/evidence", {**proof, "basis": " "}, 422)
                    send("POST", path + "/evidence", proof)
                assert all(
                    f["status"] != "unknown"
                    for f in send("GET", path, status=200)["criteria"]
                )
        assert count == metrics["mandatory"] == metrics["flagged"] == 54


def test_crossover_and_blind_scoring():
    from scripts.review_session import order, summary

    cards = json.loads((REPORT / "cards.json").read_text())
    rows = []
    for person in ("A", "B"):
        schedule = order(cards, person)
        assert sum(assisted for _, assisted in schedule) == 12
        for card, assisted in schedule:
            rows.append(
                dict(
                    number=card["number"],
                    assisted=assisted,
                    mask=("1" if assisted else "0") * len(card["requirements"]),
                    justified=1,
                    seconds=45 if assisted else 60,
                    interruption="",
                )
            )
    result = summary(rows, cards)
    assert result["mean_seconds_saved"] == result["median_seconds_saved"] == 15
    assert result["manual"]["missed_required"] == 54
    assert result["prism"]["completeness"] == 1
    with pytest.raises(ValueError):
        summary(rows[:-1], cards)
