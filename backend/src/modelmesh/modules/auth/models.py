"""User ORM model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.api_keys.models import ApiKey
    from modelmesh.modules.audit.models import Request
    from modelmesh.modules.budgets.models import Budget
    from modelmesh.modules.organizations.models import OrgMembership
    from modelmesh.modules.usage.models import UsageRecord


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Platform user account authenticated with Argon2id-hashed password."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    memberships: Mapped[list[OrgMembership]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    created_api_keys: Mapped[list[ApiKey]] = relationship(back_populates="created_by_user")
    budgets: Mapped[list[Budget]] = relationship(back_populates="user")
    requests: Mapped[list[Request]] = relationship(back_populates="user")
    usage_records: Mapped[list[UsageRecord]] = relationship(back_populates="user")
