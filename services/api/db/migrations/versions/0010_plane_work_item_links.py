"""Keep links to explicitly created Plane recruiter work items."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "plane_work_item_link",
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("task_kind", sa.Text(), nullable=False),
        sa.Column("destination", sa.Text(), nullable=False),
        sa.Column("remote_id", sa.String(36), nullable=False),
        sa.Column("identifier", sa.Text(), nullable=False),
        sa.Column("state", sa.Text()),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint(
            "application_id", "task_kind", name=op.f("pk_plane_work_item_link")
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            ondelete="CASCADE",
            name=op.f("fk_plane_work_item_link_application_id_application"),
        ),
    )


def downgrade() -> None:
    op.drop_table("plane_work_item_link")
