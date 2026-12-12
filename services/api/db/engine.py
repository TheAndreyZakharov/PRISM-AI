import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool


def sqlite_engine(path: Path) -> Engine:
    database = path.resolve()
    engine = create_engine(
        URL.create("sqlite", database=str(database)),
        connect_args={"autocommit": False},
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: sqlite3.Connection, _record: Any) -> None:
        connection.create_function("prism_fold", 1, str.casefold, deterministic=True)
        original_autocommit = connection.autocommit
        connection.autocommit = True
        try:
            connection.execute("PRAGMA foreign_keys = ON").close()
            connection.execute("PRAGMA secure_delete = ON").close()
        finally:
            connection.autocommit = original_autocommit

    return engine
