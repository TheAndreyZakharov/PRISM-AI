"""Consistent SQLite and document snapshots with a checked portable layout."""

import json
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from uuid import UUID
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from alembic.config import Config
from alembic.script import ScriptDirectory

from services.api.db.profile import prepare_database
from services.api.db.schema import metadata
from services.api.importing.parsers import MAX_FILE_BYTES, MAX_FILES
from services.api.operations import now_micros
from services.api.storage.encryption import (
    CHUNK_BYTES,
    MAX_BUNDLE_BYTES,
    BackupProblem,
    Continue,
    decrypt_backup,
    encrypt_backup,
)

BUNDLE_VERSION = 1
MANIFEST = "manifest.json"
DATABASE = "recruitment.sqlite3"
MAX_FILES_IN_BUNDLE = 200_000
MAX_MANIFEST_BYTES = 12_000_000
ALEMBIC_CONFIG = Path(__file__).resolve().parents[3] / "alembic.ini"


def private_directory(path: Path) -> Path:
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError("Expected a private profile directory.")
    path.chmod(0o700)
    return path


@contextmanager
def _regular_file(path: Path) -> Iterator:
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("Expected a regular profile file.")
        yield stream


def _uuid(value):
    return str(UUID(value)) == value


def _safe_member(name):
    if name == DATABASE:
        return MAX_BUNDLE_BYTES
    parts = PurePosixPath(name).parts
    if "/".join(parts) != name:
        raise BackupProblem("invalid_backup_path", "В копии указан недопустимый путь.")
    try:
        if len(parts) == 2 and parts[0] == "documents" and _uuid(parts[1]):
            return MAX_FILE_BYTES
        if (
            len(parts) == 3
            and parts[0] == "import-drafts"
            and _uuid(parts[1])
            and parts[2] == str(int(parts[2]))
            and 0 <= int(parts[2]) < MAX_FILES
        ):
            return MAX_FILE_BYTES
    except (TypeError, ValueError):
        pass
    raise BackupProblem("invalid_backup_path", "В копии указан недопустимый путь.")


def _profile_file(profile: Path, name: str) -> Path:
    parts = PurePosixPath(name).parts
    directory = profile
    for component in parts[:-1]:
        directory /= component
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise BackupProblem(
                "invalid_backup_path", "Каталог вложений профиля повреждён."
            )
    return directory / parts[-1]


def _available():
    return True


def _guard(continuing: Continue):
    if not continuing():
        raise BackupProblem("backup_cancelled", "Операция остановлена.")


def _schema(db):
    versions = db.execute("SELECT version_num FROM alembic_version").fetchall()
    if len(versions) != 1:
        raise BackupProblem(
            "unsupported_database", "В копии нет совместимой версии базы."
        )
    return versions[0][0]


def _originals(db):
    return {
        f"documents/{row[0]}": (row[1], row[2])
        for row in db.execute(
            "SELECT storage_key, byte_size, sha256 FROM resume_document"
        )
    }


def _draft_files(db):
    references = {}
    if (
        db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='import_review'"
        ).fetchone()
        is None
    ):
        return references
    rows = db.execute(
        "SELECT j.id, j.state, j.input_data, r.payload FROM import_job j "
        "LEFT JOIN import_review r ON j.id = r.job_id WHERE j.kind = 'import_preview'"
    )
    for identity, state, raw_input, raw_preview in rows:
        inputs = json.loads(raw_input or "{}")
        preview = json.loads(raw_preview) if raw_preview else None
        pending = (
            {
                item["file_index"]
                for item in preview["items"]
                if item["action"] != "error" and not item.get("confirmed")
            }
            if preview
            else set(range(len(inputs.get("files", []))))
            if state != "completed"
            else set()
        )
        for file in inputs.get("files", []):
            if file["index"] in pending and not file.get("problem"):
                references[f"import-drafts/{identity}/{file['index']}"] = (
                    file["size"],
                    file["sha256"],
                )
    return references


def _checkpoint(profile: Path, work: Path):
    database = profile / DATABASE
    cloned = work / DATABASE
    cloned.touch(mode=0o600, exist_ok=False)
    with (
        closing(sqlite3.connect(database, isolation_level=None, timeout=15)) as gate,
        closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as source,
        closing(sqlite3.connect(cloned)) as target,
    ):
        gate.execute("BEGIN IMMEDIATE")
        try:
            source.backup(target, pages=512)
            version = _schema(target)
            expected = _originals(target) | _draft_files(target)
            for name in expected:
                maximum = _safe_member(name)
                original = _profile_file(profile, name)
                with _regular_file(original) as handle:
                    if (
                        os.fstat(handle.fileno()).st_size != expected[name][0]
                        or expected[name][0] > maximum
                    ):
                        raise BackupProblem(
                            "profile_file_changed",
                            "Файл профиля отличается от записи в базе.",
                        )
                destination = work / name
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                os.link(original, destination, follow_symlinks=False)
        finally:
            gate.rollback()
    return version, expected


def _store_files(archive, work, expected, continuing):
    entries = {}
    total = 0
    for name in [DATABASE, *sorted(expected)]:
        _guard(continuing)
        source = work / name
        maximum = _safe_member(name)
        digest, length = sha256(), 0
        with (
            _regular_file(source) as incoming,
            archive.open(name, "w", force_zip64=True) as outgoing,
        ):
            while chunk := incoming.read(CHUNK_BYTES):
                _guard(continuing)
                digest.update(chunk)
                length += len(chunk)
                total += len(chunk)
                if length > maximum or total > MAX_BUNDLE_BYTES:
                    raise BackupProblem(
                        "backup_size", "Копия превышает допустимый объём."
                    )
                outgoing.write(chunk)
        checksum = digest.hexdigest()
        if name in expected and expected[name] != (length, checksum):
            raise BackupProblem(
                "profile_file_changed",
                "Контрольная сумма вложения отличается от записи в базе.",
            )
        entries[name] = {"bytes": length, "sha256": checksum}
    return entries


def create_bundle(
    profile: Path,
    destination: Path,
    password: str,
    continuing: Continue = _available,
) -> dict:
    with TemporaryDirectory(
        prefix="snapshot-", dir=private_directory(profile / "maintenance")
    ) as scratch:
        work = Path(scratch)
        version, expected = _checkpoint(profile, work)
        if len(expected) + 1 > MAX_FILES_IN_BUNDLE:
            raise BackupProblem(
                "backup_size", "В профиле слишком много вложений для одной копии."
            )
        package = work / "snapshot.zip"
        with ZipFile(
            package, "x", compression=ZIP_DEFLATED, compresslevel=3
        ) as archive:
            files = _store_files(archive, work, expected, continuing)
            manifest = {
                "format_version": BUNDLE_VERSION,
                "database_revision": version,
                "created_at": datetime.now(UTC).isoformat(),
                "files": files,
            }
            payload = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()
            if len(payload) > MAX_MANIFEST_BYTES:
                raise BackupProblem(
                    "backup_size", "Оглавление копии превышает допустимый объём."
                )
            archive.writestr(MANIFEST, payload)
        encrypt_backup(package, destination, password, continuing)
    return {
        "database_revision": version,
        "file_count": len(files),
        "byte_size": destination.stat().st_size,
    }


def _verified_manifest(archive, config):
    try:
        if archive.getinfo(MANIFEST).file_size > MAX_MANIFEST_BYTES:
            raise ValueError
        manifest = json.loads(archive.read(MANIFEST))
        files, revision = manifest["files"], manifest["database_revision"]
        scripts = ScriptDirectory.from_config(Config(str(config)))
        ancestors = {item.revision for item in scripts.walk_revisions()}
        if manifest["format_version"] != BUNDLE_VERSION or revision not in ancestors:
            raise BackupProblem(
                "unsupported_database", "Версия базы или копии не поддерживается."
            )
        if (
            not isinstance(files, dict)
            or DATABASE not in files
            or len(files) > MAX_FILES_IN_BUNDLE
        ):
            raise ValueError
        names = archive.namelist()
        if len(names) != len(files) + 1 or set(names) != {MANIFEST, *files}:
            raise ValueError
        total = 0
        for name, entry in files.items():
            maximum = _safe_member(name)
            info = archive.getinfo(name)
            bits = info.external_attr >> 16
            if (
                stat.S_ISLNK(bits)
                or info.flag_bits & 1
                or not 1 <= info.file_size <= maximum
            ):
                raise ValueError
            digest = entry["sha256"]
            if (
                info.file_size != entry["bytes"]
                or len(digest) != 64
                or bytes.fromhex(digest).hex() != digest
            ):
                raise ValueError
            total += info.file_size
        if total > MAX_BUNDLE_BYTES:
            raise ValueError
        return manifest
    except BackupProblem:
        raise
    except (KeyError, TypeError, ValueError, OSError, BadZipFile) as error:
        raise BackupProblem(
            "backup_manifest", "Оглавление копии не прошло проверку."
        ) from error


def _extract(archive, manifest, destination, continuing):
    for name, entry in manifest["files"].items():
        _guard(continuing)
        output = destination / name
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        digest = sha256()
        size = 0
        with archive.open(name) as source, output.open("xb") as target:
            output.chmod(0o600)
            while chunk := source.read(CHUNK_BYTES):
                _guard(continuing)
                size += len(chunk)
                if size > entry["bytes"]:
                    raise BackupProblem(
                        "backup_integrity",
                        "Размер вложения превышает значение в оглавлении.",
                    )
                digest.update(chunk)
                target.write(chunk)
        if size != entry["bytes"] or digest.hexdigest() != entry["sha256"]:
            raise BackupProblem(
                "backup_integrity", "Контрольная сумма вложения не совпала."
            )


def _inspect_database(path, manifest, *, current):
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute(
            "PRAGMA foreign_key_check"
        ).fetchmany(1):
            raise BackupProblem(
                "backup_database_integrity",
                "База копии не прошла проверку целостности.",
            )
        if not current and _schema(db) != manifest["database_revision"]:
            raise BackupProblem(
                "backup_database_version", "Версия базы не совпала с оглавлением."
            )
        if current:
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_schema WHERE type='table'"
                )
            }
            if not (set(metadata.tables) | {"alembic_version"}).issubset(tables):
                raise BackupProblem(
                    "backup_database_schema",
                    "В восстановленной базе отсутствуют таблицы профиля.",
                )
        for name, (length, checksum) in (_originals(db) | _draft_files(db)).items():
            if manifest["files"].get(name) != {"bytes": length, "sha256": checksum}:
                raise BackupProblem(
                    "backup_file_reference", "Связь вложения с базой в копии нарушена."
                )


def restore_bundle(
    source: Path,
    profile_home: Path,
    restored_id: str,
    password: str,
    continuing: Continue = _available,
    *,
    config: Path = ALEMBIC_CONFIG,
) -> dict:
    destination = profile_home / str(UUID(restored_id))
    if destination.exists() or destination.is_symlink():
        raise BackupProblem(
            "restore_exists", "Этот подготовленный профиль уже существует."
        )
    with TemporaryDirectory(prefix="restore-", dir=profile_home) as scratch:
        work = Path(scratch)
        package = work / "snapshot.zip"
        decrypt_backup(source, package, password, continuing)
        unpacked = private_directory(work / "profile")
        try:
            with ZipFile(package) as archive:
                manifest = _verified_manifest(archive, config)
                _extract(archive, manifest, unpacked, continuing)
            _inspect_database(unpacked / DATABASE, manifest, current=False)
            prepare_database(unpacked, config)
            _inspect_database(unpacked / DATABASE, manifest, current=True)
            with closing(sqlite3.connect(unpacked / DATABASE)) as db, db:
                db.execute(
                    "UPDATE import_job SET state='failed', result_code='process_interrupted', "
                    "finished_at=? WHERE state IN ('queued', 'running')",
                    (now_micros(),),
                )
                db.execute(
                    "UPDATE import_job SET result_data=json_remove(result_data, '$.artifact_id', "
                    "'$.download_available', '$.restore_ready', '$.restart_required') "
                    "WHERE kind IN ('backup', 'restore_validate', 'restore_activate', 'export') "
                    "AND result_data IS NOT NULL"
                )
        except (BadZipFile, RuntimeError, sqlite3.DatabaseError) as error:
            raise BackupProblem(
                "restore_validation",
                "Копия повреждена или база не прошла пробную миграцию.",
            ) from error
        _guard(continuing)
        os.rename(unpacked, destination)
    return {
        "profile_id": restored_id,
        "database_revision": manifest["database_revision"],
        "file_count": len(manifest["files"]),
    }
