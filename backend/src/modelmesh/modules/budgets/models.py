"""Budget ORM model storing exact integer micro-USD balances."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.auth.models import User
    from modelmesh.modules.organizations.models import Organization


class Budget(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization- or user-scoped spending budget in integer micro-USD."""

    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("period IN ('daily', 'monthly')", name="period_valid"),
        CheckConstraint("limit_micro_usd >= 0", name="limit_non_negative"),
        CheckConstraint("spent_micro_usd >= 0", name="spent_non_negative"),
        CheckConstraint("reserved_micro_usd >= 0", name="reserved_non_negative"),
        CheckConstraint("period_end > period_start", name="period_window_valid"),
        CheckConstraint(
            "alert_threshold_pct >= 0 AND alert_threshold_pct <= 100",
            name="alert_threshold_range",
        ),
        Index("ix_budgets_org_user_period", "organization_id", "user_id", "period"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    period: Mapped[str] = mapped_column(String(16), nullable=False)
    limit_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    spent_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hard_limit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    alert_threshold_pct: Mapped[int] = mapped_column(Integer, nullable=False, server_default="80")

    organization: Mapped[Organization] = relationship(back_populates="budgets")
    user: Mapped[User | None] = relationship(back_populates="budgets")
