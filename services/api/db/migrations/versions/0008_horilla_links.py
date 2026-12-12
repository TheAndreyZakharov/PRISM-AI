"""Persist remote Horilla identities per local vacancy and application."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for entity in ("vacancy", "application"):
        table = f"horilla_{entity}_link"
        local_id = f"{entity}_id"
        op.create_table(
            table,
            sa.Column("destination", sa.Text(), nullable=False),
            sa.Column(local_id, sa.String(36), nullable=False),
            sa.Column("remote_id", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("destination", local_id, name=op.f(f"pk_{table}")),
            sa.ForeignKeyConstraint(
                [local_id],
                [f"{entity}.id"],
                name=op.f(f"fk_{table}_{local_id}_{entity}"),
                ondelete="CASCADE",
            ),
            sa.CheckConstraint(
                "remote_id > 0", name=op.f(f"ck_{table}_positive_remote_id")
            ),
        )


def downgrade() -> None:
    op.drop_table("horilla_application_link")
    op.drop_table("horilla_vacancy_link")
