"""Lưu bằng chứng đồng ý xử lý ảnh CCCD cho lần xác minh tuổi.

Revision ID: 005_age_verification_image_consent
Revises: 004_booking_pass_recipients
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005_age_verification_image_consent"
down_revision: str | Sequence[str] | None = "004_booking_pass_recipients"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("age_verification_records") as batch_op:
        batch_op.add_column(sa.Column("image_consent_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("image_consent_by_user_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("image_consent_version", sa.String(length=40), nullable=True))
        batch_op.create_foreign_key(
            "fk_age_verification_image_consent_user",
            "users",
            ["image_consent_by_user_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("age_verification_records") as batch_op:
        batch_op.drop_constraint("fk_age_verification_image_consent_user", type_="foreignkey")
        batch_op.drop_column("image_consent_version")
        batch_op.drop_column("image_consent_by_user_id")
        batch_op.drop_column("image_consent_at")
