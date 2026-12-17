"""Khởi tạo lược đồ cơ sở dữ liệu Smart Homestay (19 bảng cốt lõi & ràng buộc chống trùng phòng).

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS btree_gist;"))

    # 1. homestays
    op.create_table(
        "homestays",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("support_phone", sa.String(length=20), nullable=False),
        sa.Column("cancellation_policy_json", sa.JSON(), nullable=False),
        sa.Column("policy_text_vi", sa.Text(), nullable=False),
        sa.Column("current_general_rule_version_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # 2. users
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("homestay_id", sa.Uuid(), nullable=True),
        sa.Column("email_or_phone", sa.String(length=100), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.Column("permissions_json", sa.JSON(), nullable=False),
        sa.Column("debt_blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["homestay_id"], ["homestays.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email_or_phone"),
    )

    # 3. rooms
    op.create_table(
        "rooms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("homestay_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("max_guests", sa.Integer(), sa.CheckConstraint("max_guests > 0"), nullable=False),
        sa.Column("smart_lock_device_id", sa.String(length=100), nullable=False),
        sa.Column("lock_capabilities_json", sa.JSON(), nullable=False),
        sa.Column("readiness_status", sa.String(length=30), nullable=False, server_default="READY"),
        sa.Column("extension_hourly_price_vnd", sa.Integer(), nullable=False, server_default="120000"),
        sa.Column("current_room_rule_version_id", sa.Uuid(), nullable=True),
        sa.Column("last_checkin_pin_hash", sa.String(length=128), nullable=True),
        sa.Column("staff_cleaning_pin_hash", sa.String(length=128), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["homestay_id"], ["homestays.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    # 4. room_package_prices
    op.create_table(
        "room_package_prices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("package_code", sa.String(length=20), nullable=False),
        sa.Column("duration_hours", sa.Integer(), nullable=True),
        sa.Column("price_vnd", sa.Integer(), sa.CheckConstraint("price_vnd > 0"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_id", "package_code", name="uq_room_package"),
    )

    # 5. house_rule_versions
    op.create_table(
        "house_rule_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("homestay_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_vi", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["homestay_id"], ["homestays.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # 6. bookings
    op.create_table(
        "bookings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_code", sa.String(length=24), nullable=False),
        sa.Column("guest_user_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("guest_full_name", sa.String(length=120), nullable=False),
        sa.Column("guest_phone", sa.String(length=20), nullable=False),
        sa.Column("package_code", sa.String(length=20), nullable=False),
        sa.Column("check_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("check_out_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("buffer_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quoted_total_vnd", sa.Integer(), nullable=False),
        sa.Column("deposit_required_vnd", sa.Integer(), nullable=False),
        sa.Column("paid_amount_vnd", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refunded_amount_vnd", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lifecycle_status", sa.String(length=30), nullable=False, server_default="DRAFT"),
        sa.Column("age_check_status", sa.String(length=30), nullable=False, server_default="UNVERIFIED"),
        sa.Column("deposit_status", sa.String(length=30), nullable=False, server_default="UNPAID"),
        sa.Column("remaining_payment_status", sa.String(length=30), nullable=False, server_default="NOT_REQUESTED"),
        sa.Column("lock_sync_status", sa.String(length=30), nullable=False, server_default="NOT_CREATED"),
        sa.Column("code_delivery_status", sa.String(length=30), nullable=False, server_default="PENDING_CONDITIONS"),
        sa.Column("cleaning_status", sa.String(length=30), nullable=False, server_default="NOT_STARTED"),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checkin_source", sa.String(length=30), nullable=True),
        sa.Column("checkin_confirmed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("cleaning_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleaning_confirmed_by", sa.Uuid(), nullable=True),
        sa.Column("no_show_marked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("no_show_reason", sa.Text(), nullable=True),
        sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["guest_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_code"),
    )

    # 7. booking_rule_snapshots
    op.create_table(
        "booking_rule_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("general_rule_version_id", sa.Uuid(), nullable=False),
        sa.Column("room_rule_version_id", sa.Uuid(), nullable=True),
        sa.Column("combined_rules_text_vi", sa.Text(), nullable=False),
        sa.Column("cancellation_policy_text_vi", sa.Text(), nullable=False),
        sa.Column("cancellation_policy_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_id"),
    )

    # 8. age_verification_records
    op.create_table(
        "age_verification_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("is_adult", sa.Boolean(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_id"),
    )

    # 9. stay_guests
    op.create_table(
        "stay_guests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("is_primary_guest", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("gender", sa.String(length=15), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("nationality_code", sa.String(length=10), nullable=False, server_default="VN"),
        sa.Column("document_type", sa.String(length=20), nullable=False),
        sa.Column("document_number_enc", sa.Text(), nullable=False),
        sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # 10. room_schedule_slots
    op.create_table(
        "room_schedule_slots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("slot_type", sa.String(length=30), nullable=False),
        sa.Column("occupied_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occupied_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("lost_item_request_id", sa.Uuid(), nullable=True),
        sa.Column("maintenance_block_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    if dialect == "postgresql":
        op.execute(
            sa.text(
                """
                ALTER TABLE room_schedule_slots
                ADD CONSTRAINT excl_room_active_time_overlap
                EXCLUDE USING gist (
                    room_id WITH =,
                    tstzrange(occupied_start_at, occupied_end_at, '[)') WITH &&
                ) WHERE (is_active = TRUE);
                """
            )
        )
    elif dialect == "sqlite":
        op.execute(
            sa.text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_room_slot_no_overlap_ins
                BEFORE INSERT ON room_schedule_slots
                WHEN NEW.is_active = 1
                BEGIN
                    SELECT RAISE(ABORT, 'ROOM_TIME_CONFLICT')
                    WHERE EXISTS (
                        SELECT 1 FROM room_schedule_slots s
                        WHERE s.room_id = NEW.room_id
                          AND s.is_active = 1
                          AND s.occupied_start_at < NEW.occupied_end_at
                          AND s.occupied_end_at > NEW.occupied_start_at
                    );
                END;
                """
            )
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_room_slot_no_overlap_upd
                BEFORE UPDATE ON room_schedule_slots
                WHEN NEW.is_active = 1
                BEGIN
                    SELECT RAISE(ABORT, 'ROOM_TIME_CONFLICT')
                    WHERE EXISTS (
                        SELECT 1 FROM room_schedule_slots s
                        WHERE s.room_id = NEW.room_id
                          AND s.id != NEW.id
                          AND s.is_active = 1
                          AND s.occupied_start_at < NEW.occupied_end_at
                          AND s.occupied_end_at > NEW.occupied_start_at
                    );
                END;
                """
            )
        )

    # 11. payment_intents
    op.create_table(
        "payment_intents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("intent_code", sa.String(length=64), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("extension_id", sa.Uuid(), nullable=True),
        sa.Column("expected_purpose", sa.String(length=30), nullable=False),
        sa.Column("expected_amount_vnd", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="OPEN"),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("intent_code"),
    )
    op.create_index(
        "uq_single_remaining_request_per_booking",
        "payment_intents",
        ["booking_id"],
        unique=True,
        sqlite_where=sa.text("expected_purpose = 'REMAINING_50'"),
        postgresql_where=sa.text("expected_purpose = 'REMAINING_50'"),
    )

    # 12. payment_transactions
    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("payment_intent_id", sa.Uuid(), nullable=True),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("provider_name", sa.String(length=40), nullable=False),
        sa.Column("provider_txn_id", sa.String(length=120), nullable=False),
        sa.Column("reported_purpose", sa.String(length=30), nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("signature_verified", sa.Boolean(), nullable=False),
        sa.Column("provider_paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("webhook_received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=35), nullable=False),
        sa.Column("mismatch_reason", sa.String(length=100), nullable=True),
        sa.Column("reconciliation_note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.ForeignKeyConstraint(["payment_intent_id"], ["payment_intents.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider_name", "provider_txn_id", name="uq_provider_txn"),
    )

    # 13. access_codes
    op.create_table(
        "access_codes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("code_type", sa.String(length=25), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("lost_item_request_id", sa.Uuid(), nullable=True),
        sa.Column("encrypted_pin", sa.Text(), nullable=False),
        sa.Column("pin_hash", sa.String(length=128), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("code_state", sa.String(length=30), nullable=False, server_default="PENDING_SYNC"),
        sa.Column("delayed_by_readiness", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("provider_code_ref", sa.String(length=120), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # 14. lock_unlock_events
    op.create_table(
        "lock_unlock_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("access_code_id", sa.Uuid(), nullable=True),
        sa.Column("booking_id", sa.Uuid(), nullable=True),
        sa.Column("provider_event_id", sa.String(length=120), nullable=False),
        sa.Column("event_outcome", sa.String(length=35), nullable=False),
        sa.Column("triggered_first_checkin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["access_code_id"], ["access_codes.id"]),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider_event_id"),
    )

    # 15. booking_extensions
    op.create_table(
        "booking_extensions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("old_check_out_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_check_out_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_buffer_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fee_vnd", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING_PAYMENT"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # 16. lost_item_requests
    op.create_table(
        "lost_item_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_code", sa.String(length=24), nullable=False),
        sa.Column("booking_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("item_description", sa.Text(), nullable=False),
        sa.Column("approved_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="SUBMITTED"),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_code"),
    )

    # 17. maintenance_blocks
    op.create_table(
        "maintenance_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # 18. scheduled_jobs
    op.create_table(
        "scheduled_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_type", sa.String(length=40), nullable=False),
        sa.Column("target_type", sa.String(length=30), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=140), nullable=False),
        sa.Column("run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key"),
    )
    op.create_index("idx_scheduled_jobs_due", "scheduled_jobs", ["status", "run_at"], unique=False)

    # 19. audit_logs
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("reference_type", sa.String(length=30), nullable=False),
        sa.Column("reference_code", sa.String(length=40), nullable=False),
        sa.Column("access_code_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_table("audit_logs")
    op.drop_index("idx_scheduled_jobs_due", table_name="scheduled_jobs")
    op.drop_table("scheduled_jobs")
    op.drop_table("maintenance_blocks")
    op.drop_table("lost_item_requests")
    op.drop_table("booking_extensions")
    op.drop_table("lock_unlock_events")
    op.drop_table("access_codes")
    op.drop_table("payment_transactions")
    op.drop_index("uq_single_remaining_request_per_booking", table_name="payment_intents")
    op.drop_table("payment_intents")

    if dialect == "sqlite":
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_room_slot_no_overlap_ins;"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS trg_room_slot_no_overlap_upd;"))

    op.drop_table("room_schedule_slots")
    op.drop_table("stay_guests")
    op.drop_table("age_verification_records")
    op.drop_table("booking_rule_snapshots")
    op.drop_table("bookings")
    op.drop_table("house_rule_versions")
    op.drop_table("room_package_prices")
    op.drop_table("rooms")
    op.drop_table("users")
    op.drop_table("homestays")
