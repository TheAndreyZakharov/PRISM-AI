"""Add private recruiter notes to candidate profiles."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_note",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("candidate_id", sa.String(36), nullable=False),
        sa.Column("application_id", sa.String(36)),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_note")),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidate.id"],
            name=op.f("fk_candidate_note_candidate_id_candidate"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["application_id", "candidate_id"],
            ["application.id", "application.candidate_id"],
            name=op.f("fk_candidate_note_application_id_candidate_id_application"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_candidate_note_positive_revision")
        ),
    )
    op.create_index(
        op.f("ix_candidate_note_candidate_id"), "candidate_note", ["candidate_id"]
    )
    op.create_index(
        op.f("ix_candidate_note_candidate_id_updated_at"),
        "candidate_note",
        ["candidate_id", "updated_at"],
    )


def downgrade() -> None:
    op.drop_table("candidate_note")
