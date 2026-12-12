"""Profile backup and restore jobs with session-only passwords."""

from hmac import compare_digest
from pathlib import Path
from shutil import rmtree
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import select

from services.api.db.schema import import_job
from services.api.jobs import JobExecution
from services.api.operations import ApiError
from services.api.storage.activation import select_restored_profile
from services.api.storage.bundle import create_bundle, private_directory, restore_bundle
from services.api.storage.encryption import BackupProblem


class SessionPasswords:
    def __init__(self):
        self.lock = Lock()
        self.entries = {}

    def _expire(self, now):
        for key in [key for key, value in self.entries.items() if value[2] <= now]:
            del self.entries[key]

    def register(self, replay_key: str, value: str) -> str:
        with self.lock:
            now = monotonic()
            self._expire(now)
            prior = self.entries.get(replay_key)
            if prior:
                if not compare_digest(prior[1].encode(), value.encode()):
                    raise ApiError(
                        409,
                        "idempotency_conflict",
                        "Ключ уже назначен другому запросу.",
                    )
                return prior[0]
            if len(self.entries) >= 16:
                raise ApiError(
                    409,
                    "too_many_password_handles",
                    "Закройте лишние операции с резервными копиями.",
                )
            handle = str(uuid4())
            self.entries[replay_key] = (handle, value, now + 300)
            return handle

    def take(self, handle: str) -> str:
        with self.lock:
            self._expire(monotonic())
            for key, entry in self.entries.items():
                if entry[0] == handle:
                    del self.entries[key]
                    return entry[1]
        raise ApiError(
            409,
            "backup_password_expired",
            "Введите пароль заново на странице хранилища.",
        )


def job_record(db, job_id: str, kind: str):
    record = (
        db.execute(
            select(import_job).where(
                import_job.c.id == job_id, import_job.c.kind == kind
            )
        )
        .mappings()
        .one_or_none()
    )
    if record is None:
        raise ApiError(404, "not_found", "Задание не найдено.")
    return record


class ProfileMaintenance:
    def __init__(self, profile: Path):
        self.profile = profile
        self.home = profile.parent
        self.passwords = SessionPasswords()

    def artifact(self, area: str, identity: str) -> Path:
        directory = private_directory(self.profile / "maintenance")
        return private_directory(directory / area) / f"{UUID(identity)}.prism-backup"

    def backup(self, execution: JobExecution, inputs: dict):
        password = self.passwords.take(inputs["encryption_handle"])
        artifact_id = str(uuid4())
        artifact = self.artifact("backups", artifact_id)
        try:
            summary = create_bundle(
                self.profile, artifact, password, execution.is_active
            )
        except BackupProblem as error:
            raise ApiError(422, error.code, str(error)) from error
        if not execution.finish(
            summary | {"artifact_id": artifact_id, "download_available": True}
        ):
            artifact.unlink(missing_ok=True)
        return {}

    def restore(self, execution: JobExecution, inputs: dict):
        password = self.passwords.take(inputs["encryption_handle"])
        source = self.artifact("restore-files", inputs["source_handle"])
        if source.is_symlink() or not source.is_file():
            raise ApiError(404, "restore_source_missing", "Выберите файл копии заново.")
        restored_id = str(uuid4())
        try:
            outcome = restore_bundle(
                source, self.home, restored_id, password, execution.is_active
            )
        except BackupProblem as error:
            raise ApiError(422, error.code, str(error)) from error
        if execution.finish(outcome | {"restore_ready": True}):
            source.unlink(missing_ok=True)
        else:
            rmtree(self.home / restored_id)
        return {}

    def activate(self, execution: JobExecution, inputs: dict):
        with execution.engine.connect() as db:
            validated = job_record(db, inputs["restore_id"], "restore_validate")
            outcome = validated["result_data"] or {}
            if validated["state"] != "completed" or not outcome.get("restore_ready"):
                raise ApiError(
                    409, "restore_not_ready", "Сначала проверьте резервную копию."
                )
        destination = outcome["profile_id"]
        execution.finish(
            {"profile_id": destination, "restart_required": True},
            lambda _db: select_restored_profile(self.home, destination),
        )
        return {}
