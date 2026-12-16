# -*- coding: utf-8 -*-
"""Worker nền bền vững trên bảng scheduled_jobs (tự phục hồi qua khởi động lại & kiểm tra trạng thái mới nhất)."""

from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.config import VN_TZ
from app.db.models import (
    AccessCode,
    Booking,
    Homestay,
    JobOutboxRecord,
    LostItemRequest,
    Room,
    RoomScheduleSlot,
    ScheduledJob,
)
from app.db.session import db_session_scope
from app.services.pin_crypto import decrypt_pin

logger = logging.getLogger("smarthomestay.worker")
_SAFE_ERR_CODE_RE = re.compile(r"^[A-Z0-9_]{2,64}$")


def _whitelist_error(exc: Exception) -> str:
    """Chỉ lưu tên ngoại lệ hoặc mã lỗi chuẩn hóa, tuyệt đối không lưu dữ liệu khách."""
    err_name = type(exc).__name__
    msg = str(exc).strip()
    if _SAFE_ERR_CODE_RE.match(msg):
        return f"{err_name}:{msg}"
    return err_name


class JobSchedulerService:
    @staticmethod
    def schedule_job(
        session: Session,
        *,
        job_type: str,
        target_type: str,
        target_id: uuid.UUID,
        dedupe_key: str,
        run_at: datetime,
        now: datetime,
    ) -> ScheduledJob:
        existing = session.scalar(select(ScheduledJob).where(ScheduledJob.dedupe_key == dedupe_key))
        if existing is not None:
            return existing
        job = ScheduledJob(
            job_type=job_type,
            target_type=target_type,
            target_id=target_id,
            dedupe_key=dedupe_key,
            run_at=run_at,
            status="PENDING",
            attempt_count=0,
            created_at=now,
        )
        session.add(job)
        session.flush()
        return job

    @staticmethod
    def cancel_pending_jobs_for_target(session: Session, target_id: uuid.UUID) -> int:
        jobs = session.scalars(
            select(ScheduledJob).where(
                ScheduledJob.target_id == target_id,
                ScheduledJob.status == "PENDING",
            )
        ).all()
        for j in jobs:
            j.status = "CANCELLED"
        session.flush()
        return len(jobs)

    @staticmethod
    def recover_stale_leases(session: Session, now: datetime) -> int:
        stale = session.scalars(
            select(ScheduledJob).where(
                ScheduledJob.status == "RUNNING",
                ScheduledJob.lease_until < now,
            )
        ).all()
        for j in stale:
            j.status = "PENDING"
            j.lease_until = None
        session.flush()
        return len(stale)

    @staticmethod
    def renew_job_lease(
        session: Session,
        *,
        job_id: uuid.UUID,
        expected_attempt: int,
        now: datetime,
        lease_seconds: float,
    ) -> bool:
        """Gia hạn lease cho job đang RUNNING để worker khác không nhận lại khi job chạy lâu."""
        res = session.execute(
            update(ScheduledJob)
            .where(
                ScheduledJob.id == job_id,
                ScheduledJob.status == "RUNNING",
                ScheduledJob.attempt_count == expected_attempt,
            )
            .values(lease_until=now + timedelta(seconds=lease_seconds))
            .execution_options(synchronize_session=False)
        )
        session.flush()
        return getattr(res, "rowcount", 0) == 1

    @staticmethod
    def _has_outbox_effect(session: Session, idempotency_key: str) -> bool:
        return (
            session.scalar(
                select(JobOutboxRecord.id).where(JobOutboxRecord.idempotency_key == idempotency_key)
            )
            is not None
        )

    @staticmethod
    def _record_outbox_effect(
        session: Session, *, job_id: uuid.UUID, idempotency_key: str, effect_type: str, now: datetime
    ) -> None:
        if JobSchedulerService._has_outbox_effect(session, idempotency_key):
            return
        session.add(
            JobOutboxRecord(
                idempotency_key=idempotency_key,
                job_id=job_id,
                effect_type=effect_type,
                dispatched_at=now,
            )
        )
        session.flush()

    def run_due_jobs(
        self, session: Session, now: datetime | None = None, *, lease_seconds: float = 120.0
    ) -> int:
        """
        Chạy các job đến hạn với 2 pha tách biệt:
        1. Pha Claim (commit ngay RUNNING + lease_until trước khi chạy tác vụ).
        2. Pha Execute (kèm thread gia hạn lease nếu chạy lâu + commit COMPLETED/retry riêng).
        """
        adapters = get_adapters()
        ts = now or adapters.clock.now()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=VN_TZ)

        self.recover_stale_leases(session, ts)
        session.commit()

        due_jobs = session.scalars(
            select(ScheduledJob)
            .where(ScheduledJob.status == "PENDING", ScheduledJob.run_at <= ts)
            .order_by(ScheduledJob.run_at.asc())
        ).all()

        processed = 0
        for job in due_jobs:
            # Pha 1: Claim nguyên tử và commit bền vững RUNNING + lease_until trước khi thực thi
            claim_res = session.execute(
                update(ScheduledJob)
                .where(
                    ScheduledJob.id == job.id,
                    ScheduledJob.status == "PENDING",
                )
                .values(
                    status="RUNNING",
                    lease_until=ts + timedelta(seconds=lease_seconds),
                    attempt_count=ScheduledJob.attempt_count + 1,
                )
                .execution_options(synchronize_session=False)
            )
            if getattr(claim_res, "rowcount", 0) != 1:
                session.rollback()
                continue
            session.commit()
            session.refresh(job)

            stop_hb = threading.Event()
            hb_interval = max(0.02, lease_seconds / 2.0)

            def _heartbeat(
                jid: uuid.UUID = job.id,
                att: int = job.attempt_count,
                stop_event: threading.Event = stop_hb,
                interval: float = hb_interval,
            ) -> None:
                while not stop_event.wait(interval):
                    try:
                        cur_ts = get_adapters().clock.now()
                        if cur_ts.tzinfo is None:
                            cur_ts = cur_ts.replace(tzinfo=VN_TZ)
                        with db_session_scope() as hb_db:
                            ok = JobSchedulerService.renew_job_lease(
                                hb_db,
                                job_id=jid,
                                expected_attempt=att,
                                now=cur_ts,
                                lease_seconds=lease_seconds,
                            )
                            if not ok:
                                logger.warning(
                                    "Heartbeat mất lease cho job %s (attempt=%d).",
                                    jid,
                                    att,
                                )
                                break
                    except Exception as hb_exc:
                        logger.warning(
                            "Heartbeat gia hạn lease thất bại cho job %s (attempt=%d): %s",
                            jid,
                            att,
                            type(hb_exc).__name__,
                        )
                        break

            hb_thread = threading.Thread(target=_heartbeat, daemon=True)
            hb_thread.start()

            # Pha 2: Thực thi và cập nhật kết quả trong giao dịch riêng
            try:
                outcome = self._execute_with_state_guard(session, job, ts)
                job.status = outcome
                job.lease_until = None
                session.commit()
                processed += 1
            except Exception as exc:
                session.rollback()
                session.refresh(job)
                err_name = type(exc).__name__
                logger.warning(
                    "Lỗi thực thi job %s (%s) tại lần thử %d: %s",
                    job.id,
                    job.job_type,
                    job.attempt_count,
                    err_name,
                )
                job.status = "PENDING" if job.attempt_count < 3 else "FAILED"
                job.last_error = _whitelist_error(exc)
                job.lease_until = None
                session.commit()
            finally:
                stop_hb.set()
                hb_thread.join(timeout=1.0)
        return processed

    def _execute_with_state_guard(self, session: Session, job: ScheduledJob, now: datetime) -> str:
        adapters = get_adapters()

        if job.job_type == "EXPIRE_BOOKING_HOLD":
            booking = session.get(Booking, job.target_id)
            if booking is None or booking.lifecycle_status != "PENDING_DEPOSIT":
                return "SKIPPED_STATE_CHANGED"
            if booking.hold_expires_at is None or now < booking.hold_expires_at.astimezone(VN_TZ):
                return "PENDING"
            booking.lifecycle_status = "HOLD_EXPIRED"
            booking.deposit_status = "EXPIRED"
            slots = session.scalars(
                select(RoomScheduleSlot).where(
                    RoomScheduleSlot.booking_id == booking.id,
                    RoomScheduleSlot.is_active == True,  # noqa: E712
                )
            ).all()
            for s in slots:
                s.is_active = False
            return "COMPLETED"

        if job.job_type == "DELIVER_CHECKIN_CODE":
            booking = session.get(Booking, job.target_id)
            if booking is None or booking.lifecycle_status not in ("CONFIRMED", "CHECKED_IN"):
                return "SKIPPED_STATE_CHANGED"
            if booking.deposit_status != "PAID" or booking.code_delivery_status == "DELIVERED":
                return "SKIPPED_STATE_CHANGED"
            code = session.scalar(
                select(AccessCode).where(
                    AccessCode.booking_id == booking.id,
                    AccessCode.code_type == "BOOKING_CHECKIN",
                    AccessCode.code_state.in_(["SYNCED", "ACTIVATED"]),
                )
            )
            if code is None:
                return "SKIPPED_STATE_CHANGED"
            outbox_key = f"OUTBOX:{job.dedupe_key}:CHECKIN_CODE"
            if not self._has_outbox_effect(session, outbox_key):
                pin = decrypt_pin(code.encrypted_pin)
                adapters.notif.send_checkin_code(
                    booking.guest_phone, booking.booking_code, pin, idempotency_key=outbox_key
                )
                self._record_outbox_effect(
                    session, job_id=job.id, idempotency_key=outbox_key, effect_type="CHECKIN_CODE", now=now
                )
            code.delivered_at = now
            booking.code_delivery_status = "DELIVERED"
            return "COMPLETED"

        if job.job_type == "ACTIVATE_ACCESS_CODE":
            code = session.get(AccessCode, job.target_id)
            if code is None or code.code_state != "SYNCED":
                return "SKIPPED_STATE_CHANGED"
            room = session.get(Room, code.room_id)
            if room is None:
                return "SKIPPED_STATE_CHANGED"

            if code.code_type == "LOST_ITEM_TEMP":
                req = session.get(LostItemRequest, code.lost_item_request_id) if code.lost_item_request_id else None
                if req is None or req.status != "APPROVED" or room.readiness_status != "READY":
                    return "SKIPPED_STATE_CHANGED"
                outbox_key = f"OUTBOX:{job.dedupe_key}:ACTIVATE"
                if code.provider_code_ref and adapters.lock.activate_code(room.smart_lock_device_id, code.provider_code_ref):
                    self._record_outbox_effect(
                        session, job_id=job.id, idempotency_key=outbox_key, effect_type="LOCK_ACTIVATE", now=now
                    )
                    code.code_state = "ACTIVATED"
                    code.activated_at = now
                    return "COMPLETED"
                return "FAILED"

            booking = session.get(Booking, code.booking_id) if code.booking_id else None
            if booking is None or booking.lifecycle_status != "CONFIRMED":
                return "SKIPPED_STATE_CHANGED"

            if room.readiness_status != "READY":
                outbox_alert_key = f"OUTBOX:{job.dedupe_key}:NOT_READY_ALERT"
                if not code.delayed_by_readiness and not self._has_outbox_effect(session, outbox_alert_key):
                    code.delayed_by_readiness = True
                    homestay = session.get(Homestay, room.homestay_id)
                    support_phone = homestay.support_phone if homestay else "0901234567"
                    adapters.notif.alert_manager(
                        support_phone,
                        "ROOM_NOT_READY_AT_CHECKIN",
                        f"Phòng {room.code} chưa READY lúc giờ nhận của lượt {booking.booking_code}.",
                        idempotency_key=outbox_alert_key,
                    )
                    self._record_outbox_effect(
                        session, job_id=job.id, idempotency_key=outbox_alert_key, effect_type="MANAGER_ALERT", now=now
                    )
                return "SKIPPED_STATE_CHANGED"

            outbox_key = f"OUTBOX:{job.dedupe_key}:ACTIVATE"
            if code.provider_code_ref and adapters.lock.activate_code(room.smart_lock_device_id, code.provider_code_ref):
                self._record_outbox_effect(
                    session, job_id=job.id, idempotency_key=outbox_key, effect_type="LOCK_ACTIVATE", now=now
                )
                code.code_state = "ACTIVATED"
                code.activated_at = now
                booking.lock_sync_status = "ACTIVATED"
                return "COMPLETED"
            return "FAILED"

        if job.job_type == "MARK_CLEANING_AT_CHECKOUT":
            booking = session.get(Booking, job.target_id)
            if booking is None or booking.lifecycle_status not in ("CONFIRMED", "CHECKED_IN"):
                return "SKIPPED_STATE_CHANGED"
            room = session.get(Room, booking.room_id)
            if room is not None and room.readiness_status in ("READY", "OCCUPIED"):
                room.readiness_status = "CLEANING_PENDING"
            booking.cleaning_status = "CLEANING_PENDING"
            if booking.remaining_payment_status == "AWAITING_PAYMENT":
                from app.services.payment_service import PaymentService

                PaymentService.mark_booking_overdue_and_schedule_reminders(session, booking=booking, now=now)
            booking.lifecycle_status = "COMPLETED"
            from app.services.privacy_retention_service import PrivacyRetentionService

            PrivacyRetentionService.schedule_booking_anonymization(session, booking=booking, now=now)
            if room is not None:
                from app.services.housekeeping_service import HousekeepingService

                HousekeepingService.check_and_alert_late_cleaning(session, room=room, now=now)
            return "COMPLETED"

        if job.job_type == "EXPIRE_ACCESS_CODE":
            code = session.get(AccessCode, job.target_id)
            if code is None or code.code_state in ("REVOKED", "EXPIRED"):
                return "SKIPPED_STATE_CHANGED"
            code.code_state = "EXPIRED"
            session.flush()
            if code.code_type == "LOST_ITEM_TEMP" and code.lost_item_request_id:
                req = session.get(LostItemRequest, code.lost_item_request_id)
                if req is not None and req.status in ("APPROVED", "REVOKE_PENDING"):
                    req.status = "EXPIRED"
                slots = session.scalars(
                    select(RoomScheduleSlot).where(
                        RoomScheduleSlot.lost_item_request_id == code.lost_item_request_id,
                        RoomScheduleSlot.is_active == True,  # noqa: E712
                    )
                ).all()
                for s in slots:
                    s.is_active = False
                return "COMPLETED"

            room = session.get(Room, code.room_id)
            if room is not None:
                from app.services.housekeeping_service import HousekeepingService

                HousekeepingService().try_transition_to_ready(session, room=room, now=now)
            return "COMPLETED"

        if job.job_type == "REMIND_OVERDUE_DEBT":
            booking = session.get(Booking, job.target_id)
            if booking is None or booking.remaining_payment_status != "OVERDUE_DEBT":
                return "SKIPPED_STATE_CHANGED"
            outbox_key = f"OUTBOX:{job.dedupe_key}:DEBT_REMIND"
            if not self._has_outbox_effect(session, outbox_key):
                owed = max(0, booking.quoted_total_vnd - booking.paid_amount_vnd)
                adapters.notif.notify_guest(
                    booking.guest_phone,
                    booking.booking_code,
                    f"Nhắc thanh toán khoản nợ 50% còn lại ({owed}đ) cho lượt {booking.booking_code}.",
                    idempotency_key=outbox_key,
                )
                self._record_outbox_effect(
                    session, job_id=job.id, idempotency_key=outbox_key, effect_type="DEBT_REMIND", now=now
                )
            return "COMPLETED"

        if job.job_type == "ANONYMIZE_EXPIRED_GUEST_DATA":
            from app.domain.schedule import add_calendar_months
            from app.services.privacy_retention_service import RETENTION_MONTHS, PrivacyRetentionService

            target_bid = job.target_id if job.target_type == "BOOKING" else None
            if target_bid is not None:
                b = session.get(Booking, target_bid)
                if b is None or b.anonymized_at is not None:
                    return "SKIPPED_STATE_CHANGED"
                if add_calendar_months(b.check_out_at, RETENTION_MONTHS) > now:
                    return "PENDING"

            PrivacyRetentionService().anonymize_expired_guest_data(
                session, now=now, target_booking_id=target_bid
            )
            return "COMPLETED"

        return "SKIPPED_UNKNOWN"
