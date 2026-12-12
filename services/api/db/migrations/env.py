import os
from pathlib import Path

from alembic import context

from services.api.db.engine import sqlite_engine
from services.api.db.schema import metadata

if context.is_offline_mode():
    raise RuntimeError("Run migrations against an explicitly selected SQLite profile.")

database = context.config.attributes.get("profile_database") or os.environ.get(
    "PRISM_MIGRATION_DB"
)
if not database:
    raise RuntimeError("Set PRISM_MIGRATION_DB to an absolute SQLite file path.")
path = Path(database)
if not path.is_absolute() or not path.parent.is_dir() or path.name in {"", ":memory:"}:
    raise RuntimeError(
        "PRISM_MIGRATION_DB must name a file in an existing absolute directory."
    )

engine = sqlite_engine(path)
try:
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=metadata, transactional_ddl=True
        )
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
