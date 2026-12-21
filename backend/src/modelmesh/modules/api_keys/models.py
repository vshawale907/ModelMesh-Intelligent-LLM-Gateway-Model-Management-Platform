"""ApiKey ORM model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import JSONB_TYPE, Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.audit.models import Request
    from modelmesh.modules.auth.models import User
    from modelmesh.modules.organizations.models import Organization
    from modelmesh.modules.usage.models import UsageRecord


class ApiKey(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Hashed developer API key bound to an organization. Plaintext is never stored."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint(
            "rate_limit_rpm_override IS NULL OR rate_limit_rpm_override > 0",
            name="rpm_override_positive",
        ),
        CheckConstraint(
            "rate_limit_tpm_override IS NULL OR rate_limit_tpm_override > 0",
            name="tpm_override_positive",
        ),
        Index("ix_api_keys_org_created_at", "organization_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSONB_TYPE, nullable=False, default=list)
    allowed_models: Mapped[list[str] | None] = mapped_column(JSONB_TYPE, nullable=True)
    rate_limit_rpm_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rate_limit_tpm_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="api_keys")
    created_by_user: Mapped[User] = relationship(back_populates="created_api_keys")
    requests: Mapped[list[Request]] = relationship(back_populates="api_key")
    usage_records: Mapped[list[UsageRecord]] = relationship(back_populates="api_key")
