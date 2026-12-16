"""Thêm bảng booking_pass_recipients lưu kênh và người nhận mã cửa theo từng đơn đặt phòng.

Revision ID: 004_booking_pass_recipients
Revises: 003_job_outbox_records
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "004_booking_pass_recipients"
down_revision: str | Sequence[str] | None = "003_job_outbox_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "booking_pass_recipients",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_channel", sa.String(length=20), nullable=False),
        sa.Column("recipient_contact", sa.String(length=120), nullable=False),
        sa.Column("otp_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_id"),
    )


def downgrade() -> None:
    op.drop_table("booking_pass_recipients")
