# -*- coding: utf-8 -*-
"""Dịch vụ mã cửa 6 chữ số (SYNCED/ACTIVATED/REVOKED), check-in mở cửa lần đầu & thu 50% còn lại."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.adapters.email_smtp import is_smtp_configured, send_checkin_pin_email
from app.adapters.registry import get_adapters
from app.config import VN_TZ
from app.db.models import AccessCode, Booking, BookingPassRecipient, Homestay, LockUnlockEvent, Room
from app.domain.schedule import CODE_DELIVERY_LEAD_MINUTES, ensure_vn_tz
from app.services.audit_service import AuditService
from app.services.job_scheduler_service import JobSchedulerService
from app.services.payment_service import PaymentService
from app.services.pin_crypto import decrypt_pin, encrypt_pin, hash_pin


class AccessCodeService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()
        self.scheduler = JobSchedulerService()
        self.payment_svc = PaymentService(self.audit)

    @staticmethod
    def _generate_distinct_6_digit_pin(room: Room, session: Session) -> str:
        active_hashes = set(
            session.scalars(
                select(AccessCode.pin_hash).where(
                    AccessCode.room_id == room.id,
                    AccessCode.code_state.in_(["PENDING_SYNC", "SYNCED", "ACTIVATED"]),
                )
            ).all()
        )
        if room.last_checkin_pin_hash:
            active_hashes.add(room.last_checkin_pin_hash)

        for _ in range(50):
            pin = f"{secrets.randbelow(900000) + 100000:06d}"
            if hash_pin(pin) not in active_hashes:
                return pin
        raise RuntimeError("Không thể sinh mã PIN 6 chữ số không trùng.")

    def issue_and_sync_checkin_code(self, session: Session, booking: Booking, now: datetime) -> AccessCode:
        existing = session.scalar(
            select(AccessCode).where(
                AccessCode.booking_id == booking.id,
                AccessCode.code_type == "BOOKING_CHECKIN",
                AccessCode.code_state.in_(["PENDING_SYNC", "SYNCED", "ACTIVATED"]),
            )
        )
        if existing is not None:
            return existing

        room = session.get(Room, booking.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        pin = self._generate_distinct_6_digit_pin(room, session)
        pin_h = hash_pin(pin)
        adapters = get_adapters()
        valid_from = booking.check_in_at.astimezone(VN_TZ) if booking.check_in_at.tzinfo else booking.check_in_at.replace(tzinfo=VN_TZ)
        valid_until = booking.buffer_end_at.astimezone(VN_TZ) if booking.buffer_end_at.tzinfo else booking.buffer_end_at.replace(tzinfo=VN_TZ)

        sync_res = adapters.lock.sync_code(room.smart_lock_device_id, pin, valid_from, valid_until)
        code = AccessCode(
            room_id=room.id,
            code_type="BOOKING_CHECKIN",
            booking_id=booking.id,
            encrypted_pin=encrypt_pin(pin),
            pin_hash=pin_h,
            valid_from=valid_from,
            valid_until=valid_until,
            code_state="SYNCED" if sync_res.ok else "SYNC_FAILED",
            provider_code_ref=sync_res.provider_code_ref,
            synced_at=now if sync_res.ok else None,
        )
        session.add(code)
        session.flush()

        room.last_checkin_pin_hash = pin_h
        if not sync_res.ok:
            booking.lock_sync_status = "SYNC_FAILED"
            booking.code_delivery_status = "WITHHELD_LOCK_ERROR"
            homestay = session.get(Homestay, room.homestay_id)
            adapters.notif.alert_manager(
                homestay.support_phone if homestay else "0901234567",
                "LOCK_SYNC_FAILED",
                f"Lỗi đồng bộ khóa phòng {room.code} cho lượt {booking.booking_code}: {sync_res.error_message}",
            )
            return code

        booking.lock_sync_status = "SYNCED"
        deliver_at = valid_from - timedelta(minutes=CODE_DELIVERY_LEAD_MINUTES)

        # Đặt sát giờ dưới 15 phút -> gửi ngay khi đã cọc 50% và khóa đồng bộ
        if now >= deliver_at:
            pass_recipient = session.scalar(
                select(BookingPassRecipient).where(BookingPassRecipient.booking_id == booking.id)
            )
            target_contact = (
                f"[{pass_recipient.delivery_channel}] {pass_recipient.recipient_contact}"
                if pass_recipient is not None
                else booking.guest_phone
            )
            if pass_recipient is not None and pass_recipient.delivery_channel == "EMAIL" and is_smtp_configured():
                try:
                    send_checkin_pin_email(
                        to_email=pass_recipient.recipient_contact,
                        booking_code=booking.booking_code,
                        pin=pin,
                        room_code=room.code,
                        check_in_label=ensure_vn_tz(booking.check_in_at).strftime("%H:%M (%d/%m/%Y)"),
                    )
                except Exception:
                    pass
            adapters.notif.send_checkin_code(target_contact, booking.booking_code, pin)
            code.delivered_at = now
            booking.code_delivery_status = "DELIVERED"
        else:
            booking.code_delivery_status = "SCHEDULED"
            self.scheduler.schedule_job(
                session,
                job_type="DELIVER_CHECKIN_CODE",
                target_type="BOOKING",
                target_id=booking.id,
                dedupe_key=f"DELIVER_CODE:{booking.id}",
                run_at=deliver_at,
                now=now,
            )

        # Nếu đã chạm giờ nhận phòng và phòng READY -> kích hoạt mở cửa ngay (không chờ 50% còn lại)
        if now >= valid_from and room.readiness_status == "READY" and code.provider_code_ref:
            if adapters.lock.activate_code(room.smart_lock_device_id, code.provider_code_ref):
                code.code_state = "ACTIVATED"
                code.activated_at = now
                booking.lock_sync_status = "ACTIVATED"
        else:
            self.scheduler.schedule_job(
                session,
                job_type="ACTIVATE_ACCESS_CODE",
                target_type="ACCESS_CODE",
                target_id=code.id,
                dedupe_key=f"ACTIVATE_CODE:{code.id}",
                run_at=valid_from,
                now=now,
            )

        self.scheduler.schedule_job(
            session,
            job_type="MARK_CLEANING_AT_CHECKOUT",
            target_type="BOOKING",
            target_id=booking.id,
            dedupe_key=f"MARK_CLEANING:{booking.id}",
            run_at=booking.check_out_at,
            now=now,
        )
        self.scheduler.schedule_job(
            session,
            job_type="EXPIRE_ACCESS_CODE",
            target_type="ACCESS_CODE",
            target_id=code.id,
            dedupe_key=f"EXPIRE_CODE:{code.id}",
            run_at=valid_until,
            now=now,
        )
        self.audit.log_action(
            session,
            actor_user_id=None,
            actor_role="SYSTEM",
            action="CHECKIN_CODE_ISSUED",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            access_code_id=code.id,
            created_at=now,
        )
        return code

    def get_visible_pin_for_guest(self, session: Session, booking: Booking, now: datetime) -> str | None:
        """Khách xem lại mã khi đã nhận cọc 50%, khóa SYNCED/ACTIVATED và từ T-15p tới trước valid_until."""
        if booking.deposit_status != "PAID" or booking.lifecycle_status not in ("CONFIRMED", "CHECKED_IN"):
            return None
        code = session.scalar(
            select(AccessCode).where(
                AccessCode.booking_id == booking.id,
                AccessCode.code_type == "BOOKING_CHECKIN",
                AccessCode.code_state.in_(["SYNCED", "ACTIVATED"]),
            )
        )
        if code is None:
            return None
        valid_from = code.valid_from.astimezone(VN_TZ) if code.valid_from.tzinfo else code.valid_from.replace(tzinfo=VN_TZ)
        valid_until = code.valid_until.astimezone(VN_TZ) if code.valid_until.tzinfo else code.valid_until.replace(tzinfo=VN_TZ)
        deliver_at = valid_from - timedelta(minutes=CODE_DELIVERY_LEAD_MINUTES)
        if now >= deliver_at and now < valid_until:
            return decrypt_pin(code.encrypted_pin)
        return None

    def record_first_checkin_if_needed(
        self,
        session: Session,
        *,
        booking: Booking,
        source: str,
        now: datetime,
        confirmed_by_user_id: uuid.UUID | None = None,
    ) -> bool:
        """
        Ghi nhận check-in lần đầu và khởi tạo duy nhất 1 yêu cầu thanh toán 50% còn lại.
        Trả về True nếu đây là lần đầu ghi nhận check-in; False nếu đã check-in trước đó.
        """
        if booking.checked_in_at is not None:
            return False

        # Cập nhật nguyên tử có điều kiện để chỉ duy nhất 1 luồng ghi nhận check-in lần đầu
        res = session.execute(
            update(Booking)
            .where(Booking.id == booking.id, Booking.checked_in_at.is_(None))
            .values(
                checked_in_at=now,
                checkin_source=source,
                checkin_confirmed_by_user_id=confirmed_by_user_id,
                lifecycle_status="CHECKED_IN",
            )
        )
        if getattr(res, "rowcount", 0) != 1:
            session.refresh(booking)
            return False

        session.refresh(booking)
        room = session.get(Room, booking.room_id)
        if room is not None and room.readiness_status == "READY":
            room.readiness_status = "OCCUPIED"

        self.payment_svc.create_unique_remaining_request(session, booking=booking, now=now)
        session.flush()
        return True

    def handle_unlock_event(
        self,
        session: Session,
        *,
        provider_event_id: str,
        device_id: str,
        pin: str,
        occurred_at: datetime,
    ) -> dict[str, str]:
        existing_evt = session.scalar(
            select(LockUnlockEvent).where(LockUnlockEvent.provider_event_id == provider_event_id)
        )
        if existing_evt is not None:
            return {"status": "DUPLICATE_IGNORED", "outcome": existing_evt.event_outcome}

        room = session.scalar(select(Room).where(Room.smart_lock_device_id == device_id))
        if room is None:
            return {"status": "UNKNOWN_DEVICE", "outcome": "IGNORED"}

        pin_h = hash_pin(pin)
        code = session.scalar(
            select(AccessCode).where(
                AccessCode.room_id == room.id,
                AccessCode.pin_hash == pin_h,
                AccessCode.code_state == "ACTIVATED",
            )
        )

        if code is None:
            evt = LockUnlockEvent(
                room_id=room.id,
                access_code_id=None,
                booking_id=None,
                provider_event_id=provider_event_id,
                event_outcome="DENIED_WRONG_PIN",
                triggered_first_checkin=False,
                occurred_at=occurred_at,
            )
            session.add(evt)
            session.flush()
            return {"status": "RECORDED", "outcome": "DENIED_WRONG_PIN"}

        if code.code_type == "LOST_ITEM_TEMP":
            evt = LockUnlockEvent(
                room_id=room.id,
                access_code_id=code.id,
                booking_id=None,
                provider_event_id=provider_event_id,
                event_outcome="SUCCESS_TEMP_PIN",
                triggered_first_checkin=False,
                occurred_at=occurred_at,
            )
            session.add(evt)
            session.flush()
            return {"status": "RECORDED", "outcome": "SUCCESS_TEMP_PIN"}

        booking = session.get(Booking, code.booking_id) if code.booking_id else None
        first_checkin = False
        if booking is not None:
            first_checkin = self.record_first_checkin_if_needed(
                session, booking=booking, source="LOCK_FIRST_UNLOCK", now=occurred_at
            )

        evt = LockUnlockEvent(
            room_id=room.id,
            access_code_id=code.id,
            booking_id=booking.id if booking else None,
            provider_event_id=provider_event_id,
            event_outcome="SUCCESS_BOOKING_PIN",
            triggered_first_checkin=first_checkin,
            occurred_at=occurred_at,
        )
        session.add(evt)
        session.flush()
        return {"status": "RECORDED", "outcome": "SUCCESS_BOOKING_PIN", "first_checkin": str(first_checkin)}
