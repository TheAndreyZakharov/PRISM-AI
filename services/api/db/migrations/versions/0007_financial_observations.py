"""Preserve confirmed expense revisions, coverage, and dated FX snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hiring_cost_revision",
        sa.Column("cost_id", sa.String(36), nullable=False),
        sa.Column("available_at", sa.BigInteger(), nullable=False),
        sa.Column("values", sa.JSON(none_as_null=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["cost_id"],
            ["hiring_cost.id"],
            name=op.f("fk_hiring_cost_revision_cost_id_hiring_cost"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "cost_id", "available_at", name=op.f("pk_hiring_cost_revision")
        ),
    )
    op.create_table(
        "vacancy_cost_coverage",
        sa.Column("vacancy_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("covered_through", sa.Date()),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("available_at", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancy.id"],
            name=op.f("fk_vacancy_cost_coverage_vacancy_id_vacancy"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_vacancy_cost_coverage_positive_revision")
        ),
        sa.PrimaryKeyConstraint(
            "vacancy_id", "revision", name=op.f("pk_vacancy_cost_coverage")
        ),
    )
    op.create_table(
        "exchange_rate_snapshot",
        sa.Column("snapshot_on", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("rub_per_unit", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "effective_on <= snapshot_on",
            name=op.f("ck_exchange_rate_snapshot_effective_date"),
        ),
        sa.PrimaryKeyConstraint(
            "snapshot_on", "currency", name=op.f("pk_exchange_rate_snapshot")
        ),
    )


def downgrade() -> None:
    op.drop_table("exchange_rate_snapshot")
    op.drop_table("vacancy_cost_coverage")
    op.drop_table("hiring_cost_revision")
