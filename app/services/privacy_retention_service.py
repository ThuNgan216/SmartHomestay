# -*- coding: utf-8 -*-
"""Dịch vụ Thu thập Người ở cùng (stay_guests), Quyền riêng tư (Luật 91/2025/QH15) & Ẩn danh hóa 12 tháng."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgeVerificationRecord, Booking, Room, StayGuest, User
from app.domain.schedule import add_calendar_months, ensure_vn_tz
from app.services.audit_service import AuditService
from app.services.pin_crypto import decrypt_pin, encrypt_pin

RETENTION_MONTHS = 12  # Chính sách lưu trữ 12 tháng theo lịch đã được chủ homestay phê duyệt
PRIVACY_POLICY_VERSION = "PDPL-12M-V1"
RETENTION_POLICY_NOTICE_VI = (
    "Thông báo xử lý dữ liệu cá nhân: Thông tin người ở cùng chỉ phục vụ quản lý lưu trú tại homestay "
    "(tạm thời chưa gửi tự động lên cổng công an ở phiên bản v1) và được lưu trữ theo chính sách 12 tháng "
    "đã được chủ homestay phê duyệt, phù hợp mục đích xử lý theo Luật 91/2025/QH15."
)


class PrivacyRetentionService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()

    def add_stay_guest(
        self,
        session: Session,
        *,
        booking: Booking,
        actor_guest: User,
        is_primary_guest: bool,
        full_name: str,
        gender: str,
        date_of_birth: date,
        nationality_code: str,
        document_type: str,
        document_number: str,
        consent_accepted: bool,
        now: datetime,
    ) -> StayGuest:
        """Thu thập 1 người ở cùng sau khi khách đã đọc thông báo và đồng ý xử lý dữ liệu."""
        if not consent_accepted:
            raise ValueError("PRIVACY_CONSENT_REQUIRED")
        if gender not in ("MALE", "FEMALE", "OTHER"):
            raise ValueError("INVALID_GENDER")
        if document_type not in ("CCCD", "PASSPORT"):
            raise ValueError("INVALID_DOCUMENT_TYPE")
        if not full_name.strip() or not document_number.strip():
            raise ValueError("MISSING_GUEST_FIELDS")

        room = session.get(Room, booking.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        current_count = len(
            session.scalars(select(StayGuest).where(StayGuest.booking_id == booking.id)).all()
        )
        if current_count >= room.max_guests:
            raise ValueError("MAX_GUESTS_EXCEEDED")

        now_vn = ensure_vn_tz(now)
        if booking.privacy_consent_at is None:
            booking.privacy_consent_at = now_vn
            booking.privacy_consent_by_user_id = actor_guest.id
            booking.privacy_policy_version = PRIVACY_POLICY_VERSION

        sg = StayGuest(
            booking_id=booking.id,
            is_primary_guest=is_primary_guest,
            full_name=full_name.strip(),
            gender=gender,
            date_of_birth=date_of_birth,
            nationality_code=nationality_code.strip().upper()[:10] or "VN",
            document_type=document_type,
            document_number_enc=encrypt_pin(document_number.strip()),
        )
        session.add(sg)
        session.flush()

        self.audit.log_action(
            session,
            actor_user_id=actor_guest.id,
            actor_role=actor_guest.role,
            action="ADD_STAY_GUEST",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            created_at=now_vn,
            reason="Khách đồng ý thông báo và khai báo thông tin người lưu trú (lưu trữ 12 tháng).",
        )
        session.flush()
        return sg

    @staticmethod
    def list_stay_guests(session: Session, *, booking: Booking) -> list[dict[str, Any]]:
        rows = session.scalars(select(StayGuest).where(StayGuest.booking_id == booking.id)).all()
        out: list[dict[str, Any]] = []
        for sg in rows:
            masked_doc = "ANONYMIZED"
            if sg.anonymized_at is None and sg.document_number_enc != "ANONYMIZED":
                try:
                    raw = decrypt_pin(sg.document_number_enc)
                    masked_doc = ("*" * max(0, len(raw) - 4)) + raw[-4:]
                except Exception:
                    masked_doc = "****"
            out.append(
                {
                    "id": str(sg.id),
                    "is_primary_guest": sg.is_primary_guest,
                    "full_name": sg.full_name,
                    "gender": sg.gender,
                    "date_of_birth": sg.date_of_birth.isoformat(),
                    "nationality_code": sg.nationality_code,
                    "document_type": sg.document_type,
                    "document_number_masked": masked_doc,
                    "anonymized": sg.anonymized_at is not None,
                }
            )
        return out

    def submit_privacy_request(
        self,
        session: Session,
        *,
        guest: User,
        request_type: str,
        new_full_name: str | None,
        new_phone: str | None,
        reason: str,
        now: datetime,
    ) -> dict[str, Any]:
        """Xử lý quyền xem, sửa, rút đồng ý hoặc yêu cầu xóa/ẩn danh hóa dữ liệu theo Luật 91/2025/QH15."""
        now_vn = ensure_vn_tz(now)
        if request_type not in ("VIEW", "UPDATE", "WITHDRAW_CONSENT", "DELETE_OR_RESTRICT"):
            raise ValueError("INVALID_PRIVACY_REQUEST_TYPE")

        bookings = session.scalars(select(Booking).where(Booking.guest_user_id == guest.id)).all()

        if request_type == "VIEW":
            self.audit.log_action(
                session,
                actor_user_id=guest.id,
                actor_role=guest.role,
                action="PRIVACY_REQUEST_VIEW",
                reference_type="USER",
                reference_code=guest.phone[:40],
                created_at=now_vn,
                reason="Khách xem dữ liệu cá nhân và chính sách lưu trữ 12 tháng.",
            )
            return {
                "request_type": "VIEW",
                "retention_policy_vi": RETENTION_POLICY_NOTICE_VI,
                "user": {"full_name": guest.full_name, "phone": guest.phone, "debt_blocked": guest.debt_blocked},
                "bookings_count": len(bookings),
                "anonymized_bookings_count": sum(1 for b in bookings if b.anonymized_at is not None),
            }

        if request_type == "UPDATE":
            if new_full_name and new_full_name.strip():
                guest.full_name = new_full_name.strip()
            if new_phone and new_phone.strip():
                guest.phone = new_phone.strip()
            self.audit.log_action(
                session,
                actor_user_id=guest.id,
                actor_role=guest.role,
                action="PRIVACY_REQUEST_UPDATE",
                reference_type="USER",
                reference_code=guest.phone[:40],
                created_at=now_vn,
                reason=reason.strip() or "Khách cập nhật thông tin cá nhân.",
            )
            session.flush()
            return {"request_type": "UPDATE", "full_name": guest.full_name, "phone": guest.phone}

        # WITHDRAW_CONSENT / DELETE_OR_RESTRICT
        anonymized_count = 0
        deferred_count = 0
        for b in bookings:
            if b.lifecycle_status in ("PENDING_DEPOSIT", "CONFIRMED", "CHECKED_IN") or b.remaining_payment_status == "OVERDUE_DEBT":
                deferred_count += 1
                continue
            if b.anonymized_at is None:
                self._anonymize_single_booking(session, b, now_vn)
                anonymized_count += 1

        self.audit.log_action(
            session,
            actor_user_id=guest.id,
            actor_role=guest.role,
            action=f"PRIVACY_REQUEST_{request_type}",
            reference_type="USER",
            reference_code=guest.phone[:40],
            created_at=now_vn,
            reason=f"{reason.strip() or request_type} (Ẩn danh hóa: {anonymized_count}, hoãn do đang hiệu lực/nợ: {deferred_count}; giữ chứng từ kế toán).",
        )
        session.flush()
        return {
            "request_type": request_type,
            "anonymized_bookings_count": anonymized_count,
            "deferred_active_or_debt_count": deferred_count,
            "accounting_records_preserved": True,
        }

    @staticmethod
    def _anonymize_single_booking(session: Session, booking: Booking, now_vn: datetime) -> None:
        booking.guest_full_name = "ANONYMIZED"
        booking.guest_phone = "ANONYMIZED"
        booking.anonymized_at = now_vn

        age_record = session.scalar(
            select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
        )
        if age_record is not None:
            age_record.document_number_enc = None

        stay_guests = session.scalars(
            select(StayGuest).where(StayGuest.booking_id == booking.id, StayGuest.anonymized_at.is_(None))
        ).all()
        for sg in stay_guests:
            sg.full_name = "ANONYMIZED"
            sg.document_number_enc = "ANONYMIZED"
            sg.date_of_birth = date(1900, 1, 1)
            sg.anonymized_at = now_vn

    @staticmethod
    def schedule_booking_anonymization(session: Session, *, booking: Booking, now: datetime) -> None:
        """Lên lịch bền vững tác vụ ANONYMIZE_EXPIRED_GUEST_DATA sau đúng 12 tháng theo lịch kể từ trả phòng."""
        from app.services.job_scheduler_service import JobSchedulerService

        now_vn = ensure_vn_tz(now)
        run_at = add_calendar_months(ensure_vn_tz(booking.check_out_at), RETENTION_MONTHS)
        JobSchedulerService.schedule_job(
            session,
            job_type="ANONYMIZE_EXPIRED_GUEST_DATA",
            target_type="BOOKING",
            target_id=booking.id,
            dedupe_key=f"ANONYMIZE_BOOKING:{booking.id}",
            run_at=run_at,
            now=now_vn,
        )

    def anonymize_expired_guest_data(
        self, session: Session, *, now: datetime, target_booking_id: uuid.UUID | None = None
    ) -> int:
        """
        Ẩn danh hóa Booking và StayGuest đã đủ 12 tháng theo lịch kể từ ngày trả phòng.
        Theo đặc tả hiện tại, lượt đặt vẫn được ẩn danh hóa sau 12 tháng (kể cả khi đang OVERDUE_DEBT),
        đồng thời giữ nguyên chứng từ kế toán (payment_intents, payment_transactions).
        """
        now_vn = ensure_vn_tz(now)
        stmt = select(Booking).where(Booking.anonymized_at.is_(None))
        if target_booking_id is not None:
            stmt = stmt.where(Booking.id == target_booking_id)

        candidates = session.scalars(stmt).all()
        count = 0
        for b in candidates:
            due_at = add_calendar_months(ensure_vn_tz(b.check_out_at), RETENTION_MONTHS)
            if due_at > now_vn:
                continue
            self._anonymize_single_booking(session, b, now_vn)
            self.audit.log_action(
                session,
                actor_user_id=None,
                actor_role="SYSTEM",
                action="ANONYMIZE_BOOKING_AND_STAY_GUESTS",
                reference_type="BOOKING",
                reference_code=b.booking_code,
                created_at=now_vn,
                reason="Ẩn danh hóa dữ liệu cá nhân sau 12 tháng theo chính sách đã duyệt (giữ chứng từ kế toán).",
            )
            count += 1
        session.flush()
        return count
