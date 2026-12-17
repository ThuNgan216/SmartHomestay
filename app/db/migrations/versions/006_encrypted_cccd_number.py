"""Lưu số CCCD đã mã hóa trong hồ sơ xác minh tuổi.

Revision ID: 006_encrypted_cccd_number
Revises: 005_age_verification_image_consent
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "006_encrypted_cccd_number"
down_revision: str | Sequence[str] | None = "005_age_verification_image_consent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("age_verification_records") as batch_op:
        batch_op.add_column(sa.Column("document_number_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("age_verification_records") as batch_op:
        batch_op.drop_column("document_number_enc")
