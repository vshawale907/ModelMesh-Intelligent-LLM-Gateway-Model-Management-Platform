"""Add budget_reservations table and extended usage_ledger accounting columns.

Revision ID: 0004_budgets_usage_tracking
Revises: 0003_api_key_allowed_models
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_budgets_usage_tracking"
down_revision: str | None = "0003_api_key_allowed_models"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("budget_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("reserved_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("actual_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="reserved", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actual_micro_usd IS NULL OR actual_micro_usd >= 0",
            name=op.f("ck_budget_reservations_actual_non_negative"),
        ),
        sa.CheckConstraint(
            "reserved_micro_usd >= 0",
            name=op.f("ck_budget_reservations_reserved_non_negative"),
        ),
        sa.CheckConstraint(
            "status IN ('reserved', 'settled', 'released', 'expired')",
            name=op.f("ck_budget_reservations_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["budget_id"],
            ["budgets.id"],
            name=op.f("fk_budget_reservations_budget_id_budgets"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget_reservations")),
    )
    op.create_index(
        "ix_budget_reservations_request_id",
        "budget_reservations",
        ["request_id"],
        unique=False,
    )
    op.create_index(
        "ix_budget_reservations_status_expires_at",
        "budget_reservations",
        ["status", "expires_at"],
        unique=False,
    )

    op.add_column(
        "usage_ledger", sa.Column("actual_billed_micro_usd", sa.BigInteger(), nullable=True)
    )
    op.add_column("usage_ledger", sa.Column("pricing_version", sa.String(length=32), nullable=True))
    op.add_column(
        "usage_ledger", sa.Column("provider_attempt_id", sa.Uuid(as_uuid=True), nullable=True)
    )
    op.add_column("usage_ledger", sa.Column("provider_slug", sa.String(length=64), nullable=True))
    op.add_column("usage_ledger", sa.Column("model_key", sa.String(length=160), nullable=True))
    op.add_column("usage_ledger", sa.Column("request_duration_ms", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_usage_ledger_provider_attempt_id_provider_attempts"),
        "usage_ledger",
        "provider_attempts",
        ["provider_attempt_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_usage_ledger_provider_attempt_id_provider_attempts"),
        "usage_ledger",
        type_="foreignkey",
    )
    op.drop_column("usage_ledger", "request_duration_ms")
    op.drop_column("usage_ledger", "model_key")
    op.drop_column("usage_ledger", "provider_slug")
    op.drop_column("usage_ledger", "provider_attempt_id")
    op.drop_column("usage_ledger", "pricing_version")
    op.drop_column("usage_ledger", "actual_billed_micro_usd")

    op.drop_index("ix_budget_reservations_status_expires_at", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_request_id", table_name="budget_reservations")
    op.drop_table("budget_reservations")
