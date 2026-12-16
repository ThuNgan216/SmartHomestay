# -*- coding: utf-8 -*-
"""Dịch vụ Thanh toán: Lệnh thu, Đối chiếu 3 chiều Webhook, Hết hạn giữ chỗ & Tạo duy nhất 1 REMAINING_50."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.config import VN_TZ
from app.db.models import (
    AccessCode,
    Booking,
    BookingExtension,
    Homestay,
    PaymentIntent,
    PaymentTransaction,
    Room,
    RoomScheduleSlot,
    User,
)
from app.domain.schedule import ensure_vn_tz
from app.ports.payment_gateway import VerifiedPaymentWebhook
from app.services.audit_service import AuditService


class PaymentService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()

    @staticmethod
    def create_deposit_intent(session: Session, *, booking: Booking, now: datetime) -> PaymentIntent:
        existing = session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.booking_id == booking.id,
                PaymentIntent.expected_purpose == "DEPOSIT_50",
                PaymentIntent.status == "OPEN",
            )
        )
        if existing is not None:
            return existing

        intent = PaymentIntent(
            intent_code=f"INT-DEP-{booking.booking_code}-{uuid.uuid4().hex[:6].upper()}",
            booking_id=booking.id,
            expected_purpose="DEPOSIT_50",
            expected_amount_vnd=booking.deposit_required_vnd,
            expires_at=booking.hold_expires_at,
            status="OPEN",
            created_at=now,
        )
        session.add(intent)
        session.flush()
        return intent

    def create_unique_remaining_request(
        self, session: Session, *, booking: Booking, now: datetime
    ) -> PaymentIntent:
        """
        Tạo duy nhất 1 yêu cầu thanh toán 50% còn lại cho mỗi lượt đặt sau khi check-in thành công.
        Nếu đã tồn tại thì trả về bản ghi hiện có (lũy đẳng).
        """
        existing = session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.booking_id == booking.id,
                PaymentIntent.expected_purpose == "REMAINING_50",
            )
        )
        if existing is not None:
            return existing

        remaining_vnd = max(0, booking.quoted_total_vnd - booking.deposit_required_vnd)
        intent = PaymentIntent(
            intent_code=f"INT-REM-{booking.booking_code}",
            booking_id=booking.id,
            expected_purpose="REMAINING_50",
            expected_amount_vnd=remaining_vnd,
            expires_at=None,
            status="OPEN",
            notified_at=now,
            created_at=now,
        )
        session.add(intent)
        booking.remaining_payment_status = "AWAITING_PAYMENT"
        session.flush()

        get_adapters().notif.send_remaining_payment_prompt(
            booking.guest_phone, booking.booking_code, remaining_vnd
        )
        return intent

    @staticmethod
    def mark_booking_overdue_and_schedule_reminders(
        session: Session, *, booking: Booking, now: datetime
    ) -> None:
        """Chuyển nợ OVERDUE_DEBT, bật debt_blocked và lập lịch nhắc nợ 0h, +2h, +24h."""
        now_vn = ensure_vn_tz(now)
        booking.remaining_payment_status = "OVERDUE_DEBT"
        guest = session.get(User, booking.guest_user_id)
        if guest is not None:
            guest.debt_blocked = True

        from app.services.job_scheduler_service import JobSchedulerService

        sched = JobSchedulerService()
        for label, delta in (("0h", timedelta(0)), ("2h", timedelta(hours=2)), ("24h", timedelta(hours=24))):
            sched.schedule_job(
                session,
                job_type="REMIND_OVERDUE_DEBT",
                target_type="BOOKING",
                target_id=booking.id,
                dedupe_key=f"DEBT_REMIND:{booking.id}:{label}",
                run_at=now_vn + delta,
                now=now_vn,
            )

    @staticmethod
    def create_debt_settlement_intent(
        session: Session, *, booking: Booking, now: datetime
    ) -> tuple[PaymentIntent, str]:
        """Tạo/mở lại phiên thanh toán tất toán khoản nợ 50% (OVERDUE_DEBT)."""
        if booking.remaining_payment_status != "OVERDUE_DEBT":
            raise ValueError("BOOKING_NOT_OVERDUE_DEBT")
        now_vn = ensure_vn_tz(now)
        intent = session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.booking_id == booking.id,
                PaymentIntent.expected_purpose == "REMAINING_50",
            )
        )
        remaining_vnd = max(0, booking.quoted_total_vnd - booking.paid_amount_vnd)
        if intent is None:
            intent = PaymentIntent(
                intent_code=f"INT-REM-{booking.booking_code}",
                booking_id=booking.id,
                expected_purpose="REMAINING_50",
                expected_amount_vnd=remaining_vnd,
                expires_at=now_vn + timedelta(minutes=10),
                status="OPEN",
                notified_at=now_vn,
                created_at=now_vn,
            )
            session.add(intent)
        else:
            intent.expected_amount_vnd = remaining_vnd
            intent.expires_at = now_vn + timedelta(minutes=10)
            intent.status = "OPEN"
        session.flush()
        url = get_adapters().payment.create_checkout_url(intent.intent_code, intent.expected_amount_vnd, "REMAINING_50")
        return intent, url

    def process_verified_webhook(
        self,
        session: Session,
        *,
        webhook: VerifiedPaymentWebhook,
        webhook_received_at: datetime,
    ) -> dict[str, str]:
        # 1. Lũy đẳng theo (provider_name, provider_txn_id)
        existing_txn = session.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.provider_name == webhook.provider_name,
                PaymentTransaction.provider_txn_id == webhook.provider_txn_id,
            )
        )
        if existing_txn is not None:
            return {"status": "DUPLICATE_IGNORED", "txn_status": existing_txn.status}

        intent = session.scalar(
            select(PaymentIntent).where(PaymentIntent.intent_code == webhook.intent_code)
        )
        booking = session.scalar(select(Booking).where(Booking.booking_code == webhook.booking_code))

        # 2. Đối chiếu 3 chiều: mã lượt đặt + loại khoản thu + số tiền
        mismatch_reason: str | None = None
        if intent is None or booking is None or intent.booking_id != booking.id:
            mismatch_reason = "INTENT_OR_BOOKING_NOT_FOUND"
        elif webhook.reported_purpose != intent.expected_purpose:
            mismatch_reason = "PURPOSE_MISMATCH"
        elif webhook.amount_vnd != intent.expected_amount_vnd:
            mismatch_reason = "AMOUNT_MISMATCH"
        elif booking.lifecycle_status in ("CANCELLED", "RESCHEDULED", "NO_SHOW", "STOPPED_UNDERAGE"):
            mismatch_reason = "BOOKING_CANCELLED"

        if webhook.status != "SUCCEEDED":
            txn = PaymentTransaction(
                payment_intent_id=intent.id if intent else None,
                booking_id=booking.id if booking else None,
                provider_name=webhook.provider_name,
                provider_txn_id=webhook.provider_txn_id,
                reported_purpose=webhook.reported_purpose,
                amount_vnd=webhook.amount_vnd,
                signature_verified=True,
                provider_paid_at=webhook.provider_paid_at,
                webhook_received_at=webhook_received_at,
                status="FAILED",
                mismatch_reason=mismatch_reason,
            )
            session.add(txn)
            session.flush()
            return {"status": "PAYMENT_FAILED", "txn_status": "FAILED"}

        if mismatch_reason is not None:
            txn = PaymentTransaction(
                payment_intent_id=intent.id if intent else None,
                booking_id=booking.id if booking else None,
                provider_name=webhook.provider_name,
                provider_txn_id=webhook.provider_txn_id,
                reported_purpose=webhook.reported_purpose,
                amount_vnd=webhook.amount_vnd,
                signature_verified=True,
                provider_paid_at=webhook.provider_paid_at,
                webhook_received_at=webhook_received_at,
                status="NEEDS_RECONCILIATION",
                mismatch_reason=mismatch_reason,
            )
            session.add(txn)
            session.flush()
            self._alert_reconciliation(session, webhook.booking_code, mismatch_reason)
            return {"status": "NEEDS_RECONCILIATION", "reason": mismatch_reason}

        assert intent is not None and booking is not None

        # 3. Xử lý cọc 50% (phân biệt provider_paid_at vs webhook_received_at)
        if intent.expected_purpose == "DEPOSIT_50":
            hold_exp = booking.hold_expires_at.astimezone(VN_TZ) if booking.hold_expires_at and booking.hold_expires_at.tzinfo else (booking.hold_expires_at.replace(tzinfo=VN_TZ) if booking.hold_expires_at else webhook_received_at)
            paid_at_vn = webhook.provider_paid_at.astimezone(VN_TZ) if webhook.provider_paid_at.tzinfo else webhook.provider_paid_at.replace(tzinfo=VN_TZ)

            can_confirm = False
            if booking.lifecycle_status == "PENDING_DEPOSIT" and webhook_received_at <= hold_exp:
                can_confirm = True
            elif paid_at_vn <= hold_exp and booking.lifecycle_status in ("PENDING_DEPOSIT", "HOLD_EXPIRED"):
                # Khách trả đúng hạn nhưng webhook đến trễ -> kiểm tra phòng còn trống không
                conflict = session.scalar(
                    select(RoomScheduleSlot).where(
                        RoomScheduleSlot.room_id == booking.room_id,
                        RoomScheduleSlot.is_active == True,  # noqa: E712
                        RoomScheduleSlot.booking_id != booking.id,
                        RoomScheduleSlot.occupied_start_at < booking.buffer_end_at,
                        RoomScheduleSlot.occupied_end_at > booking.check_in_at,
                    )
                )
                if conflict is None:
                    slot = session.scalar(
                        select(RoomScheduleSlot).where(RoomScheduleSlot.booking_id == booking.id)
                    )
                    if slot is not None:
                        slot.is_active = True
                        slot.slot_type = "BOOKING_CONFIRMED"
                    can_confirm = True

            if not can_confirm:
                reason = "HOLD_EXPIRED_ROOM_TAKEN" if paid_at_vn <= hold_exp else "LATE_PAYMENT_AFTER_HOLD"
                txn = PaymentTransaction(
                    payment_intent_id=intent.id,
                    booking_id=booking.id,
                    provider_name=webhook.provider_name,
                    provider_txn_id=webhook.provider_txn_id,
                    reported_purpose=webhook.reported_purpose,
                    amount_vnd=webhook.amount_vnd,
                    signature_verified=True,
                    provider_paid_at=webhook.provider_paid_at,
                    webhook_received_at=webhook_received_at,
                    status="NEEDS_RECONCILIATION",
                    mismatch_reason=reason,
                )
                session.add(txn)
                booking.deposit_status = "NEEDS_RECONCILIATION"
                intent.status = "MISMATCH_RECONCILIATION"
                session.flush()
                self._alert_reconciliation(session, booking.booking_code, reason)
                return {"status": "NEEDS_RECONCILIATION", "reason": reason}

            # Xác nhận đặt phòng thành công
            slot = session.scalar(select(RoomScheduleSlot).where(RoomScheduleSlot.booking_id == booking.id))
            if slot is not None:
                slot.slot_type = "BOOKING_CONFIRMED"
                slot.hold_expires_at = None
                slot.is_active = True

            intent.status = "MATCHED_PAID"
            booking.deposit_status = "PAID"
            booking.lifecycle_status = "CONFIRMED"
            booking.paid_amount_vnd += webhook.amount_vnd
            txn = PaymentTransaction(
                payment_intent_id=intent.id,
                booking_id=booking.id,
                provider_name=webhook.provider_name,
                provider_txn_id=webhook.provider_txn_id,
                reported_purpose=webhook.reported_purpose,
                amount_vnd=webhook.amount_vnd,
                signature_verified=True,
                provider_paid_at=webhook.provider_paid_at,
                webhook_received_at=webhook_received_at,
                status="SUCCEEDED",
            )
            session.add(txn)
            session.flush()
            return {"status": "DEPOSIT_CONFIRMED", "txn_status": "SUCCEEDED"}

        # 4. Xử lý thanh toán 50% còn lại (REMAINING_50)
        if intent.expected_purpose == "REMAINING_50":
            intent.status = "MATCHED_PAID"
            booking.remaining_payment_status = "PAID"
            booking.paid_amount_vnd += webhook.amount_vnd
            guest = session.get(User, booking.guest_user_id)
            if guest is not None and guest.debt_blocked:
                guest.debt_blocked = False
            txn = PaymentTransaction(
                payment_intent_id=intent.id,
                booking_id=booking.id,
                provider_name=webhook.provider_name,
                provider_txn_id=webhook.provider_txn_id,
                reported_purpose=webhook.reported_purpose,
                amount_vnd=webhook.amount_vnd,
                signature_verified=True,
                provider_paid_at=webhook.provider_paid_at,
                webhook_received_at=webhook_received_at,
                status="SUCCEEDED",
            )
            session.add(txn)
            session.flush()
            return {"status": "REMAINING_PAID", "txn_status": "SUCCEEDED"}

        # 5. Xử lý thanh toán phí gia hạn (EXTENSION_FEE)
        if intent.expected_purpose == "EXTENSION_FEE":
            ext = session.get(BookingExtension, intent.extension_id) if intent.extension_id else None
            if ext is None or ext.status != "PENDING_PAYMENT":
                return {"status": "IGNORED"}

            conflict = session.scalar(
                select(RoomScheduleSlot).where(
                    RoomScheduleSlot.room_id == booking.room_id,
                    RoomScheduleSlot.is_active == True,  # noqa: E712
                    (RoomScheduleSlot.booking_id != booking.id) | (RoomScheduleSlot.booking_id.is_(None)),
                    RoomScheduleSlot.occupied_start_at < ext.new_buffer_end_at,
                    RoomScheduleSlot.occupied_end_at > ext.old_check_out_at,
                )
            )
            if conflict is not None:
                txn = PaymentTransaction(
                    payment_intent_id=intent.id,
                    booking_id=booking.id,
                    provider_name=webhook.provider_name,
                    provider_txn_id=webhook.provider_txn_id,
                    reported_purpose=webhook.reported_purpose,
                    amount_vnd=webhook.amount_vnd,
                    signature_verified=True,
                    provider_paid_at=webhook.provider_paid_at,
                    webhook_received_at=webhook_received_at,
                    status="NEEDS_RECONCILIATION",
                    mismatch_reason="EXTENSION_CONFLICT_AT_PAYMENT",
                )
                session.add(txn)
                intent.status = "MISMATCH_RECONCILIATION"
                session.flush()
                self._alert_reconciliation(session, booking.booking_code, "EXTENSION_CONFLICT_AT_PAYMENT")
                return {"status": "NEEDS_RECONCILIATION", "reason": "EXTENSION_CONFLICT_AT_PAYMENT"}

            ext.status = "PAID"
            intent.status = "MATCHED_PAID"
            booking.paid_amount_vnd += webhook.amount_vnd
            booking.check_out_at = ext.new_check_out_at
            booking.buffer_end_at = ext.new_buffer_end_at

            slot = session.scalar(
                select(RoomScheduleSlot).where(
                    RoomScheduleSlot.booking_id == booking.id,
                    RoomScheduleSlot.is_active == True,  # noqa: E712
                )
            )
            if slot is not None:
                slot.occupied_end_at = ext.new_buffer_end_at

            from app.services.job_scheduler_service import JobSchedulerService

            sched = JobSchedulerService()
            sched.cancel_pending_jobs_for_target(session, booking.id)

            room = session.get(Room, booking.room_id)
            lock_adapter = get_adapters().lock
            active_codes = session.scalars(
                select(AccessCode).where(
                    AccessCode.booking_id == booking.id,
                    AccessCode.code_type == "BOOKING_CHECKIN",
                    AccessCode.code_state.in_(["PENDING_SYNC", "SYNCED", "ACTIVATED"]),
                )
            ).all()
            for code in active_codes:
                code.valid_until = ext.new_buffer_end_at
                if room and code.provider_code_ref and hasattr(lock_adapter, "extend_code_validity"):
                    lock_adapter.extend_code_validity(
                        room.smart_lock_device_id, code.provider_code_ref, ensure_vn_tz(ext.new_buffer_end_at)
                    )
                sched.cancel_pending_jobs_for_target(session, code.id)
                sched.schedule_job(
                    session,
                    job_type="EXPIRE_ACCESS_CODE",
                    target_type="ACCESS_CODE",
                    target_id=code.id,
                    dedupe_key=f"EXPIRE_CODE:{code.id}:{int(ensure_vn_tz(ext.new_buffer_end_at).timestamp())}",
                    run_at=ensure_vn_tz(ext.new_buffer_end_at),
                    now=webhook_received_at,
                )

            sched.schedule_job(
                session,
                job_type="MARK_CLEANING_AT_CHECKOUT",
                target_type="BOOKING",
                target_id=booking.id,
                dedupe_key=f"MARK_CLEAN:{booking.id}:{int(ensure_vn_tz(ext.new_check_out_at).timestamp())}",
                run_at=ensure_vn_tz(ext.new_check_out_at),
                now=webhook_received_at,
            )

            txn = PaymentTransaction(
                payment_intent_id=intent.id,
                booking_id=booking.id,
                provider_name=webhook.provider_name,
                provider_txn_id=webhook.provider_txn_id,
                reported_purpose=webhook.reported_purpose,
                amount_vnd=webhook.amount_vnd,
                signature_verified=True,
                provider_paid_at=webhook.provider_paid_at,
                webhook_received_at=webhook_received_at,
                status="SUCCEEDED",
            )
            session.add(txn)
            session.flush()
            return {
                "status": "EXTENSION_PAID",
                "txn_status": "SUCCEEDED",
                "new_check_out_at": ensure_vn_tz(ext.new_check_out_at).isoformat(),
            }

        return {"status": "IGNORED"}

    @staticmethod
    def _alert_reconciliation(session: Session, booking_code: str, reason: str) -> None:
        homestay = session.scalar(select(Homestay).limit(1))
        phone = homestay.support_phone if homestay else "0901234567"
        get_adapters().notif.alert_manager(
            phone,
            "NEEDS_RECONCILIATION",
            f"Giao dịch lượt {booking_code} cần đối soát ({reason}).",
        )
