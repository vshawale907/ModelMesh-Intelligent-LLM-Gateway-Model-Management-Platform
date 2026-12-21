"""Add per-key allowed_models JSONB column to api_keys table.

Revision ID: 0003_api_key_allowed_models
Revises: 0002_memberships_audit
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_api_key_allowed_models"
down_revision: str | None = "0002_memberships_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column("api_keys", sa.Column("allowed_models", JSONB_TYPE, nullable=True))


def downgrade() -> None:
    op.drop_column("api_keys", "allowed_models")
