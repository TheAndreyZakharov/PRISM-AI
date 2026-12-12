"""Persist queue attempts, input references and operation receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("import_job", sa.Column("input_data", sa.JSON(none_as_null=True)))
    op.add_column("import_job", sa.Column("result_data", sa.JSON(none_as_null=True)))
    op.add_column(
        "import_job",
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_table(
        "operation_receipt",
        sa.Column("idempotency_key", sa.String(128), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("response", sa.JSON(none_as_null=True)),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("operation_receipt")
    for name in ("attempt", "result_data", "input_data"):
        op.drop_column("import_job", name)
