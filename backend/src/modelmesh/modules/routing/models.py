"""SQLAlchemy ORM model for configurable organization routing policies."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from modelmesh.db.base import JSONB_TYPE, Base, TimestampMixin, UUIDPrimaryKeyMixin


class RoutingPolicyRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted deterministic routing policy scoped to an organization."""

    __tablename__ = "routing_policies"
    __table_args__ = (
        CheckConstraint(
            "strategy IN ('explicit', 'auto', 'task_based', "
            "'cost_aware', 'latency_aware', 'health_aware')",
            name="strategy_valid",
        ),
        CheckConstraint(
            "retry_max_attempts >= 0 AND retry_max_attempts <= 5", name="retries_range"
        ),
        CheckConstraint("timeout_ms >= 500 AND timeout_ms <= 300000", name="timeout_range"),
        Index("ix_routing_policies_org_alias", "organization_id", "alias"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    alias: Mapped[str] = mapped_column(String(80), nullable=False)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False, server_default="auto")
    task_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    explicit_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    explicit_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    fallback_chain_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_TYPE,
        nullable=False,
        default=list,
    )
    retry_max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="30000")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
