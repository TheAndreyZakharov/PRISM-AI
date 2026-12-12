"""Persist versioned professional evidence and match snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "application_criterion_evidence",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("requirements_version", sa.Integer(), nullable=False),
        sa.Column("criterion_key", sa.Text(), nullable=False),
        sa.Column("criterion_label", sa.Text(), nullable=False),
        sa.Column("criterion_kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("basis", sa.Text(), nullable=False),
        sa.Column("periods", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("document_id", sa.String(36)),
        sa.Column("excerpt", sa.Text()),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "requirements_version >= 1",
            name=op.f("ck_application_criterion_evidence_positive_version"),
        ),
        sa.CheckConstraint(
            "status IN ('confirmed','partial','unmet','unknown')",
            name=op.f("ck_application_criterion_evidence_status_values"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            name=op.f("fk_application_criterion_evidence_application_id_application"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["resume_document.id"],
            name=op.f("fk_application_criterion_evidence_document_id_resume_document"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_criterion_evidence")),
    )
    op.create_index(
        op.f("ix_application_criterion_evidence_application_id"),
        "application_criterion_evidence",
        ["application_id"],
    )
    op.create_index(
        "ix_application_criterion_evidence_application_id_requirements_version_criterion_key_created_at",
        "application_criterion_evidence",
        ["application_id", "requirements_version", "criterion_key", "created_at"],
    )
    op.create_table(
        "application_match_snapshot",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("requirements_version", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "requirements_version >= 1 AND length(fingerprint) = 64",
            name=op.f("ck_application_match_snapshot_snapshot_metadata"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["application.id"],
            name=op.f("fk_application_match_snapshot_application_id_application"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_match_snapshot")),
        sa.UniqueConstraint(
            "application_id",
            "fingerprint",
            name=op.f("uq_application_match_snapshot_application_id_fingerprint"),
        ),
    )
    op.create_index(
        op.f("ix_application_match_snapshot_application_id"),
        "application_match_snapshot",
        ["application_id"],
    )


def downgrade() -> None:
    op.drop_table("application_match_snapshot")
    op.drop_table("application_criterion_evidence")
