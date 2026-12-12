"""Keep draft uploads and reviewed originals inside their private profile."""

import os
import stat
from pathlib import Path
from shutil import copyfileobj
from typing import BinaryIO
from uuid import UUID

from services.api.importing.parsers import MAX_FILE_BYTES


def _directory(path: Path) -> Path:
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError("Invalid private import directory.")
    if stat.S_IMODE(info.st_mode) != 0o700:
        path.chmod(0o700)
    return path


class DocumentStorage:
    def __init__(self, profile: Path) -> None:
        self.profile = profile

    def staging(self, job_id: str, index: int) -> Path:
        root = _directory(self.profile / "import-drafts")
        return _directory(root / str(UUID(job_id))) / str(index)

    def original(self, storage_id: str) -> Path:
        return _directory(self.profile / "documents") / str(UUID(storage_id))

    def stage(self, job_id: str, index: int, source: BinaryIO) -> Path:
        path = self.staging(job_id, index)
        source.seek(0)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as output:
                copyfileobj(source, output)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path

    def read(self, job_id: str, index: int) -> bytes:
        return self._read(self.staging(job_id, index))

    def read_original(self, storage_id: str) -> bytes:
        return self._read(self.original(storage_id))

    @staticmethod
    def _read(path: Path) -> bytes:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise OSError("Invalid private import file.")
            return source.read(MAX_FILE_BYTES + 1)

    def promote(self, job_id: str, index: int, storage_id: str) -> Path:
        destination = self.original(storage_id)
        os.link(self.staging(job_id, index), destination, follow_symlinks=False)
        return destination
