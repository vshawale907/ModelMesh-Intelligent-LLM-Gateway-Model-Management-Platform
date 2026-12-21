"""ORM models for benchmark datasets, execution runs, and per-model results."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import JSONB_TYPE, Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class BenchmarkSuite(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Reusable benchmark dataset of prompts and deterministic evaluation criteria."""

    __tablename__ = "benchmark_suites"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    prompts_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_TYPE,
        nullable=False,
        default=list,
    )

    runs: Mapped[list[BenchmarkRun]] = relationship(
        back_populates="suite",
        cascade="all, delete-orphan",
    )


class BenchmarkRun(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Single execution of a benchmark suite across one or more models."""

    __tablename__ = "benchmark_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name="status_valid",
        ),
    )

    suite_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("benchmark_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    targets_json: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB_TYPE,
        nullable=False,
        default=list,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    suite: Mapped[BenchmarkSuite] = relationship(back_populates="runs")
    results: Mapped[list[BenchmarkResult]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
    )


class BenchmarkResult(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Measured result of evaluating one dataset item against one (provider, model)."""

    __tablename__ = "benchmark_results"
    __table_args__ = (
        CheckConstraint("status IN ('succeeded', 'failed')", name="status_valid"),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint("cost_micro_usd >= 0", name="cost_non_negative"),
        Index("ix_benchmark_results_run_provider_model", "run_id", "provider_slug", "model_key"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("benchmark_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    model_key: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE,
        nullable=False,
        default=dict,
    )

    run: Mapped[BenchmarkRun] = relationship(back_populates="results")
