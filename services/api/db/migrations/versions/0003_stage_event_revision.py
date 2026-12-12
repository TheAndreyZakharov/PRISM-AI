"""Preserve the application revision of each stage event."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stage_event", sa.Column("application_revision", sa.Integer()))
    op.execute("UPDATE stage_event SET application_revision = sequence")


def downgrade() -> None:
    op.drop_column("stage_event", "application_revision")
