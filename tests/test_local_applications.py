import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx

from services.api.db.profile import prepare_database, profile_lock
from services.api.main import create_app

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def test_two_applications_keep_independent_history_and_revisions(tmp_path):
    with profile_lock(tmp_path):
        database = prepare_database(tmp_path, CONFIG)

    def now():
        return datetime.now(UTC).isoformat()

    async def run():
        app = create_app(database, "application-session")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer application-session"},
        ) as api:

            async def send(method, path, body, status):
                reply = await api.request(
                    method,
                    f"/v1{path}",
                    json=body,
                    headers={"Idempotency-Key": str(uuid4())},
                )
                assert reply.status_code == status, reply.text
                return reply.json()

            async def vacancy(title):
                role = await send(
                    "POST",
                    "/vacancies",
                    {
                        "title": title,
                        "role_family": "installation",
                        "requirements": {
                            "criteria": [],
                            "applicable_stages": ["screening", "interview"],
                            "reason": "Initial",
                        },
                    },
                    201,
                )
                return await send(
                    "PATCH", f"/vacancies/{role['id']}", {"status": "open"}, 200
                )

            person = await send(
                "POST",
                "/candidates",
                {
                    "display_name": "Тестовый соискатель",
                    "source": "fixture",
                    "email": "candidate@example.test",
                },
                201,
            )
            listed = (
                await api.get("/v1/candidates", params={"q": "СОИСКАТЕЛЬ"})
            ).json()["items"]
            assert len(listed) == 1 and "email" not in listed[0]
            first, second = (
                await vacancy("Инженер участка"),
                await vacancy("Мастер участка"),
            )
            input1 = {
                "candidate_id": person["id"],
                "vacancy_id": first["id"],
                "applied_at": now(),
                "source": "fixture",
            }
            app1 = await send("POST", "/applications", input1, 201)
            assert (await send("POST", "/applications", input1, 200))["id"] == app1[
                "id"
            ]
            app2 = await send(
                "POST", "/applications", {**input1, "vacancy_id": second["id"]}, 201
            )
            path = f"/applications/{app1['id']}"

            async def transition(revision, target, status=201):
                return await send(
                    "POST",
                    path + "/events",
                    {
                        "action": "transition",
                        "to_stage": target,
                        "expected_revision": revision,
                        "reason": "Confirmed",
                        "occurred_at": now(),
                    },
                    status,
                )

            assert (await transition(1, "interview", 409))[
                "code"
            ] == "invalid_transition"
            assert (await transition(1, "screening"))["application_revision"] == 2
            assert (await transition(1, "interview", 409))[
                "code"
            ] == "revision_conflict"
            assert (await transition(2, "interview", 409))[
                "code"
            ] == "assessment_required"
            await send(
                "POST",
                path + "/assessments",
                {
                    "stage": "screening",
                    "score_basis_points": 8000,
                    "source": "fixture",
                    "author": "Recruiter",
                    "occurred_at": now(),
                },
                201,
            )
            skipped = await transition(2, "interview")
            assert skipped["skipped_stages"] == ["assessment"]
            await send(
                "POST",
                path + "/assessments",
                {
                    "stage": "interview",
                    "score_basis_points": 8500,
                    "source": "fixture",
                    "author": "Expert",
                    "occurred_at": now(),
                },
                201,
            )
            await transition(3, "offer")
            assert (await transition(4, "hired", 409))[
                "code"
            ] == "offer_acceptance_required"
            accepted = await send(
                "POST",
                path + "/events",
                {
                    "action": "offer_accepted",
                    "expected_revision": 4,
                    "reason": "Candidate accepted",
                    "occurred_at": now(),
                },
                201,
            )
            assert accepted["to_stage"] == "offer"
            await transition(5, "hired")
            await send(
                "PATCH",
                path,
                {"archived": True, "expected_revision": 6, "reason": "Completed"},
                200,
            )
            archived = (await api.get(f"/v1{path}")).json()
            assert (
                archived["stage"] == "hired"
                and archived["archived_at"]
                and archived["revision"] == 7
            )
            assert (await api.get(f"/v1/applications/{app2['id']}")).json() == app2
            events = (await api.get(f"/v1{path}/events")).json()["items"]
            assert [event["event_type"] for event in events] == [
                "created",
                "transition",
                "transition",
                "transition",
                "offer_accepted",
                "transition",
            ]

            contact = await send(
                "POST",
                f"/candidates/{person['id']}/contacts",
                {
                    "application_id": app2["id"],
                    "channel": "phone",
                    "kind": "followup",
                    "occurred_at": now(),
                },
                201,
            )
            assert contact["candidate_id"] == person["id"]
            note_path = f"/candidates/{person['id']}/notes"
            note = await send(
                "POST",
                note_path,
                {
                    "application_id": app2["id"],
                    "body": "Согласовать беседу",
                    "author": "Recruiter",
                    "source": "fixture",
                },
                201,
            )
            update = {
                "expected_revision": 1,
                "body": "Беседа назначена",
                "author": "Recruiter",
                "source": "fixture",
            }
            revised = await send("PATCH", f"{note_path}/{note['id']}", update, 200)
            assert revised["revision"] == 2 and revised["application_id"] == app2["id"]
            assert (await send("PATCH", f"{note_path}/{note['id']}", update, 409))[
                "code"
            ] == "revision_conflict"
            assert (await api.get(f"/v1{note_path}")).json()["items"][0][
                "body"
            ] == "Беседа назначена"
            task = await send(
                "POST",
                "/tasks",
                {
                    "title": "Связаться",
                    "candidate_id": person["id"],
                    "vacancy_id": second["id"],
                },
                201,
            )
            await send("PATCH", f"/tasks/{task['id']}", {"status": "done"}, 200)
            assert (await api.get("/v1/tasks", params={"status": "done"})).json()[
                "items"
            ][0]["id"] == task["id"]

            upcoming = await send(
                "POST",
                "/tasks",
                {
                    "title": "Проверить отклик",
                    "vacancy_id": second["id"],
                    "due_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
                },
                201,
            )
            overview = (await api.get("/v1/overview")).json()
            assert overview["unique_candidates"] == 1
            assert overview["open_vacancies"] == 2
            assert overview["applications_by_stage"] == [{"stage": "new", "count": 1}]
            assert [item["id"] for item in overview["tasks"]] == [upcoming["id"]]
            assert overview["contacts"][0]["id"] == contact["id"]
            assert "email" not in overview["contacts"][0]

            relevant = {"vacancy_id": second["id"], "stage": "new"}
            assert (await api.get("/v1/candidates", params=relevant)).json()["items"][
                0
            ]["id"] == person["id"]
            assert (
                await api.get(
                    "/v1/candidates", params={**relevant, "vacancy_id": first["id"]}
                )
            ).json()["items"] == []
            scoped = (await api.get("/v1/applications", params=relevant)).json()[
                "items"
            ]
            assert [row["vacancy_title"] for row in scoped] == [second["title"]]
            assert scoped[0]["candidate_display_name"] == person["display_name"]

    asyncio.run(run())
