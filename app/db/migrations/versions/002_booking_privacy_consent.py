"""Bổ sung cột bằng chứng khách đồng ý xử lý dữ liệu cá nhân trên bảng bookings.

Revision ID: 002_booking_privacy_consent
Revises: 001_initial_schema
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002_booking_privacy_consent"
down_revision: str | Sequence[str] | None = "001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("bookings", sa.Column("privacy_consent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("bookings", sa.Column("privacy_consent_by_user_id", sa.Uuid(), nullable=True))
    op.add_column("bookings", sa.Column("privacy_policy_version", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "privacy_policy_version")
    op.drop_column("bookings", "privacy_consent_by_user_id")
    op.drop_column("bookings", "privacy_consent_at")
