from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from services.api.db import schema
from services.api.db.engine import sqlite_engine

ROOT = Path(__file__).resolve().parents[1]
TICK = 1_797_036_000_000_000


@pytest.fixture
def migrated_database(tmp_path, monkeypatch):
    database = tmp_path / "recruitment.sqlite3"
    config = Config(ROOT / "alembic.ini")
    monkeypatch.setenv("PRISM_MIGRATION_DB", str(database))
    command.upgrade(config, "head")
    engine = sqlite_engine(database)
    yield config, engine
    engine.dispose()


def add_vacancy(connection: Connection, vacancy_id: str, company_id: str) -> None:
    connection.execute(
        schema.vacancy.insert().values(
            id=vacancy_id,
            company_id=company_id,
            title="Test vacancy",
            role_family="engineering",
            created_at=TICK,
        )
    )
    connection.execute(
        schema.vacancy_requirements.insert().values(
            vacancy_id=vacancy_id,
            version=1,
            author="tester",
            reason="initial",
            available_at=TICK,
            criteria=[],
            applicable_stages=["screening", "interview"],
        )
    )


def seed_two_applications(connection: Connection) -> None:
    connection.execute(
        schema.company_profile.insert().values(
            id="company", display_name="Example", timezone="UTC"
        )
    )
    add_vacancy(connection, "vacancy-1", "company")
    add_vacancy(connection, "vacancy-2", "company")
    connection.execute(
        schema.candidate.insert().values(
            id="candidate",
            display_name="Synthetic candidate",
            source="fixture",
            created_at=TICK,
        )
    )
    for number in (1, 2):
        connection.execute(
            schema.application.insert().values(
                id=f"application-{number}",
                candidate_id="candidate",
                vacancy_id=f"vacancy-{number}",
                requirements_version=1,
                source="fixture",
                applied_at=TICK,
            )
        )


def test_migration_round_trip_and_foreign_keys(migrated_database) -> None:
    config, engine = migrated_database
    with engine.connect() as first, engine.connect() as second:
        for connection in (first, second):
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            assert (
                connection.exec_driver_sql("PRAGMA integrity_check").scalar_one()
                == "ok"
            )
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert set(inspect(first).get_table_names()) == set(schema.metadata.tables) | {
            "alembic_version"
        }
    command.check(config)
    command.downgrade(config, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    command.upgrade(config, "head")
    command.check(config)


def test_candidate_can_apply_once_per_vacancy(migrated_database) -> None:
    _, engine = migrated_database
    with engine.begin() as connection:
        seed_two_applications(connection)
        first = schema.application.c.id == "application-1"
        connection.execute(
            schema.application.update().where(first).values(stage="screening")
        )
        assert dict(
            connection.execute(
                select(schema.application.c.id, schema.application.c.stage)
            ).all()
        ) == {"application-1": "screening", "application-2": "new"}

        for vacancy_id, requirements_version in (
            ("vacancy-1", 1),
            ("vacancy-2", 2),
            ("missing", 1),
        ):
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(
                    schema.application.insert().values(
                        candidate_id="candidate",
                        vacancy_id=vacancy_id,
                        requirements_version=requirements_version,
                        source="fixture",
                        applied_at=TICK,
                    )
                )
        assert (
            connection.scalar(select(func.count()).select_from(schema.application)) == 2
        )


def test_vacancy_expenses_are_unique_and_independent_of_application_count(
    migrated_database,
) -> None:
    _, engine = migrated_database
    with engine.begin() as connection:
        seed_two_applications(connection)
        connection.execute(
            schema.candidate.insert().values(
                id="second-candidate",
                display_name="Another synthetic candidate",
                source="fixture",
                created_at=TICK,
            )
        )
        connection.execute(
            schema.application.insert().values(
                candidate_id="second-candidate",
                vacancy_id="vacancy-1",
                requirements_version=1,
                source="fixture",
                applied_at=TICK,
            )
        )
        assert (
            connection.scalar(
                select(func.count())
                .select_from(schema.application)
                .where(schema.application.c.vacancy_id == "vacancy-1")
            )
            == 2
        )
        expense = dict(
            vacancy_id="vacancy-1",
            currency="RUB",
            category="advertising",
            amount_minor=1_200_000,
            incurred_on=date(2026, 12, 10),
            source="fixture",
            source_ref="item-1",
            available_at=TICK,
        )
        connection.execute(schema.hiring_cost.insert().values(**expense))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(schema.hiring_cost.insert().values(**expense))
        assert (
            connection.scalar(select(func.sum(schema.hiring_cost.c.amount_minor)))
            == 1_200_000
        )


def test_history_versions_are_immutable_and_candidate_deletion_cascades(
    migrated_database,
) -> None:
    _, engine = migrated_database
    with engine.begin() as connection:
        seed_two_applications(connection)
        connection.execute(
            schema.resume_document.insert().values(
                candidate_id="candidate",
                storage_key="document-1",
                sha256="a" * 64,
                media_type="application/pdf",
                byte_size=8,
                imported_at=TICK,
            )
        )
        stage_event = dict(
            id="event-1",
            application_id="application-1",
            vacancy_id="vacancy-1",
            requirements_version=1,
            sequence=1,
            event_type="created",
            to_stage="new",
            operator="tester",
            reason="registered",
            occurred_at=TICK,
            available_at=TICK,
        )
        connection.execute(schema.stage_event.insert().values(**stage_event))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(schema.stage_event.update().values(reason="other"))
        with pytest.raises(IntegrityError), connection.begin_nested():
            connection.execute(
                schema.vacancy_requirements.update().values(reason="other")
            )
        connection.execute(
            schema.stage_event.insert().values(
                stage_event
                | {
                    "id": "event-2",
                    "sequence": 2,
                    "event_type": "correction",
                    "from_stage": "new",
                    "corrects_sequence": 1,
                }
            )
        )
        connection.execute(
            schema.candidate.delete().where(schema.candidate.c.id == "candidate")
        )
        for table in (schema.application, schema.stage_event, schema.resume_document):
            assert connection.scalar(select(func.count()).select_from(table)) == 0
        assert connection.scalar(select(func.count()).select_from(schema.vacancy)) == 2
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
