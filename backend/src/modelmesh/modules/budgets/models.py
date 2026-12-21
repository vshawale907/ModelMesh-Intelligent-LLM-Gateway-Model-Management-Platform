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

from modelmesh.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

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
    reservations: Mapped[list[BudgetReservation]] = relationship(
        back_populates="budget",
        cascade="all, delete-orphan",
    )


class BudgetReservation(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Two-phase reservation holding estimated spend while an LLM call executes."""

    __tablename__ = "budget_reservations"
    __table_args__ = (
        CheckConstraint("reserved_micro_usd >= 0", name="reserved_non_negative"),
        CheckConstraint(
            "actual_micro_usd IS NULL OR actual_micro_usd >= 0",
            name="actual_non_negative",
        ),
        CheckConstraint(
            "status IN ('reserved', 'settled', 'released', 'expired')",
            name="status_valid",
        ),
        Index("ix_budget_reservations_status_expires_at", "status", "expires_at"),
        Index("ix_budget_reservations_request_id", "request_id"),
    )

    budget_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("budgets.id", ondelete="CASCADE"),
        nullable=False,
    )
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_micro_usd: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="reserved")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    budget: Mapped[Budget] = relationship(back_populates="reservations")
