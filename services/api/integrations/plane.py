"""Create explicitly selected, non-personal recruiter tasks in Plane."""

from datetime import date
from html import escape
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from services.api.db.schema import application, plane_work_item_link
from services.api.integrations.connections import credential, preferences
from services.api.integrations.http import request_json
from services.api.local_store import LocalModel, engine_for
from services.api.operations import ApiError, now_micros
from services.api.settings import plane_address

router = APIRouter(prefix="/v1/integrations/plane")
TaskKind = Literal["screening_followup", "interview_feedback", "offer_coordination"]
TASKS = {
    "screening_followup": "Recruitment follow-up",
    "interview_feedback": "Collect interview feedback",
    "offer_coordination": "Coordinate offer preparation",
}


class PlaneWorkItemInput(LocalModel):
    application_id: UUID
    task_kind: TaskKind
    target_date: date | None = None


def _configuration(request: Request) -> tuple[str, str, str, str]:
    config = preferences(request)
    base = config.get("plane_base_url")
    workspace = config.get("plane_workspace_slug")
    project = config.get("plane_project_id")
    if not all(
        isinstance(value, str) and value for value in (base, workspace, project)
    ):
        raise ApiError(
            422,
            "integration_config_required",
            "Сохраните API URL, workspace slug и project ID Plane.",
        )
    try:
        base = plane_address(base)
    except ValueError:
        raise ApiError(
            422, "integration_config_required", "Проверьте настройки Plane."
        ) from None
    target = f"{base}/{workspace}/{project}"
    return base, workspace, project, target


def _request_error(reply, provider="Plane"):
    if reply.status in {401, 403}:
        raise ApiError(
            403, "integration_access_denied", f"{provider} отклонил ключ или его права."
        )
    if reply.status == 402:
        raise ApiError(
            422,
            "integration_feature_unavailable",
            f"Функция {provider} недоступна для этого workspace.",
        )
    if reply.status == 429:
        raise ApiError(
            429,
            "integration_rate_limit",
            f"{provider} ограничил частоту запросов. Повторите позже.",
            retry_after=reply.retry_after,
        )
    if reply.status == 0 or reply.status >= 500:
        raise ApiError(
            502, "integration_unavailable", f"{provider} временно недоступен."
        )
    if not 200 <= reply.status < 300 or not isinstance(reply.data, dict):
        raise ApiError(
            502, "integration_invalid_response", f"{provider} вернул неожиданный ответ."
        )
    return reply.data


def _task_url(base: str, workspace: str, identifier: str) -> str:
    origin = "https://app.plane.so" if base == "https://api.plane.so" else base
    return f"{origin}/{workspace}/browse/{identifier}"


@router.post("/check")
def check_plane(request: Request):
    base, workspace, project, target = _configuration(request)
    token = credential(request, target)
    reply = request_json(
        f"{base}/api/v2/workspaces/{workspace}/projects/{project}/",
        headers={"X-Api-Key": token},
    )
    data = _request_error(reply)
    if not isinstance(data.get("id"), str):
        raise ApiError(
            502, "integration_invalid_response", "Plane вернул неизвестный проект."
        )
    return {"provider": "plane", "status": "connected"}


@router.get("/work-items/{application_id}")
def list_plane_links(request: Request, application_id: UUID):
    with engine_for(request).connect() as db:
        rows = db.execute(
            select(plane_work_item_link)
            .where(plane_work_item_link.c.application_id == str(application_id))
            .order_by(plane_work_item_link.c.task_kind)
        ).mappings()
        return {"items": [dict(row) for row in rows]}


@router.post("/work-items")
def create_plane_work_item(request: Request, body: PlaneWorkItemInput):
    base, workspace, project, target = _configuration(request)
    token = credential(request, target)
    application_id = str(body.application_id)
    external_id = f"{application_id}:{body.task_kind}"
    with engine_for(request).connect() as db:
        exists = db.execute(
            select(application.c.id).where(
                application.c.id == application_id,
                application.c.archived_at.is_(None),
            )
        ).scalar_one_or_none()
    if not exists:
        raise ApiError(404, "application_not_found", "Активная заявка не найдена.")

    description = (
        "<p>Recruiter action explicitly selected in PRISM-AI.</p>"
        f"<p>Opaque local reference: {escape(application_id)}.</p>"
    )
    payload = {
        "external_source": "prism-ai",
        "external_id": external_id,
        "name": TASKS[body.task_kind],
        "description_html": description,
    }
    if body.target_date:
        payload["target_date"] = body.target_date.isoformat()
    reply = request_json(
        f"{base}/api/v2/workspaces/{workspace}/projects/{project}/work-items/upsert/",
        method="POST",
        headers={"X-Api-Key": token},
        body=payload,
        query={"expand": "state"},
    )
    data = _request_error(reply)
    remote_id = data.get("id")
    identifier = data.get("identifier")
    if (
        not isinstance(remote_id, str)
        or not isinstance(identifier, str)
        or data.get("external_source") != "prism-ai"
        or data.get("external_id") != external_id
    ):
        raise ApiError(
            502,
            "integration_invalid_response",
            "Plane не подтвердил внешний ID выбранной задачи.",
        )
    state = data.get("state")
    if isinstance(state, dict):
        state = state.get("name")
    if not isinstance(state, str):
        state = data.get("state_id")
    if not isinstance(state, str):
        state = None
    url = _task_url(base, workspace, identifier)
    record = {
        "application_id": application_id,
        "task_kind": body.task_kind,
        "destination": target,
        "remote_id": remote_id,
        "identifier": identifier,
        "state": state,
        "url": url,
        "updated_at": now_micros(),
    }
    with engine_for(request).begin() as db:
        db.execute(
            sqlite_insert(plane_work_item_link)
            .values(**record)
            .on_conflict_do_update(
                index_elements=[
                    plane_work_item_link.c.application_id,
                    plane_work_item_link.c.task_kind,
                ],
                set_={
                    key: value
                    for key, value in record.items()
                    if key not in {"application_id", "task_kind"}
                },
            )
        )
    return JSONResponse(
        status_code=reply.status,
        content={
            "application_id": application_id,
            "task_kind": body.task_kind,
            "identifier": identifier,
            "state": state,
            "url": url,
            "remote_status": reply.status,
        },
    )
