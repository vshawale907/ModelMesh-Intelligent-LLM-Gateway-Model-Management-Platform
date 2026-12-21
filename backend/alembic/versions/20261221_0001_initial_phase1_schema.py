"""Initial Phase 1 schema: core identity, catalog, gateway logs, usage, budgets, api keys.

Revision ID: 0001_initial_phase1
Revises:
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_phase1"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'suspended')", name=op.f("ck_organizations_status_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
        sa.UniqueConstraint("slug", name=op.f("uq_organizations_slug")),
    )
    op.create_index(op.f("ix_organizations_slug"), "organizations", ["slug"], unique=True)

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_platform_admin", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "providers",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_local", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("config_json", JSONB_TYPE, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_providers")),
        sa.UniqueConstraint("slug", name=op.f("uq_providers_slug")),
    )
    op.create_index(op.f("ix_providers_slug"), "providers", ["slug"], unique=True)

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key_prefix", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes", JSONB_TYPE, nullable=False),
        sa.Column("rate_limit_rpm_override", sa.Integer(), nullable=True),
        sa.Column("rate_limit_tpm_override", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rate_limit_rpm_override IS NULL OR rate_limit_rpm_override > 0",
            name=op.f("ck_api_keys_rpm_override_positive"),
        ),
        sa.CheckConstraint(
            "rate_limit_tpm_override IS NULL OR rate_limit_tpm_override > 0",
            name=op.f("ck_api_keys_tpm_override_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_api_keys_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_api_keys_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("key_prefix", name=op.f("uq_api_keys_key_prefix")),
    )
    op.create_index(
        "ix_api_keys_org_created_at", "api_keys", ["organization_id", "created_at"], unique=False
    )

    op.create_table(
        "models",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_key", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("context_window", sa.Integer(), nullable=False),
        sa.Column(
            "input_cost_micro_usd_per_1k",
            sa.BigInteger(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "output_cost_micro_usd_per_1k",
            sa.BigInteger(),
            server_default="0",
            nullable=False,
        ),
        sa.Column("capabilities", JSONB_TYPE, nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("context_window > 0", name=op.f("ck_models_context_window_positive")),
        sa.CheckConstraint(
            "input_cost_micro_usd_per_1k >= 0",
            name=op.f("ck_models_input_cost_non_negative"),
        ),
        sa.CheckConstraint(
            "output_cost_micro_usd_per_1k >= 0",
            name=op.f("ck_models_output_cost_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["providers.id"],
            name=op.f("fk_models_provider_id_providers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_models")),
        sa.UniqueConstraint("provider_id", "model_key", name="uq_models_provider_model_key"),
    )
    op.create_index(op.f("ix_models_provider_id"), "models", ["provider_id"], unique=False)

    op.create_table(
        "budgets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("period", sa.String(length=16), nullable=False),
        sa.Column("limit_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("spent_micro_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("reserved_micro_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hard_limit", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("alert_threshold_pct", sa.Integer(), server_default="80", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "alert_threshold_pct >= 0 AND alert_threshold_pct <= 100",
            name=op.f("ck_budgets_alert_threshold_range"),
        ),
        sa.CheckConstraint("limit_micro_usd >= 0", name=op.f("ck_budgets_limit_non_negative")),
        sa.CheckConstraint("period IN ('daily', 'monthly')", name=op.f("ck_budgets_period_valid")),
        sa.CheckConstraint(
            "period_end > period_start", name=op.f("ck_budgets_period_window_valid")
        ),
        sa.CheckConstraint(
            "reserved_micro_usd >= 0", name=op.f("ck_budgets_reserved_non_negative")
        ),
        sa.CheckConstraint("spent_micro_usd >= 0", name=op.f("ck_budgets_spent_non_negative")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_budgets_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_budgets_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budgets")),
    )
    op.create_index(
        "ix_budgets_org_user_period",
        "budgets",
        ["organization_id", "user_id", "period"],
        unique=False,
    )

    op.create_table(
        "gateway_requests",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("api_key_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("requested_model", sa.String(length=160), nullable=False),
        sa.Column("final_provider", sa.String(length=64), nullable=True),
        sa.Column("final_model", sa.String(length=160), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_micro_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("metadata_redacted", JSONB_TYPE, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name=op.f("ck_gateway_requests_attempt_count_non_negative"),
        ),
        sa.CheckConstraint(
            "completion_tokens >= 0",
            name=op.f("ck_gateway_requests_completion_tokens_non_negative"),
        ),
        sa.CheckConstraint(
            "cost_micro_usd >= 0", name=op.f("ck_gateway_requests_cost_non_negative")
        ),
        sa.CheckConstraint(
            "http_status >= 100 AND http_status <= 599",
            name=op.f("ck_gateway_requests_http_status_range"),
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name=op.f("ck_gateway_requests_latency_non_negative")
        ),
        sa.CheckConstraint(
            "prompt_tokens >= 0",
            name=op.f("ck_gateway_requests_prompt_tokens_non_negative"),
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'rejected')",
            name=op.f("ck_gateway_requests_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["api_key_id"],
            ["api_keys.id"],
            name=op.f("fk_gateway_requests_api_key_id_api_keys"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_gateway_requests_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_gateway_requests_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gateway_requests")),
        sa.UniqueConstraint("request_id", name=op.f("uq_gateway_requests_request_id")),
    )
    op.create_index(
        "ix_gateway_requests_org_created_at",
        "gateway_requests",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_gateway_requests_api_key_id"),
        "gateway_requests",
        ["api_key_id"],
        unique=False,
    )

    op.create_table(
        "provider_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("gateway_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider_slug", sa.String(length=64), nullable=False),
        sa.Column("model_key", sa.String(length=160), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_class", sa.String(length=120), nullable=True),
        sa.Column("error_message_safe", sa.String(length=500), nullable=True),
        sa.Column("is_retry", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_fallback", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempt_number >= 1",
            name=op.f("ck_provider_attempts_attempt_number_positive"),
        ),
        sa.CheckConstraint(
            "http_status IS NULL OR (http_status >= 100 AND http_status <= 599)",
            name=op.f("ck_provider_attempts_http_status_range"),
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name=op.f("ck_provider_attempts_latency_non_negative")
        ),
        sa.CheckConstraint(
            "outcome IN ('success', 'retryable_error', 'fatal_error', 'timeout', 'breaker_open')",
            name=op.f("ck_provider_attempts_outcome_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["gateway_request_id"],
            ["gateway_requests.id"],
            name=op.f("fk_provider_attempts_gateway_request_id_gateway_requests"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["models.id"],
            name=op.f("fk_provider_attempts_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_attempts")),
        sa.UniqueConstraint(
            "gateway_request_id",
            "attempt_number",
            name="uq_provider_attempts_request_attempt_num",
        ),
    )
    op.create_index(
        op.f("ix_provider_attempts_gateway_request_id"),
        "provider_attempts",
        ["gateway_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_provider_attempts_model_id"),
        "provider_attempts",
        ["model_id"],
        unique=False,
    )

    op.create_table(
        "usage_ledger",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("gateway_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("api_key_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "completion_tokens >= 0",
            name=op.f("ck_usage_ledger_completion_tokens_non_negative"),
        ),
        sa.CheckConstraint("cost_micro_usd >= 0", name=op.f("ck_usage_ledger_cost_non_negative")),
        sa.CheckConstraint(
            "prompt_tokens >= 0",
            name=op.f("ck_usage_ledger_prompt_tokens_non_negative"),
        ),
        sa.CheckConstraint(
            "total_tokens >= 0 AND total_tokens = prompt_tokens + completion_tokens",
            name=op.f("ck_usage_ledger_total_tokens_consistent"),
        ),
        sa.ForeignKeyConstraint(
            ["api_key_id"],
            ["api_keys.id"],
            name=op.f("fk_usage_ledger_api_key_id_api_keys"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gateway_request_id"],
            ["gateway_requests.id"],
            name=op.f("fk_usage_ledger_gateway_request_id_gateway_requests"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["models.id"],
            name=op.f("fk_usage_ledger_model_id_models"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_usage_ledger_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_usage_ledger_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_ledger")),
        sa.UniqueConstraint("gateway_request_id", name=op.f("uq_usage_ledger_gateway_request_id")),
    )
    op.create_index(
        "ix_usage_ledger_org_recorded_at",
        "usage_ledger",
        ["organization_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_usage_ledger_api_key_id"),
        "usage_ledger",
        ["api_key_id"],
        unique=False,
    )
    op.create_index(op.f("ix_usage_ledger_model_id"), "usage_ledger", ["model_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_usage_ledger_model_id"), table_name="usage_ledger")
    op.drop_index(op.f("ix_usage_ledger_api_key_id"), table_name="usage_ledger")
    op.drop_index("ix_usage_ledger_org_recorded_at", table_name="usage_ledger")
    op.drop_table("usage_ledger")

    op.drop_index(op.f("ix_provider_attempts_model_id"), table_name="provider_attempts")
    op.drop_index(op.f("ix_provider_attempts_gateway_request_id"), table_name="provider_attempts")
    op.drop_table("provider_attempts")

    op.drop_index(op.f("ix_gateway_requests_api_key_id"), table_name="gateway_requests")
    op.drop_index("ix_gateway_requests_org_created_at", table_name="gateway_requests")
    op.drop_table("gateway_requests")

    op.drop_index("ix_budgets_org_user_period", table_name="budgets")
    op.drop_table("budgets")

    op.drop_index(op.f("ix_models_provider_id"), table_name="models")
    op.drop_table("models")

    op.drop_index("ix_api_keys_org_created_at", table_name="api_keys")
    op.drop_table("api_keys")

    op.drop_index(op.f("ix_providers_slug"), table_name="providers")
    op.drop_table("providers")

    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")

    op.drop_index(op.f("ix_organizations_slug"), table_name="organizations")
    op.drop_table("organizations")
