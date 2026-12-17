# -*- coding: utf-8 -*-
"""Dịch vụ Đặt phòng: tạo nháp, chốt giá & nội quy, giữ phòng 10 phút nguyên tử, báo lỗi khóa."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.db.models import (
    Booking,
    BookingExtension,
    BookingRuleSnapshot,
    Homestay,
    HouseRuleVersion,
    PaymentIntent,
    Room,
    RoomPackagePrice,
    RoomScheduleSlot,
    User,
)
from app.domain.pricing import calculate_package_price
from app.domain.schedule import BUFFER_MINUTES, HOLD_MINUTES, compute_stay_window, ensure_vn_tz
from app.services.audit_service import AuditService
from app.services.availability_service import AvailabilityService
from app.services.job_scheduler_service import JobSchedulerService
from app.services.payment_service import PaymentService


class RoomConflictError(Exception):
    pass


class BookingService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()
        self.avail = AvailabilityService()
        self.scheduler = JobSchedulerService()
        self.payment_svc = PaymentService(self.audit)

    def create_draft(
        self,
        session: Session,
        *,
        guest: User,
        room_id: uuid.UUID,
        package_code: str,
        check_in_date: date,
        check_in_time: time | None,
        guest_full_name: str,
        guest_phone: str,
        rules_accepted: bool,
        now: datetime,
        check_out_date: date | None = None,
    ) -> Booking:
        if guest.debt_blocked:
            raise PermissionError("DEBT_BLOCKED")
        if not rules_accepted:
            raise ValueError("RULES_NOT_ACCEPTED")

        room = session.get(Room, room_id)
        if room is None or not room.is_published:
            raise ValueError("ROOM_NOT_FOUND")

        lookup_pkg = "OVERNIGHT" if package_code == "MULTI_DAY" else package_code
        price_row = session.scalar(
            select(RoomPackagePrice).where(
                RoomPackagePrice.room_id == room.id,
                RoomPackagePrice.package_code == lookup_pkg,
            )
        )
        if price_row is None:
            raise ValueError("PACKAGE_NOT_CONFIGURED")

        homestay = session.get(Homestay, room.homestay_id)
        if homestay is None:
            raise ValueError("HOMESTAY_NOT_FOUND")

        window = compute_stay_window(package_code, check_in_date, check_in_time, check_out_date)
        if package_code == "MULTI_DAY":
            eff_out = check_out_date if (check_out_date is not None and check_out_date > check_in_date) else (check_in_date + timedelta(days=1))
            nights = max(1, (eff_out - check_in_date).days)
            total_vnd = price_row.price_vnd * nights
        else:
            total_vnd = price_row.price_vnd
        bd = calculate_package_price(total_vnd)
        code = f"SH-{now.strftime('%y%m%d')}-{uuid.uuid4().hex[:5].upper()}"

        booking = Booking(
            booking_code=code,
            guest_user_id=guest.id,
            room_id=room.id,
            guest_full_name=guest_full_name.strip(),
            guest_phone=guest_phone.strip(),
            package_code=package_code,
            check_in_at=window.check_in_at,
            check_out_at=window.check_out_at,
            buffer_end_at=window.buffer_end_at,
            quoted_total_vnd=bd.total_vnd,
            deposit_required_vnd=bd.deposit_50_vnd,
            lifecycle_status="DRAFT",
            age_check_status="UNVERIFIED",
            deposit_status="UNPAID",
            remaining_payment_status="NOT_REQUESTED",
            lock_sync_status="NOT_CREATED",
            code_delivery_status="PENDING_CONDITIONS",
            cleaning_status="NOT_STARTED",
            created_at=now,
        )
        session.add(booking)
        session.flush()

        gen_rule = (
            session.get(HouseRuleVersion, homestay.current_general_rule_version_id)
            if homestay.current_general_rule_version_id
            else None
        )
        snap = BookingRuleSnapshot(
            booking_id=booking.id,
            general_rule_version_id=gen_rule.id if gen_rule else uuid.uuid4(),
            room_rule_version_id=room.current_room_rule_version_id,
            combined_rules_text_vi=gen_rule.content_vi if gen_rule else "",
            cancellation_policy_text_vi=homestay.policy_text_vi,
            cancellation_policy_snapshot_json=dict(homestay.cancellation_policy_json),
            accepted_at=now,
        )
        session.add(snap)
        session.flush()
        return booking

    def start_deposit_hold(
        self, session: Session, *, booking: Booking, now: datetime
    ) -> tuple[PaymentIntent, str]:
        """
        Chỉ bắt đầu đếm ngược giữ chỗ 10 phút khi khách đã xác minh đủ 18 tuổi VÀ bấm bắt đầu thanh toán cọc.
        Thực hiện khóa slot nguyên tử chống đặt trùng phòng.
        """
        if booking.age_check_status != "VERIFIED_ADULT":
            raise PermissionError("AGE_NOT_VERIFIED")
        if booking.lifecycle_status in ("STOPPED_UNDERAGE", "CANCELLED", "NO_SHOW"):
            raise ValueError("BOOKING_NOT_PAYABLE")

        self.avail.release_expired_holds(session, now)

        # Nếu lượt đặt đã ở PENDING_DEPOSIT còn hạn 10 phút -> cho phép thử lại thanh toán
        if booking.lifecycle_status == "PENDING_DEPOSIT" and booking.hold_expires_at and now <= booking.hold_expires_at:
            intent = self.payment_svc.create_deposit_intent(session, booking=booking, now=now)
            url = get_adapters().payment.create_checkout_url(intent.intent_code, intent.expected_amount_vnd, "DEPOSIT_50")
            return intent, url

        hold_expires = now + timedelta(minutes=HOLD_MINUTES)
        slot = RoomScheduleSlot(
            room_id=booking.room_id,
            slot_type="BOOKING_HOLD",
            occupied_start_at=booking.check_in_at,
            occupied_end_at=booking.buffer_end_at,
            hold_expires_at=hold_expires,
            is_active=True,
            booking_id=booking.id,
        )
        try:
            session.add(slot)
            session.flush()
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            raise RoomConflictError("Khung giờ bạn chọn vừa được khách khác giữ chỗ hoặc đặt trước.") from exc

        booking.lifecycle_status = "PENDING_DEPOSIT"
        booking.hold_expires_at = hold_expires
        intent = self.payment_svc.create_deposit_intent(session, booking=booking, now=now)
        self.scheduler.schedule_job(
            session,
            job_type="EXPIRE_BOOKING_HOLD",
            target_type="BOOKING",
            target_id=booking.id,
            dedupe_key=f"EXPIRE_HOLD:{booking.id}",
            run_at=hold_expires,
            now=now,
        )
        session.flush()
        url = get_adapters().payment.create_checkout_url(intent.intent_code, intent.expected_amount_vnd, "DEPOSIT_50")
        return intent, url

    def quote_extension(
        self,
        session: Session,
        *,
        booking: Booking,
        extra_hours: int,
        now: datetime,
    ) -> dict[str, object]:
        """Kiểm tra khoảng ở thêm + 15 phút đệm mới trên room_schedule_slots và tính phí gia hạn."""
        if booking.lifecycle_status not in ("CONFIRMED", "CHECKED_IN"):
            raise ValueError("BOOKING_CANNOT_EXTEND")
        if extra_hours < 1 or extra_hours > 12:
            raise ValueError("INVALID_EXTENSION_HOURS")

        room = session.get(Room, booking.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        old_out = ensure_vn_tz(booking.check_out_at)
        new_out = old_out + timedelta(hours=extra_hours)
        new_buf = new_out + timedelta(minutes=BUFFER_MINUTES)

        # Kiểm tra xung đột với mọi slot hoạt động khác của cùng phòng (trừ slot của chính booking này)
        now_vn = ensure_vn_tz(now)
        self.avail.release_expired_holds(session, now_vn)
        conflict = session.scalar(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.room_id == room.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                (RoomScheduleSlot.booking_id != booking.id) | (RoomScheduleSlot.booking_id.is_(None)),
                RoomScheduleSlot.occupied_start_at < new_buf,
                RoomScheduleSlot.occupied_end_at > old_out,
            )
        )
        if conflict is not None:
            raise RoomConflictError("Khoảng gia hạn và 15 phút đệm trùng với lượt đặt hoặc lịch giữ kế tiếp.")

        fee_vnd = extra_hours * room.extension_hourly_price_vnd
        return {
            "booking_code": booking.booking_code,
            "extra_hours": extra_hours,
            "old_check_out_at": old_out,
            "new_check_out_at": new_out,
            "new_buffer_end_at": new_buf,
            "fee_vnd": fee_vnd,
        }

    def create_extension_payment_intent(
        self,
        session: Session,
        *,
        booking: Booking,
        extra_hours: int,
        now: datetime,
    ) -> tuple[BookingExtension, PaymentIntent, str]:
        """Tạo yêu cầu gia hạn và lệnh thu EXTENSION_FEE (chưa cập nhật giờ trả cho tới khi thanh toán thành công)."""
        now_vn = ensure_vn_tz(now)
        q = self.quote_extension(session, booking=booking, extra_hours=extra_hours, now=now_vn)
        old_out = q["old_check_out_at"]
        new_out = q["new_check_out_at"]
        new_buf = q["new_buffer_end_at"]
        fee_vnd = q["fee_vnd"]
        assert isinstance(old_out, datetime) and isinstance(new_out, datetime) and isinstance(new_buf, datetime)
        assert isinstance(fee_vnd, int)

        ext = BookingExtension(
            booking_id=booking.id,
            old_check_out_at=old_out,
            new_check_out_at=new_out,
            new_buffer_end_at=new_buf,
            fee_vnd=fee_vnd,
            status="PENDING_PAYMENT",
        )
        session.add(ext)
        session.flush()

        intent = PaymentIntent(
            intent_code=f"EXT-{uuid.uuid4().hex[:12].upper()}",
            booking_id=booking.id,
            extension_id=ext.id,
            expected_purpose="EXTENSION_FEE",
            expected_amount_vnd=fee_vnd,
            expires_at=now_vn + timedelta(minutes=HOLD_MINUTES),
            status="OPEN",
            created_at=now_vn,
        )
        session.add(intent)
        session.flush()
        url = get_adapters().payment.create_checkout_url(intent.intent_code, fee_vnd, "EXTENSION_FEE")
        return ext, intent, url
