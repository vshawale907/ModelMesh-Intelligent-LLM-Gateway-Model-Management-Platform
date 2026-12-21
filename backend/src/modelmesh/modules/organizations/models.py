"""Organization ORM model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.api_keys.models import ApiKey
    from modelmesh.modules.audit.models import Request
    from modelmesh.modules.budgets.models import Budget
    from modelmesh.modules.usage.models import UsageRecord


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant organization owning API keys, budgets, requests, and usage records."""

    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("status IN ('active', 'suspended')", name="status_valid"),)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")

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
