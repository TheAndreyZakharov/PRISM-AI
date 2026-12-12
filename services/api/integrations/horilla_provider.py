"""Write only the supported Horilla 2.5.0 recruitment operations."""

import re
from pathlib import PurePosixPath
from typing import Protocol
from urllib.parse import urlsplit
from uuid import uuid4

from services.api.integrations.http import request_json

RECRUITMENT = "/recruitment/recruitment/"
CANDIDATE = "/recruitment/candidate/"
STAGE = "/recruitment/stage/"
STAGE_TYPES = {
    "new": ("applied", "Applied"),
    "screening": ("initial", "Initial"),
    "assessment": ("test", "Assessment"),
    "interview": ("interview", "Interview"),
    "hired": ("shortlisted", "Hired"),
    "rejected": ("cancelled", "Rejected"),
}


class ExportFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class HrmsExportProvider(Protocol):
    def upsert_vacancy(self, record: dict, mapped: int | None) -> int: ...
    def upsert_application(
        self, record: dict, remote_vacancy: int, mapped: int | None, pdf: bytes | None
    ) -> int: ...


def remote_id(value) -> int:
    if isinstance(value, dict):
        value = value.get("id")
    if type(value) is not int or value < 1:
        raise ExportFailure("invalid_remote_response")
    return value


def _multipart(fields, name, content):
    boundary = uuid4().hex
    parts = []
    for key, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="resume"; filename="{name}"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
    )
    return b"".join(
        [*parts, content, f"\r\n--{boundary}--\r\n".encode()]
    ), f"multipart/form-data; boundary={boundary}"


class HorillaProvider:
    def __init__(self, origin: str, authorization: str):
        self.endpoint = origin + "/api/v1"
        self.headers = {"Authorization": authorization}
        self.stage_cache = {}

    def _raw(self, path, method="GET", *, query=None, body=None, content_type=None):
        return request_json(
            self.endpoint + path,
            method=method,
            query=query,
            body=body,
            headers=self.headers
            | ({"Content-Type": content_type} if content_type else {}),
        )

    @staticmethod
    def _read(reply, expected):
        if reply.status in (401, 403):
            raise ExportFailure("remote_access_denied")
        if reply.status == 429:
            raise ExportFailure("remote_rate_limited")
        if reply.status == 400:
            raise ExportFailure("remote_mapping_rejected")
        if reply.status != expected:
            raise ExportFailure("remote_unavailable")
        if not isinstance(reply.data, dict):
            raise ExportFailure("invalid_remote_response")
        return reply.data

    def directory(self):
        return {
            "companies": [
                {"id": remote_id(item), "name": str(item.get("company", ""))}
                for item in self._list("/base/companies/")
            ],
            "positions": [
                {"id": remote_id(item), "name": str(item.get("job_position", ""))}
                for item in self._list("/base/job-positions/")
            ],
        }

    def _list(self, path, query=None):
        for page in range(1, 21):
            payload = self._read(
                self._raw(path, query=(query or {}) | {"page": page, "page_size": 100}),
                200,
            )
            entries = payload.get("results")
            if not isinstance(entries, list) or not all(
                isinstance(item, dict) for item in entries
            ):
                raise ExportFailure("invalid_remote_response")
            yield from entries
            if not payload.get("next"):
                return
        raise ExportFailure("remote_directory_limit")

    @staticmethod
    def _unique(items):
        matches = list(items)
        if len(matches) > 1:
            raise ExportFailure("remote_identity_conflict")
        return matches[0] if matches else None

    def _find_vacancy(self, marker):
        return self._unique(
            item
            for item in self._list(RECRUITMENT, {"description": marker})
            if marker in (item.get("description") or "")
        )

    def upsert_vacancy(self, record, mapped):
        marker = f"PRISM-AI: {record['external_id']}"
        data = {
            "title": record["title"],
            "description": record["description"],
            "company_id_write": record["company_id"],
            "job_position_id_write": record["job_position_id"],
            "open_positions_ids": [record["job_position_id"]],
            "vacancy": 1,
            "is_published": False,
            "start_date": record["start_date"],
        }
        existing = None
        if mapped:
            reply = self._raw(f"{RECRUITMENT}{mapped}/")
            if reply.status != 404:
                existing = self._read(reply, 200)
        if existing is None:
            existing = self._find_vacancy(marker)
        if existing is None:
            reply = self._raw(RECRUITMENT, "POST", body=data)
            if reply.status == 0 or reply.status >= 500:
                recovered = self._find_vacancy(marker)
                if recovered:
                    return remote_id(recovered)
            return remote_id(self._read(reply, 201))
        if marker not in (existing.get("description") or ""):
            raise ExportFailure("remote_identity_conflict")
        if (
            remote_id(existing.get("company_id")) != record["company_id"]
            or (remote_id(existing.get("job_position_id")) != record["job_position_id"])
            or existing.get("start_date") != record["start_date"]
        ):
            raise ExportFailure("remote_mapping_changed")
        identity = remote_id(existing)
        editable = {"title": data["title"], "description": data["description"]}
        if any(existing.get(key) != value for key, value in editable.items()):
            return remote_id(
                self._read(
                    self._raw(f"{RECRUITMENT}{identity}/", "PUT", body=editable), 200
                )
            )
        return identity

    def _stage(self, role, stage):
        if (role, stage) in self.stage_cache:
            return self.stage_cache[(role, stage)]
        target, label = STAGE_TYPES[stage]
        path = f"{RECRUITMENT}{role}/stage/"
        found = self._unique(
            item for item in self._list(path) if item.get("stage_type") == target
        )
        if found is None:
            found = self._read(
                self._raw(
                    STAGE,
                    "POST",
                    body={
                        "stage": label,
                        "stage_type": target,
                        "recruitment_id_write": role,
                    },
                ),
                201,
            )
        identity = remote_id(found)
        self.stage_cache[(role, stage)] = identity
        return identity

    @staticmethod
    def _marker_matches(item, marker):
        path = urlsplit(str(item.get("resume") or "")).path
        name = PurePosixPath(path).name
        return (
            re.fullmatch(rf"{re.escape(marker)}(?:-[0-9a-f]{{8}})?\.pdf", name)
            is not None
        )

    def _find_application(self, role, marker):
        return self._unique(
            item
            for item in self._list(f"{RECRUITMENT}{role}/candidate/")
            if self._marker_matches(item, marker)
        )

    def upsert_application(self, record, remote_vacancy, mapped, pdf):
        marker = f"prism-{record['external_id']}"
        existing = None
        if mapped:
            reply = self._raw(f"{CANDIDATE}{mapped}/")
            if reply.status != 404:
                existing = self._read(reply, 200)
        if existing is None:
            existing = self._find_application(remote_vacancy, marker)
        if existing is None and pdf is None:
            raise ExportFailure("pdf_consent_required")
        stage = self._stage(remote_vacancy, record["stage"])
        data = {
            "name": record["name"],
            "email": record["email"],
            "stage_id_write": stage,
        }
        if existing is None:
            body, content_type = _multipart(
                data
                | {
                    "recruitment_id_write": remote_vacancy,
                    "job_position_id_write": record["job_position_id"],
                    "gender": "",
                },
                f"{marker}.pdf",
                pdf,
            )
            reply = self._raw(CANDIDATE, "POST", body=body, content_type=content_type)
            if reply.status == 0 or reply.status >= 500:
                recovered = self._find_application(remote_vacancy, marker)
                if recovered:
                    return remote_id(recovered)
            return remote_id(self._read(reply, 201))
        if (
            not self._marker_matches(existing, marker)
            or remote_id(existing.get("recruitment_id")) != remote_vacancy
        ):
            raise ExportFailure("remote_identity_conflict")
        identity = remote_id(existing)
        if (
            any(
                existing.get(key) != value
                for key, value in data.items()
                if key != "stage_id_write"
            )
            or remote_id(existing.get("stage_id")) != stage
        ):
            return remote_id(
                self._read(self._raw(f"{CANDIDATE}{identity}/", "PUT", body=data), 200)
            )
        return identity
