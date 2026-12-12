"""Store private import drafts and reviewed document fields."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("resume_document", sa.Column("original_name", sa.Text()))
    op.add_column(
        "resume_document", sa.Column("extracted_fields", sa.JSON(none_as_null=True))
    )
    op.add_column("resume_document", sa.Column("ocr_pages", sa.JSON(none_as_null=True)))
    op.create_table(
        "import_review",
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("payload", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("confirmed_at", sa.BigInteger()),
        sa.CheckConstraint(
            "revision >= 1", name=op.f("ck_import_review_positive_revision")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["import_job.id"],
            name=op.f("fk_import_review_job_id_import_job"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_import_review")),
    )
    op.create_table(
        "vacancy_import_reference",
        sa.Column("external_key", sa.String(64), nullable=False),
        sa.Column("vacancy_id", sa.String(36), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancy.id"],
            name=op.f("fk_vacancy_import_reference_vacancy_id_vacancy"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "external_key", name=op.f("pk_vacancy_import_reference")
        ),
    )
    op.create_index(
        op.f("ix_vacancy_import_reference_vacancy_id"),
        "vacancy_import_reference",
        ["vacancy_id"],
    )


def downgrade() -> None:
    op.drop_table("vacancy_import_reference")
    op.drop_table("import_review")
    for name in ("ocr_pages", "extracted_fields", "original_name"):
        op.drop_column("resume_document", name)
