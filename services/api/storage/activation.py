"""Atomic selection of a separately validated local profile."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from services.api.readiness import inspect_profile

POINTER = ".active-profile"
PROFILE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")


def selected_profile(home: Path) -> str | None:
    pointer = home / POINTER
    if not pointer.exists():
        return None
    if pointer.is_symlink() or pointer.stat().st_size > 72:
        raise RuntimeError("The local profile selection is invalid.")
    name = pointer.read_text(encoding="ascii").strip()
    if not PROFILE_NAME.fullmatch(name):
        raise RuntimeError("The local profile selection is invalid.")
    return name


def select_restored_profile(home: Path, profile_id: str) -> None:
    name = str(UUID(profile_id))
    profile = home / name
    database = profile / "recruitment.sqlite3"
    if (
        profile.is_symlink()
        or database.is_symlink()
        or inspect_profile(database).status != "ready"
    ):
        raise RuntimeError("The verified restored profile is unavailable.")
    with NamedTemporaryFile(dir=home, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write((name + "\n").encode("ascii"))
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, home / POINTER)
        finally:
            temporary.unlink(missing_ok=True)
