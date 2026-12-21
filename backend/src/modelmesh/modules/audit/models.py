"""Gateway Request and RequestAttempt ORM models."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import JSONB_TYPE, Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.api_keys.models import ApiKey
    from modelmesh.modules.auth.models import User
    from modelmesh.modules.catalog.models import Model
    from modelmesh.modules.organizations.models import Organization
    from modelmesh.modules.usage.models import UsageRecord


class Request(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Top-level gateway inference request log (redacted metadata by default)."""

    __tablename__ = "gateway_requests"
    __table_args__ = (
        CheckConstraint("status IN ('succeeded', 'failed', 'rejected')", name="status_valid"),
        CheckConstraint("http_status >= 100 AND http_status <= 599", name="http_status_range"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_non_negative"),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint("prompt_tokens >= 0", name="prompt_tokens_non_negative"),
        CheckConstraint("completion_tokens >= 0", name="completion_tokens_non_negative"),
        CheckConstraint("cost_micro_usd >= 0", name="cost_non_negative"),
        Index("ix_gateway_requests_org_created_at", "organization_id", "created_at"),
    )

    request_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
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
    requested_model: Mapped[str] = mapped_column(String(160), nullable=False)
    final_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    final_model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    metadata_redacted: Mapped[dict[str, Any]] = mapped_column(
        JSONB_TYPE,
        nullable=False,
        default=dict,
    )

    organization: Mapped[Organization] = relationship(back_populates="requests")
    user: Mapped[User | None] = relationship(back_populates="requests")
    api_key: Mapped[ApiKey] = relationship(back_populates="requests")
    attempts: Mapped[list[RequestAttempt]] = relationship(
        back_populates="request",
        cascade="all, delete-orphan",
        order_by="RequestAttempt.attempt_number",
    )
    usage_record: Mapped[UsageRecord | None] = relationship(
        back_populates="request",
        uselist=False,
        cascade="all, delete-orphan",
    )


class RequestAttempt(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Per-provider execution attempt belonging to a gateway request."""

    __tablename__ = "provider_attempts"
    __table_args__ = (
        UniqueConstraint(
            "gateway_request_id",
            "attempt_number",
            name="uq_provider_attempts_request_attempt_num",
        ),
        CheckConstraint("attempt_number >= 1", name="attempt_number_positive"),
        CheckConstraint(
            "outcome IN ('success', 'retryable_error', 'fatal_error', 'timeout', 'breaker_open')",
            name="outcome_valid",
        ),
        CheckConstraint(
            "http_status IS NULL OR (http_status >= 100 AND http_status <= 599)",
            name="http_status_range",
        ),
        CheckConstraint("latency_ms >= 0", name="latency_non_negative"),
    )

    gateway_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("gateway_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("models.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    model_key: Mapped[str] = mapped_column(String(160), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_class: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message_safe: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_retry: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    request: Mapped[Request] = relationship(back_populates="attempts")
    model: Mapped[Model | None] = relationship(back_populates="attempts")


class AuditLog(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Immutable management audit log entry with redacted change metadata."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_org_created_at", "organization_id", "created_at"),)

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    diff_redacted: Mapped[dict[str, Any]] = mapped_column(JSONB_TYPE, nullable=False, default=dict)

    organization: Mapped[Organization | None] = relationship(back_populates="audit_logs")
    actor_user: Mapped[User | None] = relationship()
