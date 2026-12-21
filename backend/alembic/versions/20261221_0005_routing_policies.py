"""Add routing_policies table for dashboard-managed routing configurations.

Revision ID: 0005_routing_policies
Revises: 0004_budgets_usage_tracking
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_routing_policies"
down_revision: str | None = "0004_budgets_usage_tracking"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "routing_policies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("alias", sa.String(length=80), nullable=False),
        sa.Column("strategy", sa.String(length=32), server_default="auto", nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=True),
        sa.Column("explicit_provider", sa.String(length=64), nullable=True),
        sa.Column("explicit_model", sa.String(length=160), nullable=True),
        sa.Column("fallback_chain_json", JSONB_TYPE, nullable=False),
        sa.Column("retry_max_attempts", sa.Integer(), server_default="2", nullable=False),
        sa.Column("timeout_ms", sa.Integer(), server_default="30000", nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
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
        sa.CheckConstraint(
            "strategy IN ('explicit', 'auto', 'task_based', 'cost_aware', 'latency_aware', 'health_aware')",
            name=op.f("ck_routing_policies_strategy_valid"),
        ),
        sa.CheckConstraint(
            "retry_max_attempts >= 0 AND retry_max_attempts <= 5",
            name=op.f("ck_routing_policies_retries_range"),
        ),
        sa.CheckConstraint(
            "timeout_ms >= 500 AND timeout_ms <= 300000",
            name=op.f("ck_routing_policies_timeout_range"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_routing_policies_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_routing_policies")),
    )
    op.create_index(
        "ix_routing_policies_org_alias",
        "routing_policies",
        ["organization_id", "alias"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_routing_policies_org_alias", table_name="routing_policies")
    op.drop_table("routing_policies")
