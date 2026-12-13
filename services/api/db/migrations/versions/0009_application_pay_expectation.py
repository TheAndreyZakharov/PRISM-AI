"""Keep current application pay expectations outside model inputs."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "application_pay_expectation",
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("amount_minor", sa.BigInteger),
        sa.Column("currency", sa.String(3)),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_at", sa.BigInteger, nullable=False),
        sa.PrimaryKeyConstraint(
            "application_id", name=op.f("pk_application_pay_expectation")
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            ondelete="CASCADE",
            name=op.f("fk_application_pay_expectation_application_id_application"),
        ),
        sa.CheckConstraint(
            "amount_minor >= 0",
            name=op.f("ck_application_pay_expectation_amount_nonnegative"),
        ),
        sa.CheckConstraint(
            "(amount_minor IS NULL) = (currency IS NULL)",
            name=op.f("ck_application_pay_expectation_currency_present"),
        ),
    )


def downgrade() -> None:
    op.drop_table("application_pay_expectation")
