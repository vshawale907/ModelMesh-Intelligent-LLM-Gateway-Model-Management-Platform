"""Provider and Model catalog ORM models."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from modelmesh.db.base import JSONB_TYPE, Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from modelmesh.modules.audit.models import RequestAttempt
    from modelmesh.modules.usage.models import UsageRecord


class Provider(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered LLM provider metadata (never stores secret API credentials)."""

    __tablename__ = "providers"

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_local: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB_TYPE, nullable=False, default=dict)

    models: Mapped[list[Model]] = relationship(
        back_populates="provider",
        cascade="all, delete-orphan",
    )


class Model(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Concrete LLM model offered by a provider, with micro-USD per-1k token pricing."""

    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("provider_id", "model_key", name="uq_models_provider_model_key"),
        CheckConstraint("context_window > 0", name="context_window_positive"),
        CheckConstraint(
            "input_cost_micro_usd_per_1k >= 0",
            name="input_cost_non_negative",
        ),
        CheckConstraint(
            "output_cost_micro_usd_per_1k >= 0",
            name="output_cost_non_negative",
        ),
    )

    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    model_key: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False)
    input_cost_micro_usd_per_1k: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default="0",
    )
    output_cost_micro_usd_per_1k: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default="0",
    )
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSONB_TYPE, nullable=False, default=dict)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    provider: Mapped[Provider] = relationship(back_populates="models")
    attempts: Mapped[list[RequestAttempt]] = relationship(back_populates="model")
    usage_records: Mapped[list[UsageRecord]] = relationship(back_populates="model")
