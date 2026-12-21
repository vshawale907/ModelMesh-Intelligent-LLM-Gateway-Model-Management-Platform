"""Add benchmark_suites, benchmark_runs, and benchmark_results tables.

Revision ID: 0006_benchmarks
Revises: 0005_routing_policies
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_benchmarks"
down_revision: str | None = "0005_routing_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "benchmark_suites",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("prompts_json", JSONB_TYPE, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_benchmark_suites_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benchmark_suites")),
    )
    op.create_index(
        op.f("ix_benchmark_suites_organization_id"),
        "benchmark_suites",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "benchmark_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("suite_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("targets_json", JSONB_TYPE, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name=op.f("ck_benchmark_runs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_benchmark_runs_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["suite_id"],
            ["benchmark_suites.id"],
            name=op.f("fk_benchmark_runs_suite_id_benchmark_suites"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benchmark_runs")),
    )
    op.create_index(
        op.f("ix_benchmark_runs_suite_id"),
        "benchmark_runs",
        ["suite_id"],
        unique=False,
    )

    op.create_table(
        "benchmark_results",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider_slug", sa.String(length=64), nullable=False),
        sa.Column("model_key", sa.String(length=160), nullable=False),
        sa.Column("prompt_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completion_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_micro_usd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("metrics_json", JSONB_TYPE, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cost_micro_usd >= 0", name=op.f("ck_benchmark_results_cost_non_negative")
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name=op.f("ck_benchmark_results_latency_non_negative")
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed')",
            name=op.f("ck_benchmark_results_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["benchmark_runs.id"],
            name=op.f("fk_benchmark_results_run_id_benchmark_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benchmark_results")),
    )
    op.create_index(
        "ix_benchmark_results_run_provider_model",
        "benchmark_results",
        ["run_id", "provider_slug", "model_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_benchmark_results_run_id"),
        "benchmark_results",
        ["run_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_benchmark_results_run_id"), table_name="benchmark_results")
    op.drop_index("ix_benchmark_results_run_provider_model", table_name="benchmark_results")
    op.drop_table("benchmark_results")

    op.drop_index(op.f("ix_benchmark_runs_suite_id"), table_name="benchmark_runs")
    op.drop_table("benchmark_runs")

    op.drop_index(op.f("ix_benchmark_suites_organization_id"), table_name="benchmark_suites")
    op.drop_table("benchmark_suites")
