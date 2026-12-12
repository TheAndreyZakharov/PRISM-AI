"""Authenticated, streaming encryption for a local portable backup."""

import os
from collections.abc import Callable
from pathlib import Path
from secrets import token_bytes
from struct import Struct
from tempfile import NamedTemporaryFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"PRSMBK01"
HEADER = Struct(">8s16s12sQ")
TAG_BYTES = 16
CHUNK_BYTES = 1_048_576
MAX_BUNDLE_BYTES = 8_000_000_000
Continue = Callable[[], bool]


class BackupProblem(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _key(password: str, salt: bytes):
    data = password.encode("utf-8")
    if not 12 <= len(password) or len(data) > 1024:
        raise BackupProblem(
            "invalid_backup_password", "Введите пароль длиной от 12 символов."
        )
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(data)


def _copy(source, target, transform, size: int, continuing: Continue):
    remaining = size
    while remaining:
        if not continuing():
            raise BackupProblem("backup_cancelled", "Операция остановлена.")
        chunk = source.read(min(CHUNK_BYTES, remaining))
        if not chunk:
            raise BackupProblem("backup_truncated", "Файл резервной копии обрывается.")
        target.write(transform.update(chunk))
        remaining -= len(chunk)
    target.write(transform.finalize())


def _write_atomic(destination, operation):
    with NamedTemporaryFile(
        dir=destination.parent, prefix=".prism-", delete=False
    ) as target:
        temporary = Path(target.name)
        try:
            operation(target)
            target.flush()
            os.fsync(target.fileno())
            # The final file is visible only after authentication and a full write.
            os.link(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)


def encrypt_backup(
    source: Path, destination: Path, password: str, continuing: Continue
) -> None:
    with source.open("rb") as plaintext:
        size = os.fstat(plaintext.fileno()).st_size
        if not 1 <= size <= MAX_BUNDLE_BYTES:
            raise BackupProblem(
                "backup_size", "Размер копии превышает допустимый объём."
            )
        salt, nonce = token_bytes(16), token_bytes(12)
        metadata = HEADER.pack(MAGIC, salt, nonce, size)
        transform = Cipher(
            algorithms.AES(_key(password, salt)), modes.GCM(nonce)
        ).encryptor()
        transform.authenticate_additional_data(metadata)

        def write(target):
            target.write(metadata)
            _copy(plaintext, target, transform, size, continuing)
            target.write(transform.tag)

        _write_atomic(destination, write)


def decrypt_backup(
    source: Path, destination: Path, password: str, continuing: Continue
) -> None:
    with source.open("rb") as encrypted:
        metadata = encrypted.read(HEADER.size)
        if len(metadata) != HEADER.size:
            raise BackupProblem("backup_format", "Заголовок файла копии повреждён.")
        magic, salt, nonce, size = HEADER.unpack(metadata)
        if magic != MAGIC:
            raise BackupProblem(
                "backup_format", "Версия формата копии не поддерживается."
            )
        if (
            not 1 <= size <= MAX_BUNDLE_BYTES
            or os.fstat(encrypted.fileno()).st_size != HEADER.size + size + TAG_BYTES
        ):
            raise BackupProblem(
                "backup_truncated", "Размер файла копии не совпадает с заголовком."
            )
        encrypted.seek(HEADER.size + size)
        tag = encrypted.read(TAG_BYTES)
        encrypted.seek(HEADER.size)
        transform = Cipher(
            algorithms.AES(_key(password, salt)), modes.GCM(nonce, tag)
        ).decryptor()
        transform.authenticate_additional_data(metadata)
        try:
            _write_atomic(
                destination,
                lambda target: _copy(encrypted, target, transform, size, continuing),
            )
        except InvalidTag as error:
            raise BackupProblem(
                "backup_authentication", "Пароль неверен или данные копии повреждены."
            ) from error
