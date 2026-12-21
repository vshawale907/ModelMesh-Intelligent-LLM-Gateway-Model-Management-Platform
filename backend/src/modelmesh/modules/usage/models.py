"""UsageRecord ORM model (immutable token and micro-USD cost ledger)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.api_keys.models import ApiKey
    from modelmesh.modules.audit.models import Request
    from modelmesh.modules.auth.models import User
    from modelmesh.modules.catalog.models import Model
    from modelmesh.modules.organizations.models import Organization


class UsageRecord(UUIDPrimaryKeyMixin, Base):
    """Immutable usage ledger entry recording exact tokens and integer micro-USD cost."""

    __tablename__ = "usage_ledger"
    __table_args__ = (
        CheckConstraint("prompt_tokens >= 0", name="prompt_tokens_non_negative"),
        CheckConstraint("completion_tokens >= 0", name="completion_tokens_non_negative"),
        CheckConstraint(
            "total_tokens >= 0 AND total_tokens = prompt_tokens + completion_tokens",
            name="total_tokens_consistent",
        ),
        CheckConstraint("cost_micro_usd >= 0", name="cost_non_negative"),
        Index("ix_usage_ledger_org_recorded_at", "organization_id", "recorded_at"),
    )

    gateway_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("gateway_requests.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    api_key_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_keys.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("models.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_billed_micro_usd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    pricing_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_attempts.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    request_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    request: Mapped[Request] = relationship(back_populates="usage_record")
    organization: Mapped[Organization] = relationship(back_populates="usage_records")
    user: Mapped[User | None] = relationship(back_populates="usage_records")
    api_key: Mapped[ApiKey] = relationship(back_populates="usage_records")
    model: Mapped[Model | None] = relationship(back_populates="usage_records")
