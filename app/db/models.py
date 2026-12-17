# -*- coding: utf-8 -*-
"""Mô hình ORM SQLAlchemy 2.0 cho toàn bộ lược đồ Smart Homestay (tương thích PostgreSQL 16 & SQLite)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


class Homestay(Base):
    __tablename__ = "homestays"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    support_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    cancellation_policy_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    policy_text_vi: Mapped[str] = mapped_column(Text, nullable=False)
    current_general_rule_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    homestay_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("homestays.id"), nullable=True)
    email_or_phone: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    permissions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    debt_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    homestay_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("homestays.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    max_guests: Mapped[int] = mapped_column(Integer, CheckConstraint("max_guests > 0"), nullable=False)
    smart_lock_device_id: Mapped[str] = mapped_column(String(100), nullable=False)
    lock_capabilities_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(30), nullable=False, default="READY")
    extension_hourly_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=120000)
    current_room_rule_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    last_checkin_pin_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    staff_cleaning_pin_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RoomPackagePrice(Base):
    __tablename__ = "room_package_prices"
    __table_args__ = (UniqueConstraint("room_id", "package_code", name="uq_room_package"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    package_code: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_vnd: Mapped[int] = mapped_column(Integer, CheckConstraint("price_vnd > 0"), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class HouseRuleVersion(Base):
    __tablename__ = "house_rule_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    homestay_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("homestays.id"), nullable=False)
    room_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_vi: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    guest_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    guest_full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    guest_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    package_code: Mapped[str] = mapped_column(String(20), nullable=False)
    check_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    check_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    buffer_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quoted_total_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    deposit_required_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    paid_amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refunded_amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT")
    age_check_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNVERIFIED")
    deposit_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNPAID")
    remaining_payment_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_REQUESTED")
    lock_sync_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_CREATED")
    code_delivery_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING_CONDITIONS")
    cleaning_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_STARTED")
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checkin_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    checkin_confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    cleaning_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cleaning_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    no_show_marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    no_show_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    privacy_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    privacy_consent_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    privacy_policy_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BookingRuleSnapshot(Base):
    __tablename__ = "booking_rule_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), unique=True, nullable=False)
    general_rule_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    room_rule_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    combined_rules_text_vi: Mapped[str] = mapped_column(Text, nullable=False)
    cancellation_policy_text_vi: Mapped[str] = mapped_column(Text, nullable=False)
    cancellation_policy_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AgeVerificationRecord(Base):
    __tablename__ = "age_verification_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    is_adult: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    image_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    image_consent_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    image_consent_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    document_number_enc: Mapped[str | None] = mapped_column(Text, nullable=True)


class StayGuest(Base):
    __tablename__ = "stay_guests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=False)
    is_primary_guest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    gender: Mapped[str] = mapped_column(String(15), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    nationality_code: Mapped[str] = mapped_column(String(10), nullable=False, default="VN")
    document_type: Mapped[str] = mapped_column(String(20), nullable=False)
    document_number_enc: Mapped[str] = mapped_column(Text, nullable=False)
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RoomScheduleSlot(Base):
    __tablename__ = "room_schedule_slots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    slot_type: Mapped[str] = mapped_column(String(30), nullable=False)
    occupied_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    occupied_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=True)
    lost_item_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    maintenance_block_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)


class PaymentIntent(Base):
    __tablename__ = "payment_intents"
    __table_args__ = (
        Index(
            "uq_single_remaining_request_per_booking",
            "booking_id",
            unique=True,
            sqlite_where=text("expected_purpose = 'REMAINING_50'"),
            postgresql_where=text("expected_purpose = 'REMAINING_50'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    intent_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=False)
    extension_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    expected_purpose: Mapped[str] = mapped_column(String(30), nullable=False)
    expected_amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN")
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    __table_args__ = (UniqueConstraint("provider_name", "provider_txn_id", name="uq_provider_txn"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    payment_intent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("payment_intents.id"), nullable=True)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=True)
    provider_name: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_txn_id: Mapped[str] = mapped_column(String(120), nullable=False)
    reported_purpose: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    provider_paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    webhook_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(35), nullable=False)
    mismatch_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reconciliation_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class AccessCode(Base):
    __tablename__ = "access_codes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    code_type: Mapped[str] = mapped_column(String(25), nullable=False)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=True)
    lost_item_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    encrypted_pin: Mapped[str] = mapped_column(Text, nullable=False)
    pin_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    code_state: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING_SYNC")
    delayed_by_readiness: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider_code_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LockUnlockEvent(Base):
    __tablename__ = "lock_unlock_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    access_code_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("access_codes.id"), nullable=True)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=True)
    provider_event_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    event_outcome: Mapped[str] = mapped_column(String(35), nullable=False)
    triggered_first_checkin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BookingExtension(Base):
    __tablename__ = "booking_extensions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=False)
    old_check_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    new_check_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    new_buffer_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fee_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING_PAYMENT")


class LostItemRequest(Base):
    __tablename__ = "lost_item_requests"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    request_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), nullable=False)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    item_description: Mapped[str] = mapped_column(Text, nullable=False)
    approved_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="SUBMITTED")


class MaintenanceBlock(Base):
    __tablename__ = "maintenance_blocks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    room_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("rooms.id"), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)


class ScheduledJob(Base):
    __tablename__ = "scheduled_jobs"
    __table_args__ = (Index("idx_scheduled_jobs_due", "status", "run_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    job_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class JobOutboxRecord(Base):
    __tablename__ = "job_outbox_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    idempotency_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("scheduled_jobs.id"), nullable=False)
    effect_type: Mapped[str] = mapped_column(String(40), nullable=False)
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(30), nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    reference_type: Mapped[str] = mapped_column(String(30), nullable=False)
    reference_code: Mapped[str] = mapped_column(String(40), nullable=False)
    access_code_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BookingPassRecipient(Base):
    """Thông tin kênh & người nhận mã cửa (6 số) cho từng lượt đặt — tách biệt hoàn toàn với hồ sơ User."""

    __tablename__ = "booking_pass_recipients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=_uuid)
    booking_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("bookings.id"), unique=True, nullable=False)
    delivery_channel: Mapped[str] = mapped_column(String(20), nullable=False)  # EMAIL | SMS | ZALO
    recipient_contact: Mapped[str] = mapped_column(String(120), nullable=False)
    otp_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def init_db_constraints(engine: Any) -> None:
    """Tạo bảng và cài đặt ràng buộc chống trùng khoảng thời gian theo từng loại DB."""
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist;"))
            conn.execute(
                text(
                    """
                    DO $$
                    BEGIN
                        IF NOT EXISTS (
                            SELECT 1 FROM pg_constraint WHERE conname = 'excl_room_active_time_overlap'
                        ) THEN
                            ALTER TABLE room_schedule_slots
                            ADD CONSTRAINT excl_room_active_time_overlap
                            EXCLUDE USING gist (
                                room_id WITH =,
                                tstzrange(occupied_start_at, occupied_end_at, '[)') WITH &&
                            ) WHERE (is_active = TRUE);
                        END IF;
                    END $$;
                    """
                )
            )
        elif engine.dialect.name == "sqlite":
            # Trigger chống giao thoa khoảng thời gian cho bản demo SQLite (không thay thế PostgreSQL GiST)
            conn.execute(
                text(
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
            conn.execute(
                text(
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
