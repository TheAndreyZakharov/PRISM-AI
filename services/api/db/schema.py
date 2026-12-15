"""Local recruitment tables. Timestamps are UTC Unix microseconds."""

from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData(
    naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    }
)
STAGE_VALUES = (
    "'new','screening','assessment','interview','offer','hired','rejected','withdrawn'"
)


def record_id() -> Column[str]:
    return Column("id", String(36), primary_key=True, default=lambda: str(uuid4()))


def timestamp(name: str, *, nullable: bool = False) -> Column[int]:
    return Column(name, BigInteger, nullable=nullable)


def reference(
    name: str, target: str, *, nullable: bool = False, cascade: bool = False
) -> Column[str]:
    return Column(
        name,
        String(36),
        ForeignKey(target, ondelete="CASCADE" if cascade else "RESTRICT"),
        nullable=nullable,
        index=True,
    )


def fact_timing() -> tuple[Column[int], Column[int], CheckConstraint]:
    return (
        timestamp("occurred_at"),
        timestamp("available_at"),
        CheckConstraint("available_at >= occurred_at", name="confirmation_order"),
    )


company_profile = Table(
    "company_profile",
    metadata,
    record_id(),
    Column("display_name", Text, nullable=False),
    Column("timezone", Text, nullable=False),
    Column("base_currency", String(3), nullable=False, server_default="RUB"),
    Column("settings", JSON(none_as_null=True), nullable=False, server_default="{}"),
    Column(
        "dictionaries", JSON(none_as_null=True), nullable=False, server_default="{}"
    ),
)

vacancy = Table(
    "vacancy",
    metadata,
    record_id(),
    reference("company_id", "company_profile.id"),
    Column("title", Text, nullable=False),
    Column("department", Text),
    Column("role_family", Text, nullable=False, index=True),
    Column("seniority", Text),
    Column("location", Text),
    Column("work_format", Text),
    Column("description", Text, nullable=False, server_default=""),
    Column("team", Text),
    Column("salary_min_minor", BigInteger),
    Column("salary_max_minor", BigInteger),
    Column("salary_currency", String(3)),
    Column("status", String(24), nullable=False, server_default="draft"),
    timestamp("created_at"),
    timestamp("archived_at", nullable=True),
    CheckConstraint(
        "salary_min_minor >= 0 AND salary_max_minor >= 0", name="salary_nonnegative"
    ),
    CheckConstraint("salary_max_minor >= salary_min_minor", name="salary_order"),
    CheckConstraint(
        "(salary_min_minor IS NULL AND salary_max_minor IS NULL) OR salary_currency IS NOT NULL",
        name="salary_currency",
    ),
    Index(None, "status", "archived_at"),
)

vacancy_requirements = Table(
    "vacancy_requirements",
    metadata,
    Column("vacancy_id", String(36), ForeignKey("vacancy.id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("author", Text, nullable=False),
    Column("reason", Text, nullable=False),
    timestamp("available_at"),
    Column("criteria", JSON(none_as_null=True), nullable=False),
    Column("applicable_stages", JSON(none_as_null=True), nullable=False),
    CheckConstraint("version >= 1", name="positive_version"),
)

candidate = Table(
    "candidate",
    metadata,
    record_id(),
    Column("display_name", Text, nullable=False),
    Column("email", Text, index=True),
    Column("phone", Text, index=True),
    Column("source", Text, nullable=False),
    Column("processing_basis", Text),
    timestamp("created_at"),
    timestamp("archived_at", nullable=True),
)

resume_document = Table(
    "resume_document",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("storage_key", String(36), nullable=False, unique=True),
    Column("sha256", String(64), nullable=False),
    Column("media_type", Text, nullable=False),
    Column("byte_size", BigInteger, nullable=False),
    Column("language", Text),
    Column("parser_version", Text),
    Column("extracted_text", Text),
    Column("original_name", Text),
    Column("extracted_fields", JSON(none_as_null=True)),
    Column("ocr_pages", JSON(none_as_null=True)),
    Column("review_state", String(20), nullable=False, server_default="pending"),
    timestamp("imported_at"),
    timestamp("confirmed_at", nullable=True),
    UniqueConstraint("candidate_id", "sha256"),
    CheckConstraint("byte_size > 0 AND length(sha256) = 64", name="document_metadata"),
    CheckConstraint(
        "review_state IN ('pending','confirmed','failed')", name="review_state_values"
    ),
    CheckConstraint(
        "(review_state = 'confirmed') = (confirmed_at IS NOT NULL)", name="confirmation"
    ),
)

application = Table(
    "application",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    reference("vacancy_id", "vacancy.id"),
    Column("requirements_version", Integer, nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("source", Text, nullable=False),
    Column("stage", String(20), nullable=False, server_default="new"),
    timestamp("applied_at"),
    timestamp("archived_at", nullable=True),
    UniqueConstraint("candidate_id", "vacancy_id"),
    UniqueConstraint("id", "vacancy_id"),
    UniqueConstraint("id", "candidate_id"),
    ForeignKeyConstraint(
        ["vacancy_id", "requirements_version"],
        ["vacancy_requirements.vacancy_id", "vacancy_requirements.version"],
    ),
    CheckConstraint(f"stage IN ({STAGE_VALUES})", name="stage_values"),
    CheckConstraint("revision >= 1", name="positive_revision"),
    Index(None, "vacancy_id", "stage", "archived_at"),
)

application_pay_expectation = Table(
    "application_pay_expectation",
    metadata,
    Column(
        "application_id",
        String(36),
        ForeignKey("application.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("amount_minor", BigInteger),
    Column("currency", String(3)),
    Column("revision", Integer, nullable=False),
    timestamp("updated_at"),
    CheckConstraint("amount_minor >= 0", name="amount_nonnegative"),
    CheckConstraint(
        "(amount_minor IS NULL) = (currency IS NULL)", name="currency_present"
    ),
)

candidate_skill = Table(
    "candidate_skill",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("skill_key", Text, nullable=False),
    Column("confirmation", String(16), nullable=False),
    Column("evidence", Text),
    Column("author", Text, nullable=False),
    *fact_timing(),
    CheckConstraint(
        "confirmation IN ('confirmed','partial','missing','unknown')",
        name="confirmation_values",
    ),
    Index(None, "candidate_id", "skill_key", "available_at"),
)

application_criterion_evidence = Table(
    "application_criterion_evidence",
    metadata,
    record_id(),
    reference("application_id", "application.id", cascade=True),
    Column("requirements_version", Integer, nullable=False),
    Column("criterion_key", Text, nullable=False),
    Column("criterion_label", Text, nullable=False),
    Column("criterion_kind", String(16), nullable=False),
    Column("status", String(16), nullable=False),
    Column("author", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("basis", Text, nullable=False),
    Column("periods", JSON(none_as_null=True), nullable=False),
    Column(
        "document_id", String(36), ForeignKey("resume_document.id", ondelete="SET NULL")
    ),
    Column("excerpt", Text),
    timestamp("created_at"),
    CheckConstraint("requirements_version >= 1", name="positive_version"),
    CheckConstraint(
        "status IN ('confirmed','partial','unmet','unknown')", name="status_values"
    ),
    Index(
        None, "application_id", "requirements_version", "criterion_key", "created_at"
    ),
)

application_match_snapshot = Table(
    "application_match_snapshot",
    metadata,
    record_id(),
    reference("application_id", "application.id", cascade=True),
    Column("fingerprint", String(64), nullable=False),
    Column("requirements_version", Integer, nullable=False),
    Column("reason", Text, nullable=False),
    Column("result", JSON(none_as_null=True), nullable=False),
    timestamp("created_at"),
    UniqueConstraint("application_id", "fingerprint"),
    CheckConstraint(
        "requirements_version >= 1 AND length(fingerprint) = 64",
        name="snapshot_metadata",
    ),
)

experience = Table(
    "experience",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("employer", Text),
    Column("role", Text, nullable=False),
    Column("started_on", Date),
    Column("ended_on", Date),
    Column("description", Text),
    Column("author", Text, nullable=False),
    *fact_timing(),
    CheckConstraint("ended_on >= started_on", name="date_order"),
)

education = Table(
    "education",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("institution", Text),
    Column("qualification", Text, nullable=False),
    Column("completed_on", Date),
    Column("author", Text, nullable=False),
    *fact_timing(),
)

certification = Table(
    "certification",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("qualification", Text, nullable=False),
    Column("issuer", Text),
    Column("issued_on", Date),
    Column("expires_on", Date),
    Column("author", Text, nullable=False),
    *fact_timing(),
    CheckConstraint("expires_on >= issued_on", name="date_order"),
)

assessment = Table(
    "assessment",
    metadata,
    record_id(),
    reference("application_id", "application.id", cascade=True),
    Column("stage", String(20), nullable=False),
    Column("score_basis_points", Integer, nullable=False),
    Column("comment", Text),
    Column("source", Text, nullable=False),
    Column("author", Text, nullable=False),
    *fact_timing(),
    CheckConstraint("stage IN ('screening','assessment')", name="stage_values"),
    CheckConstraint("score_basis_points BETWEEN 0 AND 10000", name="score_range"),
    Index(None, "application_id", "stage", "available_at"),
)

interview = Table(
    "interview",
    metadata,
    record_id(),
    reference("application_id", "application.id", cascade=True),
    Column("score_basis_points", Integer, nullable=False),
    Column("comment", Text),
    Column("source", Text, nullable=False),
    Column("author", Text, nullable=False),
    *fact_timing(),
    CheckConstraint("score_basis_points BETWEEN 0 AND 10000", name="score_range"),
)

stage_event = Table(
    "stage_event",
    metadata,
    record_id(),
    Column("application_id", String(36), nullable=False),
    Column("vacancy_id", String(36), nullable=False),
    Column("requirements_version", Integer, nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("application_revision", Integer),
    Column("event_type", String(24), nullable=False),
    Column("from_stage", String(20)),
    Column("to_stage", String(20), nullable=False),
    Column("operator", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column(
        "skipped_stages", JSON(none_as_null=True), nullable=False, server_default="[]"
    ),
    Column("corrects_sequence", Integer),
    *fact_timing(),
    UniqueConstraint("application_id", "sequence"),
    ForeignKeyConstraint(
        ["application_id", "vacancy_id"],
        ["application.id", "application.vacancy_id"],
        ondelete="CASCADE",
    ),
    ForeignKeyConstraint(
        ["vacancy_id", "requirements_version"],
        ["vacancy_requirements.vacancy_id", "vacancy_requirements.version"],
    ),
    ForeignKeyConstraint(
        ["application_id", "corrects_sequence"],
        ["stage_event.application_id", "stage_event.sequence"],
        deferrable=True,
        initially="DEFERRED",
    ),
    CheckConstraint(
        "sequence >= 1 AND (corrects_sequence IS NULL OR corrects_sequence < sequence)",
        name="sequence_order",
    ),
    CheckConstraint("(sequence = 1) = (from_stage IS NULL)", name="initial_stage"),
    CheckConstraint(
        "(sequence = 1) = (event_type = 'created') AND (sequence > 1 OR to_stage = 'new')",
        name="initial_event",
    ),
    CheckConstraint(
        "(event_type = 'correction') = (corrects_sequence IS NOT NULL)",
        name="correction_reference",
    ),
    CheckConstraint(
        f"(from_stage IS NULL OR from_stage IN ({STAGE_VALUES})) AND to_stage IN ({STAGE_VALUES})",
        name="stage_values",
    ),
)

candidate_interaction = Table(
    "candidate_interaction",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("application_id", String(36), index=True),
    Column("channel", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("summary", Text),
    Column("operator", Text, nullable=False),
    *fact_timing(),
    ForeignKeyConstraint(
        ["application_id", "candidate_id"],
        ["application.id", "application.candidate_id"],
        ondelete="CASCADE",
    ),
    Index(None, "candidate_id", "occurred_at"),
)

recruiter_task = Table(
    "recruiter_task",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", nullable=True, cascade=True),
    reference("vacancy_id", "vacancy.id", nullable=True),
    Column("title", Text, nullable=False),
    Column("assignee", Text),
    Column("status", String(16), nullable=False, server_default="open"),
    Column("priority", String(12), nullable=False, server_default="normal"),
    timestamp("due_at", nullable=True),
    timestamp("created_at"),
    CheckConstraint(
        "status IN ('open','in_progress','done','cancelled')", name="status_values"
    ),
    CheckConstraint("priority IN ('low','normal','high')", name="priority_values"),
    Index(None, "status", "due_at"),
)

candidate_note = Table(
    "candidate_note",
    metadata,
    record_id(),
    reference("candidate_id", "candidate.id", cascade=True),
    Column("application_id", String(36)),
    Column("body", Text, nullable=False),
    Column("author", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    timestamp("created_at"),
    timestamp("updated_at"),
    ForeignKeyConstraint(
        ["application_id", "candidate_id"],
        ["application.id", "application.candidate_id"],
        ondelete="CASCADE",
    ),
    CheckConstraint("revision >= 1", name="positive_revision"),
    Index(None, "candidate_id", "updated_at"),
)

outcome = Table(
    "outcome",
    metadata,
    record_id(),
    reference("application_id", "application.id", cascade=True),
    Column("revision", Integer, nullable=False),
    Column("started_on", Date, nullable=False),
    Column(
        "probation_passed", Boolean(create_constraint=True, name="probation_boolean")
    ),
    Column("performance_basis_points", Integer),
    Column("window_start", Date),
    Column("window_end", Date),
    Column("productive_on", Date),
    Column("left_on", Date),
    Column("observed_through", Date),
    Column("source", Text, nullable=False),
    Column("author", Text, nullable=False),
    *fact_timing(),
    UniqueConstraint("application_id", "revision"),
    CheckConstraint("revision >= 1", name="positive_revision"),
    CheckConstraint(
        "performance_basis_points BETWEEN 0 AND 10000", name="performance_range"
    ),
    CheckConstraint(
        "window_end >= window_start AND window_start >= started_on", name="window_order"
    ),
    CheckConstraint(
        "productive_on >= started_on AND left_on >= started_on", name="employment_order"
    ),
    CheckConstraint("observed_through >= started_on", name="observation_order"),
)

hiring_cost = Table(
    "hiring_cost",
    metadata,
    record_id(),
    reference("vacancy_id", "vacancy.id"),
    Column("category", Text, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("amount_minor", BigInteger, nullable=False),
    Column("amount_rub_kopecks", BigInteger),
    Column("fx_rate", Text),
    Column("fx_date", Date),
    Column("fx_source", Text),
    Column("incurred_on", Date, nullable=False),
    Column("source", Text, nullable=False),
    Column("source_ref", Text, nullable=False),
    timestamp("available_at"),
    UniqueConstraint("vacancy_id", "source", "source_ref"),
    CheckConstraint(
        "amount_minor >= 0 AND amount_rub_kopecks >= 0", name="nonnegative_amount"
    ),
    CheckConstraint(
        "(fx_rate IS NULL AND fx_date IS NULL AND fx_source IS NULL) OR "
        "(fx_rate IS NOT NULL AND fx_date IS NOT NULL AND fx_source IS NOT NULL)",
        name="fx_provenance",
    ),
    Index(None, "vacancy_id", "incurred_on"),
)

hiring_cost_revision = Table(
    "hiring_cost_revision",
    metadata,
    Column(
        "cost_id",
        String(36),
        ForeignKey("hiring_cost.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("available_at", BigInteger, primary_key=True),
    Column("values", JSON(none_as_null=True), nullable=False),
)

vacancy_cost_coverage = Table(
    "vacancy_cost_coverage",
    metadata,
    Column(
        "vacancy_id",
        String(36),
        ForeignKey("vacancy.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("revision", Integer, primary_key=True),
    Column("covered_through", Date),
    Column("author", Text, nullable=False),
    timestamp("available_at"),
    CheckConstraint("revision >= 1", name="positive_revision"),
)

exchange_rate_snapshot = Table(
    "exchange_rate_snapshot",
    metadata,
    Column("snapshot_on", Date, primary_key=True),
    Column("currency", String(3), primary_key=True),
    Column("effective_on", Date, nullable=False),
    Column("rub_per_unit", Text, nullable=False),
    Column("source", Text, nullable=False),
    timestamp("fetched_at"),
    CheckConstraint("effective_on <= snapshot_on", name="effective_date"),
)

vacancy_timing = Table(
    "vacancy_timing",
    metadata,
    record_id(),
    reference("vacancy_id", "vacancy.id"),
    Column("kind", String(24), nullable=False),
    Column(
        "source_event_id",
        String(36),
        ForeignKey("stage_event.id", ondelete="SET NULL"),
        index=True,
    ),
    Column("operator", Text, nullable=False),
    timestamp("revoked_at", nullable=True),
    *fact_timing(),
    UniqueConstraint("vacancy_id", "kind", "source_event_id"),
    CheckConstraint(
        "kind IN ('opened','offer_accepted','started','closed')", name="timing_kind"
    ),
    Index(None, "vacancy_id", "kind", "occurred_at"),
)

model_artifact = Table(
    "model_artifact",
    metadata,
    record_id(),
    Column("name", Text, nullable=False),
    Column("version", Text, nullable=False),
    Column("feature_schema_version", Text, nullable=False),
    Column("data_version", Text, nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
    Column("manifest_key", Text, nullable=False),
    timestamp("registered_at"),
    UniqueConstraint("name", "version"),
    CheckConstraint("length(manifest_sha256) = 64", name="manifest_hash_length"),
)

prediction = Table(
    "prediction",
    metadata,
    record_id(),
    Column("application_id", String(36), nullable=False, index=True),
    Column("vacancy_id", String(36), nullable=False),
    Column("requirements_version", Integer, nullable=False),
    reference("model_artifact_id", "model_artifact.id"),
    Column("checkpoint", Integer, nullable=False),
    timestamp("cutoff_at"),
    timestamp("created_at"),
    Column("input_snapshot", JSON(none_as_null=True), nullable=False),
    Column("outputs", JSON(none_as_null=True), nullable=False),
    Column("uncertainty", JSON(none_as_null=True)),
    Column("explanation", JSON(none_as_null=True)),
    Column("human_disposition", String(16)),
    ForeignKeyConstraint(
        ["application_id", "vacancy_id"],
        ["application.id", "application.vacancy_id"],
        ondelete="CASCADE",
    ),
    ForeignKeyConstraint(
        ["vacancy_id", "requirements_version"],
        ["vacancy_requirements.vacancy_id", "vacancy_requirements.version"],
    ),
    CheckConstraint("checkpoint BETWEEN 1 AND 5", name="checkpoint_range"),
    CheckConstraint("created_at >= cutoff_at", name="snapshot_order"),
    CheckConstraint(
        "human_disposition IN ('accepted','changed')", name="human_disposition_values"
    ),
    Index(None, "application_id", "checkpoint", "cutoff_at"),
)

audit_event = Table(
    "audit_event",
    metadata,
    record_id(),
    Column("action", Text, nullable=False),
    Column("resource_kind", Text, nullable=False),
    Column("result_code", Text, nullable=False),
    Column("operator", Text, nullable=False),
    timestamp("occurred_at"),
    Index(None, "resource_kind", "occurred_at"),
)

import_job = Table(
    "import_job",
    metadata,
    record_id(),
    Column("kind", Text, nullable=False),
    Column("idempotency_key", Text, nullable=False),
    Column("state", String(16), nullable=False, server_default="queued"),
    Column("progress_count", Integer, nullable=False, server_default="0"),
    Column("total_count", Integer),
    Column("result_code", Text),
    Column("input_data", JSON(none_as_null=True)),
    Column("result_data", JSON(none_as_null=True)),
    Column("attempt", Integer, nullable=False, server_default="0"),
    timestamp("created_at"),
    timestamp("finished_at", nullable=True),
    UniqueConstraint("kind", "idempotency_key"),
    CheckConstraint(
        "state IN ('queued','running','completed','failed','cancelled')",
        name="state_values",
    ),
    CheckConstraint(
        "progress_count >= 0 AND (total_count IS NULL OR total_count >= progress_count)",
        name="progress_bounds",
    ),
    Index(None, "state", "created_at"),
)

operation_receipt = Table(
    "operation_receipt",
    metadata,
    Column("idempotency_key", String(128), primary_key=True),
    Column("fingerprint", String(64), nullable=False),
    Column("response", JSON(none_as_null=True)),
    timestamp("created_at"),
)

import_review = Table(
    "import_review",
    metadata,
    Column(
        "job_id",
        String(36),
        ForeignKey("import_job.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("payload", JSON(none_as_null=True), nullable=False),
    timestamp("confirmed_at", nullable=True),
    CheckConstraint("revision >= 1", name="positive_revision"),
)

vacancy_import_reference = Table(
    "vacancy_import_reference",
    metadata,
    Column("external_key", String(64), primary_key=True),
    reference("vacancy_id", "vacancy.id", cascade=True),
    Column("content_hash", String(64), nullable=False),
)

market_snapshot = Table(
    "market_snapshot",
    metadata,
    record_id(),
    Column("provider", Text, nullable=False),
    Column("query_key", Text, nullable=False),
    Column("request_key", Text, nullable=False),
    Column("filters", JSON(none_as_null=True), nullable=False),
    Column("vacancies", JSON(none_as_null=True), nullable=False),
    timestamp("captured_at"),
    UniqueConstraint("provider", "request_key"),
    Index(None, "provider", "query_key", "captured_at"),
)

horilla_vacancy_link = Table(
    "horilla_vacancy_link",
    metadata,
    Column("destination", Text, primary_key=True),
    Column(
        "vacancy_id",
        String(36),
        ForeignKey("vacancy.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("remote_id", Integer, nullable=False),
    CheckConstraint("remote_id > 0", name="positive_remote_id"),
)

horilla_application_link = Table(
    "horilla_application_link",
    metadata,
    Column("destination", Text, primary_key=True),
    Column(
        "application_id",
        String(36),
        ForeignKey("application.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("remote_id", Integer, nullable=False),
    CheckConstraint("remote_id > 0", name="positive_remote_id"),
)

plane_work_item_link = Table(
    "plane_work_item_link",
    metadata,
    Column(
        "application_id",
        String(36),
        ForeignKey("application.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("task_kind", Text, primary_key=True),
    Column("destination", Text, nullable=False),
    Column("remote_id", String(36), nullable=False),
    Column("identifier", Text, nullable=False),
    Column("state", Text),
    Column("url", Text, nullable=False),
    Column("updated_at", Integer, nullable=False),
)

metric_snapshot = Table(
    "metric_snapshot",
    metadata,
    record_id(),
    Column("metric_key", Text, nullable=False),
    Column("definition_version", Text, nullable=False),
    Column("data_origin", Text, nullable=False),
    Column("dataset_version", Text),
    Column("filters", JSON(none_as_null=True), nullable=False),
    Column("aggregate", JSON(none_as_null=True), nullable=False),
    timestamp("cutoff_at"),
    timestamp("created_at"),
    CheckConstraint("created_at >= cutoff_at", name="snapshot_order"),
    Index(None, "metric_key", "cutoff_at"),
)
