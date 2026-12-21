"""Organization and OrgMembership ORM models."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.api_keys.models import ApiKey
    from modelmesh.modules.audit.models import AuditLog, Request
    from modelmesh.modules.auth.models import User
    from modelmesh.modules.budgets.models import Budget
    from modelmesh.modules.usage.models import UsageRecord


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant organization owning API keys, budgets, requests, and usage records."""

    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("status IN ('active', 'suspended')", name="status_valid"),)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")

    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="organization",
        cascade="all, delete-orphan",
    )
    api_keys: Mapped[list[ApiKey]] = relationship(
        back_populates="organization",
        cascade="all, delete-orphan",
    )
    budgets: Mapped[list[Budget]] = relationship(
        back_populates="organization",
        cascade="all, delete-orphan",
    )
    requests: Mapped[list[Request]] = relationship(back_populates="organization")
    usage_records: Mapped[list[UsageRecord]] = relationship(back_populates="organization")
    audit_logs: Mapped[list[AuditLog]] = relationship(back_populates="organization")


class OrgMembership(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """User membership and role assignment within an organization."""

    __tablename__ = "org_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_memberships_org_user"),
        CheckConstraint(
            "role IN ('owner', 'admin', 'developer', 'viewer')",
            name="role_valid",
        ),
        Index("ix_org_memberships_user_id", "user_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")
