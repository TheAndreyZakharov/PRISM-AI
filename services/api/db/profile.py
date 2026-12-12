"""Ownership, migration and recovery preparation for a local profile."""

import fcntl
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from shutil import copyfile
from tempfile import NamedTemporaryFile, TemporaryDirectory

from alembic import command
from alembic.config import Config

from services.api.readiness import inspect_profile


@contextmanager
def profile_lock(directory: Path) -> Iterator[None]:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid():
        raise RuntimeError("The profile must be a local directory owned by this user.")
    directory.chmod(0o700)
    fd = os.open(
        directory / ".profile.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "w") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError(
                "This profile is already open in another PRISM-AI process."
            ) from error
        yield


def prepare_database(directory: Path, config: Path) -> Path:
    database = directory / "recruitment.sqlite3"
    if database.is_symlink() or (database.exists() and not database.is_file()):
        raise RuntimeError("The profile database must be a regular local file.")
    readiness = inspect_profile(database)
    if readiness.status == "ready":
        database.chmod(0o600)
        return database
    if readiness.problem == "database_unreadable":
        raise RuntimeError(
            "The profile database is unreadable. Use a verified backup to recover it."
        )

    with TemporaryDirectory(prefix=".migration-", dir=directory) as working:
        staged = Path(working) / database.name
        try:
            if database.exists():
                recovery = directory / "recovery"
                if recovery.is_symlink():
                    raise RuntimeError("The profile recovery directory must be local.")
                recovery.mkdir(mode=0o700, exist_ok=True)
                with NamedTemporaryFile(
                    dir=recovery,
                    prefix="before-migration-",
                    suffix=".sqlite3",
                    delete=False,
                ) as snapshot:
                    backup = snapshot.name
                with (
                    closing(
                        sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
                    ) as source,
                    closing(sqlite3.connect(backup)) as target,
                ):
                    source.backup(target)
                copyfile(backup, staged)
            migration = Config(config)
            migration.attributes["profile_database"] = str(staged)
            command.upgrade(migration, "head")
            if inspect_profile(staged).status != "ready":
                raise RuntimeError("Unexpected database revision.")
            with closing(sqlite3.connect(staged)) as checked:
                if checked.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise RuntimeError("The migrated database is inconsistent.")
                if checked.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise RuntimeError("The migrated database has invalid references.")
                checked.execute("PRAGMA journal_mode = DELETE")
            staged.chmod(0o600)
            os.replace(staged, database)
        except Exception as error:
            raise RuntimeError(
                "The database migration failed. Review the profile recovery snapshots before retrying."
            ) from error
    return database
