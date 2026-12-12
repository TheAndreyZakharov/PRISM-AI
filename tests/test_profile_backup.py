from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import insert, select

from services.api.db.engine import sqlite_engine
from services.api.db.profile import prepare_database
from services.api.db.schema import candidate, resume_document
from services.api.operations import now_micros
from services.api.storage.bundle import create_bundle, private_directory, restore_bundle
from services.api.storage.encryption import BackupProblem

CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"
PASSWORD = "Private synthetic fixture 2026"


def test_portable_backup_verifies_originals_password_and_interrupted_write(tmp_path):
    profile = private_directory(tmp_path / "current")
    outputs = private_directory(tmp_path / "backups")
    profile_home = private_directory(tmp_path / "restored")
    database = prepare_database(profile, CONFIG)
    engine = sqlite_engine(database)
    document_id = str(uuid4())
    original = private_directory(profile / "documents") / document_id
    body = "Проверенное синтетическое резюме".encode()
    original.write_bytes(body)
    original.chmod(0o600)
    now = now_micros()
    with engine.begin() as db:
        person = db.execute(
            insert(candidate)
            .values(
                display_name="Кандидат для проверки", source="fixture", created_at=now
            )
            .returning(candidate.c.id)
        ).scalar_one()
        db.execute(
            insert(resume_document).values(
                candidate_id=person,
                storage_key=document_id,
                sha256=sha256(body).hexdigest(),
                media_type="text/plain",
                byte_size=len(body),
                original_name="fixture.txt",
                review_state="confirmed",
                imported_at=now,
                confirmed_at=now,
            )
        )

    file = outputs / "snapshot.prism-backup"
    assert create_bundle(profile, file, PASSWORD)["file_count"] == 2
    assert body not in file.read_bytes()
    restored = str(uuid4())
    receipt = restore_bundle(file, profile_home, restored, PASSWORD, config=CONFIG)
    assert receipt["file_count"] == 2
    recovered = profile_home / restored
    assert (recovered / "documents" / document_id).read_bytes() == body
    with sqlite_engine(recovered / database.name).connect() as db:
        assert db.execute(select(candidate.c.id)).scalar_one() == person

    other = str(uuid4())
    with pytest.raises(BackupProblem) as error:
        restore_bundle(
            file, profile_home, other, "An incorrect fixture password", config=CONFIG
        )
    assert error.value.code == "backup_authentication"
    assert not (profile_home / other).exists()

    damaged = outputs / "damaged.prism-backup"
    source = bytearray(file.read_bytes())
    source[-1] ^= 1
    damaged.write_bytes(source)
    with pytest.raises(BackupProblem) as error:
        restore_bundle(damaged, profile_home, other, PASSWORD, config=CONFIG)
    assert error.value.code == "backup_authentication"
    assert not (profile_home / other).exists()

    cancel = outputs / "cancelled.prism-backup"
    with pytest.raises(BackupProblem) as error:
        create_bundle(profile, cancel, PASSWORD, continuing=lambda: False)
    assert error.value.code == "backup_cancelled"
    assert not cancel.exists() and file.is_file()

    original.write_bytes(b"altered")
    with pytest.raises(BackupProblem) as error:
        create_bundle(profile, outputs / "invalid.prism-backup", PASSWORD)
    assert error.value.code == "profile_file_changed"
    with engine.connect() as db:
        assert db.execute(select(candidate.c.id)).scalar_one() == person
