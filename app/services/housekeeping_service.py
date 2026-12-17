# -*- coding: utf-8 -*-
"""Dịch vụ Vận hành Dọn phòng, Trả phòng sớm, Quyền vào phòng STAFF_CLEANING_PIN & Điều kiện kép READY."""

from __future__ import annotations

import hmac
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.db.models import AccessCode, Booking, Homestay, Room, User
from app.domain.schedule import ensure_vn_tz
from app.services.audit_service import AuditService
from app.services.job_scheduler_service import JobSchedulerService
from app.services.pin_crypto import hash_pin


class HousekeepingService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()
        self.scheduler = JobSchedulerService()

    @staticmethod
    def verify_staff_cleaning_pin_access(room: Room, raw_pin: str) -> tuple[bool, str]:
        """
        Kiểm tra quyền mở cửa bằng STAFF_CLEANING_PIN của nhân viên dọn phòng:
        - CHỈ hợp lệ khi phòng đang ở trạng thái CLEANING_PENDING.
        - Từ chối hoàn toàn khi phòng đang OCCUPIED hoặc READY.
        """
        if not room.staff_cleaning_pin_hash or not raw_pin.isdigit() or len(raw_pin) != 6:
            return False, "DENIED_WRONG_PIN"
        candidate_hash = hash_pin(raw_pin)
        if not hmac.compare_digest(candidate_hash, room.staff_cleaning_pin_hash):
            return False, "DENIED_WRONG_PIN"
        if room.readiness_status != "CLEANING_PENDING":
            return False, "DENIED_STAFF_PIN_ROOM_NOT_CLEANING_PENDING"
        return True, "SUCCESS_STAFF_CLEANING_PIN"

    def guest_early_checkout(
        self,
        session: Session,
        *,
        booking: Booking,
        actor_user: User,
        now: datetime,
    ) -> dict[str, object]:
        """
        Khách báo trả phòng sớm:
        1. Thu hồi ngay mã check-in của khách (REVOKED) để không thể quay lại phòng khi nhân viên vào dọn.
        2. Hủy các tác vụ nền chưa chạy của lượt đặt.
        3. Chuyển phòng & lượt đặt sang CLEANING_PENDING; xử lý nợ nếu chưa trả 50% còn lại.
        """
        now_vn = ensure_vn_tz(now)
        if booking.lifecycle_status not in ("CONFIRMED", "CHECKED_IN"):
            raise ValueError("BOOKING_CANNOT_CHECKOUT")

        room = session.get(Room, booking.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        adapters = get_adapters()
        codes = session.scalars(
            select(AccessCode).where(
                AccessCode.booking_id == booking.id,
                AccessCode.code_type == "BOOKING_CHECKIN",
                AccessCode.code_state.notin_(["REVOKED", "EXPIRED"]),
            )
        ).all()

        for code in codes:
            if code.provider_code_ref:
                revoked_ok = adapters.lock.revoke_code(room.smart_lock_device_id, code.provider_code_ref)
                if not revoked_ok:
                    raise RuntimeError("LOCK_REVOKE_FAILED")
            code.code_state = "REVOKED"
            code.revoked_confirmed_at = now_vn
            self.scheduler.cancel_pending_jobs_for_target(session, code.id)

        self.scheduler.cancel_pending_jobs_for_target(session, booking.id)

        booking.lock_sync_status = "REVOKED"
        booking.cleaning_status = "CLEANING_PENDING"
        booking.lifecycle_status = "COMPLETED"
        room.readiness_status = "CLEANING_PENDING"

        if booking.remaining_payment_status == "AWAITING_PAYMENT":
            from app.services.payment_service import PaymentService

            PaymentService.mark_booking_overdue_and_schedule_reminders(session, booking=booking, now=now_vn)

        from app.services.privacy_retention_service import PrivacyRetentionService

        PrivacyRetentionService.schedule_booking_anonymization(session, booking=booking, now=now_vn)

        self.audit.log_action(
            session,
            actor_user_id=actor_user.id,
            actor_role=actor_user.role,
            action="GUEST_EARLY_CHECKOUT",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            created_at=now_vn,
            reason="Khách trả phòng sớm; đã thu hồi mã khách và chuyển phòng sang CLEANING_PENDING.",
        )
        session.flush()
        return {
            "booking_code": booking.booking_code,
            "lifecycle_status": booking.lifecycle_status,
            "lock_sync_status": booking.lock_sync_status,
            "room_readiness_status": room.readiness_status,
            "remaining_payment_status": booking.remaining_payment_status,
        }

    @staticmethod
    def list_cleaning_tasks(session: Session, *, homestay_id: uuid.UUID | None = None) -> list[dict[str, object]]:
        """
        Danh sách phòng CLEANING_PENDING cho nhân viên dọn phòng.
        TUYỆT ĐỐI KHÔNG chứa mã cửa khách, CCCD hay doanh thu.
        """
        stmt = select(Room).where(Room.readiness_status == "CLEANING_PENDING").order_by(Room.code.asc())
        if homestay_id is not None:
            stmt = stmt.where(Room.homestay_id == homestay_id)
        rooms = session.scalars(stmt).all()

        results: list[dict[str, object]] = []
        for room in rooms:
            active_old_code = session.scalar(
                select(AccessCode)
                .join(Booking, AccessCode.booking_id == Booking.id)
                .where(
                    AccessCode.room_id == room.id,
                    AccessCode.code_type == "BOOKING_CHECKIN",
                    Booking.lifecycle_status == "COMPLETED",
                    AccessCode.code_state.notin_(["EXPIRED", "REVOKED"]),
                )
            )
            latest_completed = session.scalar(
                select(Booking)
                .where(
                    Booking.room_id == room.id,
                    Booking.cleaning_status == "CLEANING_PENDING",
                )
                .order_by(Booking.check_out_at.desc())
            )
            next_booking = session.scalar(
                select(Booking)
                .where(
                    Booking.room_id == room.id,
                    Booking.lifecycle_status == "CONFIRMED",
                )
                .order_by(Booking.check_in_at.asc())
            )
            results.append(
                {
                    "room_id": str(room.id),
                    "room_code": room.code,
                    "room_name": room.name,
                    "readiness_status": room.readiness_status,
                    "cleaning_status": latest_completed.cleaning_status if latest_completed else "CLEANING_PENDING",
                    "previous_code_cleared": active_old_code is None,
                    "previous_code_valid_until": (
                        ensure_vn_tz(active_old_code.valid_until).isoformat() if active_old_code else None
                    ),
                    "next_checkin_at": (
                        ensure_vn_tz(next_booking.check_in_at).isoformat() if next_booking else None
                    ),
                }
            )
        return results

    def confirm_room_cleaned(
        self,
        session: Session,
        *,
        room_id: uuid.UUID,
        staff_user: User,
        now: datetime,
    ) -> dict[str, object]:
        """Xác nhận đã dọn xong phòng và kiểm tra điều kiện kép để chuyển READY."""
        now_vn = ensure_vn_tz(now)
        room = session.get(Room, room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")
        if room.readiness_status != "CLEANING_PENDING":
            raise ValueError("ROOM_NOT_CLEANING_PENDING")

        target_booking = session.scalar(
            select(Booking)
            .where(
                Booking.room_id == room.id,
                Booking.cleaning_status == "CLEANING_PENDING",
            )
            .order_by(Booking.check_out_at.desc())
        )
        if target_booking is not None:
            target_booking.cleaning_status = "CLEANED"
            target_booking.cleaning_confirmed_at = now_vn
            target_booking.cleaning_confirmed_by = staff_user.id

        self.audit.log_action(
            session,
            actor_user_id=staff_user.id,
            actor_role=staff_user.role,
            action="CONFIRM_ROOM_CLEANED",
            reference_type="ROOM",
            reference_code=room.code,
            created_at=now_vn,
            reason="Nhân viên xác nhận đã dọn xong phòng.",
        )

        transitioned, waiting_reason, activated_next_booking = self.try_transition_to_ready(
            session, room=room, now=now_vn
        )
        session.flush()
        return {
            "room_id": str(room.id),
            "room_code": room.code,
            "readiness_status": room.readiness_status,
            "cleaned_confirmed": True,
            "transitioned_to_ready": transitioned,
            "waiting_reason": waiting_reason,
            "activated_next_booking_code": activated_next_booking,
        }

    def try_transition_to_ready(
        self,
        session: Session,
        *,
        room: Room,
        now: datetime,
    ) -> tuple[bool, str | None, str | None]:
        """
        Điều kiện kép để phòng chuyển sang READY:
        1. Không còn mã khách của lượt đã kết thúc ở trạng thái chưa EXPIRED/REVOKED.
        2. Không còn lượt đặt nào của phòng ở trạng thái cleaning_status == 'CLEANING_PENDING'.
        Khi chuyển READY: tự động kích hoạt (ACTIVATED) mã của lượt khách kế tiếp nếu đã tới giờ nhận.
        """
        now_vn = ensure_vn_tz(now)
        if room.readiness_status != "CLEANING_PENDING":
            return False, "NOT_CLEANING_PENDING", None

        unexpired_old_code = session.scalar(
            select(AccessCode)
            .join(Booking, AccessCode.booking_id == Booking.id)
            .where(
                AccessCode.room_id == room.id,
                AccessCode.code_type == "BOOKING_CHECKIN",
                Booking.lifecycle_status == "COMPLETED",
                AccessCode.code_state.notin_(["EXPIRED", "REVOKED"]),
            )
        )
        if unexpired_old_code is not None:
            return False, "WAITING_PREVIOUS_CODE_EXPIRY", None

        uncleaned_booking = session.scalar(
            select(Booking).where(
                Booking.room_id == room.id,
                Booking.cleaning_status == "CLEANING_PENDING",
            )
        )
        if uncleaned_booking is not None:
            return False, "WAITING_CLEANING_CONFIRMATION", None

        room.readiness_status = "READY"

        # Nếu đã có lượt đặt kế tiếp tới giờ nhận mà mã đang chờ phòng READY -> kích hoạt ngay
        activated_next: str | None = None
        next_booking = session.scalar(
            select(Booking)
            .where(
                Booking.room_id == room.id,
                Booking.lifecycle_status == "CONFIRMED",
            )
            .order_by(Booking.check_in_at.asc())
        )
        if next_booking is not None and now_vn >= ensure_vn_tz(next_booking.check_in_at):
            next_code = session.scalar(
                select(AccessCode).where(
                    AccessCode.booking_id == next_booking.id,
                    AccessCode.code_type == "BOOKING_CHECKIN",
                    AccessCode.code_state == "SYNCED",
                )
            )
            if next_code is not None and next_code.provider_code_ref:
                adapters = get_adapters()
                if adapters.lock.activate_code(room.smart_lock_device_id, next_code.provider_code_ref):
                    next_code.code_state = "ACTIVATED"
                    next_code.activated_at = now_vn
                    next_code.delayed_by_readiness = False
                    next_booking.lock_sync_status = "ACTIVATED"
                    activated_next = next_booking.booking_code
                    adapters.notif.notify_guest(
                        next_booking.guest_phone,
                        next_booking.booking_code,
                        f"Phòng {room.code} đã sẵn sàng, mã cửa lượt {next_booking.booking_code} đã kích hoạt.",
                        idempotency_key=f"READY_ACTIVATED:{next_booking.booking_code}",
                    )

        session.flush()
        return True, None, activated_next

    @staticmethod
    def check_and_alert_late_cleaning(session: Session, *, room: Room, now: datetime) -> bool:
        """Cảnh báo quản lý và khách sắp nhận nếu phòng còn CLEANING_PENDING khi chạm giờ nhận lượt kế tiếp."""
        if room.readiness_status != "CLEANING_PENDING":
            return False
        now_vn = ensure_vn_tz(now)
        next_booking = session.scalar(
            select(Booking)
            .where(
                Booking.room_id == room.id,
                Booking.lifecycle_status == "CONFIRMED",
            )
            .order_by(Booking.check_in_at.asc())
        )
        if next_booking is None or now_vn < ensure_vn_tz(next_booking.check_in_at):
            return False

        adapters = get_adapters()
        homestay = session.get(Homestay, room.homestay_id)
        support_phone = homestay.support_phone if homestay else "0901234567"
        adapters.notif.alert_manager(
            support_phone,
            "LATE_CLEANING_IMPACT",
            f"Phòng {room.code} dọn trễ ảnh hưởng lượt kế tiếp {next_booking.booking_code}.",
            idempotency_key=f"LATE_CLEAN_MGR:{next_booking.booking_code}",
        )
        adapters.notif.notify_guest(
            next_booking.guest_phone,
            next_booking.booking_code,
            f"Phòng {room.code} đang hoàn tất dọn dẹp; vui lòng chọn phương án xử lý hoặc gọi quản lý {support_phone}.",
            idempotency_key=f"LATE_CLEAN_GUEST:{next_booking.booking_code}",
        )
        return True
