# -*- coding: utf-8 -*-
"""Dịch vụ Hỗ trợ Khách Bỏ quên đồ & Quản lý Mã tạm 6 Chữ số (RBAC, giữ lịch tới khi REVOKED)."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.db.models import AccessCode, Booking, LostItemRequest, Room, RoomScheduleSlot, User
from app.domain.schedule import ensure_vn_tz
from app.services.audit_service import AuditService
from app.services.booking_service import RoomConflictError
from app.services.job_scheduler_service import JobSchedulerService
from app.services.pin_crypto import decrypt_pin, encrypt_pin, hash_pin


class LostItemService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()
        self.scheduler = JobSchedulerService()

    @staticmethod
    def _generate_independent_temp_pin(session: Session, room: Room) -> str:
        """Sinh mã tạm 6 chữ số độc lập, khác mã gần nhất và không trùng mã lượt đang hoạt động."""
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
        if room.staff_cleaning_pin_hash:
            active_hashes.add(room.staff_cleaning_pin_hash)

        for _ in range(50):
            candidate = f"{secrets.randbelow(1_000_000):06d}"
            if hash_pin(candidate) not in active_hashes:
                return candidate
        raise RuntimeError("Không thể sinh mã tạm 6 chữ số duy nhất.")

    def submit_request(
        self,
        session: Session,
        *,
        guest: User,
        booking_code: str,
        guest_phone: str,
        item_description: str,
        requested_start_at: datetime,
        requested_end_at: datetime,
        now: datetime,
    ) -> LostItemRequest:
        """Khách gửi yêu cầu Bỏ quên đồ — bắt buộc là chủ sở hữu lượt đặt cũ."""
        now_vn = ensure_vn_tz(now)
        s_vn = ensure_vn_tz(requested_start_at)
        e_vn = ensure_vn_tz(requested_end_at)
        if e_vn <= s_vn:
            raise ValueError("INVALID_TIME_WINDOW")

        booking = session.scalar(select(Booking).where(Booking.booking_code == booking_code.strip()))
        if booking is None:
            raise ValueError("BOOKING_NOT_FOUND")
        if booking.guest_user_id != guest.id:
            raise PermissionError("NOT_BOOKING_OWNER")
        if guest_phone.strip() and guest_phone.strip() != booking.guest_phone:
            raise ValueError("GUEST_PHONE_MISMATCH")

        req = LostItemRequest(
            request_code=f"LI-{uuid.uuid4().hex[:8].upper()}",
            booking_id=booking.id,
            room_id=booking.room_id,
            item_description=item_description.strip(),
            approved_start_at=s_vn,
            approved_end_at=e_vn,
            status="SUBMITTED",
        )
        session.add(req)
        session.flush()

        self.audit.log_action(
            session,
            actor_user_id=guest.id,
            actor_role=guest.role,
            action="SUBMIT_LOST_ITEM_REQUEST",
            reference_type="LOST_ITEM",
            reference_code=req.request_code,
            created_at=now_vn,
            reason=f"Khách báo bỏ quên đồ cho lượt {booking.booking_code}.",
        )
        session.flush()
        return req

    def approve_request(
        self,
        session: Session,
        *,
        actor: User,
        request_id: uuid.UUID,
        approved_start_at: datetime | None,
        approved_end_at: datetime | None,
        now: datetime,
    ) -> dict[str, Any]:
        """Duyệt yêu cầu lấy đồ: chỉ duyệt khi phòng READY và không trùng lịch; cấp mã tạm 6 số độc lập."""
        now_vn = ensure_vn_tz(now)
        req = session.get(LostItemRequest, request_id)
        if req is None:
            raise ValueError("LOST_ITEM_REQUEST_NOT_FOUND")
        if req.status != "SUBMITTED":
            raise ValueError("LOST_ITEM_INVALID_STATUS")

        room = session.get(Room, req.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")
        if room.readiness_status != "READY":
            raise ValueError("ROOM_NOT_READY_FOR_LOST_ITEM")

        s_vn = ensure_vn_tz(approved_start_at or req.approved_start_at or now_vn)
        e_vn = ensure_vn_tz(approved_end_at or req.approved_end_at or now_vn)
        if e_vn <= s_vn:
            raise ValueError("INVALID_TIME_WINDOW")

        # Kiểm tra trùng lịch trước khi chèn slot LOST_ITEM_HOLD
        conflict = session.scalar(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.room_id == room.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                RoomScheduleSlot.occupied_start_at < e_vn,
                RoomScheduleSlot.occupied_end_at > s_vn,
            )
        )
        if conflict is not None:
            raise RoomConflictError("Khung giờ lấy đồ bị trùng với lượt đặt hoặc lịch giữ hiện có.")

        slot = RoomScheduleSlot(
            room_id=room.id,
            slot_type="LOST_ITEM_HOLD",
            occupied_start_at=s_vn,
            occupied_end_at=e_vn,
            is_active=True,
            lost_item_request_id=req.id,
        )
        try:
            session.add(slot)
            session.flush()
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            raise RoomConflictError("Khung giờ lấy đồ vừa bị chiếm bởi lịch khác.") from exc

        pin = self._generate_independent_temp_pin(session, room)
        adapters = get_adapters()
        sync_res = adapters.lock.sync_code(room.smart_lock_device_id, pin, s_vn, e_vn)
        if not sync_res.ok:
            raise RuntimeError("LOCK_SYNC_FAILED")

        code = AccessCode(
            room_id=room.id,
            code_type="LOST_ITEM_TEMP",
            booking_id=None,
            lost_item_request_id=req.id,
            encrypted_pin=encrypt_pin(pin),
            pin_hash=hash_pin(pin),
            valid_from=s_vn,
            valid_until=e_vn,
            code_state="SYNCED",
            provider_code_ref=sync_res.provider_code_ref,
            synced_at=now_vn,
        )
        session.add(code)
        session.flush()

        if now_vn >= s_vn and now_vn < e_vn and code.provider_code_ref:
            if adapters.lock.activate_code(room.smart_lock_device_id, code.provider_code_ref):
                code.code_state = "ACTIVATED"
                code.activated_at = now_vn
        else:
            self.scheduler.schedule_job(
                session,
                job_type="ACTIVATE_ACCESS_CODE",
                target_type="ACCESS_CODE",
                target_id=code.id,
                dedupe_key=f"ACTIVATE_TEMP:{code.id}",
                run_at=s_vn,
                now=now_vn,
            )

        self.scheduler.schedule_job(
            session,
            job_type="EXPIRE_ACCESS_CODE",
            target_type="ACCESS_CODE",
            target_id=code.id,
            dedupe_key=f"EXPIRE_TEMP:{code.id}",
            run_at=e_vn,
            now=now_vn,
        )

        req.approved_start_at = s_vn
        req.approved_end_at = e_vn
        req.status = "APPROVED"

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="APPROVE_LOST_ITEM_TEMP_CODE",
            reference_type="LOST_ITEM",
            reference_code=req.request_code,
            access_code_id=code.id,
            created_at=now_vn,
            reason=f"Duyệt cấp mã tạm phòng {room.code} khung {s_vn.strftime('%H:%M')}–{e_vn.strftime('%H:%M')}.",
        )
        session.flush()
        return {
            "request_id": str(req.id),
            "request_code": req.request_code,
            "status": req.status,
            "code_state": code.code_state,
            "approved_start_at": s_vn.isoformat(),
            "approved_end_at": e_vn.isoformat(),
        }

    def reveal_temp_code(
        self,
        session: Session,
        *,
        actor: User,
        request_id: uuid.UUID,
        now: datetime,
    ) -> dict[str, Any]:
        """Chỉ trả mã tạm 6 số khi khóa đã xác nhận SYNCED/ACTIVATED; ghi audit log 0 số PIN."""
        now_vn = ensure_vn_tz(now)
        req = session.get(LostItemRequest, request_id)
        if req is None:
            raise ValueError("LOST_ITEM_REQUEST_NOT_FOUND")

        code = session.scalar(
            select(AccessCode).where(
                AccessCode.lost_item_request_id == req.id,
                AccessCode.code_type == "LOST_ITEM_TEMP",
                AccessCode.code_state.in_(["SYNCED", "ACTIVATED"]),
            )
        )
        if code is None:
            raise ValueError("TEMP_CODE_NOT_AVAILABLE")

        pin = decrypt_pin(code.encrypted_pin)
        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="VIEW_LOST_ITEM_TEMP_CODE",
            reference_type="LOST_ITEM",
            reference_code=req.request_code,
            access_code_id=code.id,
            created_at=now_vn,
            reason="Quản lý xem mã tạm để hỗ trợ khách.",
        )
        session.flush()
        return {
            "request_code": req.request_code,
            "temp_pin": pin,
            "code_state": code.code_state,
            "valid_from": ensure_vn_tz(code.valid_from).isoformat(),
            "valid_until": ensure_vn_tz(code.valid_until).isoformat(),
        }

    def reset_temp_code(
        self,
        session: Session,
        *,
        actor: User,
        request_id: uuid.UUID,
        now: datetime,
    ) -> dict[str, Any]:
        """Đặt lại mã tạm: vô hiệu hóa mã tạm cũ (REVOKED), đồng bộ mã tạm mới; không chạm mã lượt khác."""
        now_vn = ensure_vn_tz(now)
        req = session.get(LostItemRequest, request_id)
        if req is None:
            raise ValueError("LOST_ITEM_REQUEST_NOT_FOUND")
        if req.status != "APPROVED":
            raise ValueError("LOST_ITEM_INVALID_STATUS")
        room = session.get(Room, req.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        old_code = session.scalar(
            select(AccessCode).where(
                AccessCode.lost_item_request_id == req.id,
                AccessCode.code_type == "LOST_ITEM_TEMP",
                AccessCode.code_state.in_(["PENDING_SYNC", "SYNCED", "ACTIVATED"]),
            )
        )
        if old_code is None:
            raise ValueError("TEMP_CODE_NOT_AVAILABLE")

        adapters = get_adapters()
        if old_code.provider_code_ref:
            if not adapters.lock.revoke_code(room.smart_lock_device_id, old_code.provider_code_ref):
                raise RuntimeError("LOCK_OFFLINE_REVOKE_FAILED")

        old_code.code_state = "REVOKED"
        old_code.revoked_confirmed_at = now_vn
        self.scheduler.cancel_pending_jobs_for_target(session, old_code.id)

        s_vn = ensure_vn_tz(req.approved_start_at or old_code.valid_from)
        e_vn = ensure_vn_tz(req.approved_end_at or old_code.valid_until)

        new_pin = self._generate_independent_temp_pin(session, room)
        sync_res = adapters.lock.sync_code(room.smart_lock_device_id, new_pin, s_vn, e_vn)
        if not sync_res.ok:
            raise RuntimeError("LOCK_SYNC_FAILED")

        new_code = AccessCode(
            room_id=room.id,
            code_type="LOST_ITEM_TEMP",
            booking_id=None,
            lost_item_request_id=req.id,
            encrypted_pin=encrypt_pin(new_pin),
            pin_hash=hash_pin(new_pin),
            valid_from=s_vn,
            valid_until=e_vn,
            code_state="SYNCED",
            provider_code_ref=sync_res.provider_code_ref,
            synced_at=now_vn,
        )
        session.add(new_code)
        session.flush()

        if now_vn >= s_vn and now_vn < e_vn and new_code.provider_code_ref:
            if adapters.lock.activate_code(room.smart_lock_device_id, new_code.provider_code_ref):
                new_code.code_state = "ACTIVATED"
                new_code.activated_at = now_vn
        else:
            self.scheduler.schedule_job(
                session,
                job_type="ACTIVATE_ACCESS_CODE",
                target_type="ACCESS_CODE",
                target_id=new_code.id,
                dedupe_key=f"ACTIVATE_TEMP:{new_code.id}",
                run_at=s_vn,
                now=now_vn,
            )

        self.scheduler.schedule_job(
            session,
            job_type="EXPIRE_ACCESS_CODE",
            target_type="ACCESS_CODE",
            target_id=new_code.id,
            dedupe_key=f"EXPIRE_TEMP:{new_code.id}",
            run_at=e_vn,
            now=now_vn,
        )

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="RESET_LOST_ITEM_TEMP_CODE",
            reference_type="LOST_ITEM",
            reference_code=req.request_code,
            access_code_id=new_code.id,
            created_at=now_vn,
            reason="Đặt lại mã tạm mới và thu hồi mã tạm cũ.",
        )
        session.flush()
        return {
            "request_code": req.request_code,
            "code_state": new_code.code_state,
            "new_temp_pin": new_pin,
        }

    def complete_or_revoke_temp_code(
        self,
        session: Session,
        *,
        actor: User,
        request_id: uuid.UUID,
        reason: str,
        now: datetime,
    ) -> dict[str, Any]:
        """
        Hoàn tất hoặc hủy yêu cầu lấy đồ:
        - Thu hồi mã tạm trên khóa.
        - CHỈ giải phóng slot LOST_ITEM_HOLD sau khi khóa xác nhận REVOKED.
        - Nếu khóa mất mạng: đặt REVOKE_PENDING và giữ nguyên lịch tới hết khung đã duyệt.
        """
        now_vn = ensure_vn_tz(now)
        req = session.get(LostItemRequest, request_id)
        if req is None:
            raise ValueError("LOST_ITEM_REQUEST_NOT_FOUND")
        if req.status not in ("APPROVED", "REVOKE_PENDING"):
            raise ValueError("LOST_ITEM_INVALID_STATUS")

        room = session.get(Room, req.room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        code = session.scalar(
            select(AccessCode).where(
                AccessCode.lost_item_request_id == req.id,
                AccessCode.code_type == "LOST_ITEM_TEMP",
                AccessCode.code_state.in_(["PENDING_SYNC", "SYNCED", "ACTIVATED", "REVOKE_PENDING"]),
            )
        )

        adapters = get_adapters()
        revoked_confirmed = True
        if code is not None and code.provider_code_ref:
            revoked_confirmed = adapters.lock.revoke_code(room.smart_lock_device_id, code.provider_code_ref)

        if not revoked_confirmed:
            if code is not None:
                code.code_state = "REVOKE_PENDING"
            req.status = "REVOKE_PENDING"
            self.audit.log_action(
                session,
                actor_user_id=actor.id,
                actor_role=actor.role,
                action="REVOKE_LOST_ITEM_PENDING_LOCK",
                reference_type="LOST_ITEM",
                reference_code=req.request_code,
                access_code_id=code.id if code else None,
                created_at=now_vn,
                reason="Khóa mất mạng; chuyển REVOKE_PENDING và giữ lịch tới hết khung đã duyệt.",
            )
            session.flush()
            return {
                "request_code": req.request_code,
                "status": req.status,
                "slot_released": False,
                "code_state": code.code_state if code else "REVOKE_PENDING",
            }

        if code is not None:
            code.code_state = "REVOKED"
            code.revoked_confirmed_at = now_vn
            self.scheduler.cancel_pending_jobs_for_target(session, code.id)

        slots = session.scalars(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.lost_item_request_id == req.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
            )
        ).all()
        for s in slots:
            s.is_active = False

        req.status = "COMPLETED"
        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="COMPLETE_LOST_ITEM_REVOKE_CODE",
            reference_type="LOST_ITEM",
            reference_code=req.request_code,
            access_code_id=code.id if code else None,
            created_at=now_vn,
            reason=reason.strip() or "Hoàn tất lấy đồ và đã thu hồi mã tạm.",
        )
        session.flush()
        return {
            "request_code": req.request_code,
            "status": req.status,
            "slot_released": True,
            "code_state": "REVOKED",
        }

    @staticmethod
    def list_requests_for_admin(session: Session) -> list[dict[str, Any]]:
        reqs = session.scalars(select(LostItemRequest).order_by(LostItemRequest.request_code.desc())).all()
        rooms_by_id = {r.id: r for r in session.scalars(select(Room)).all()}
        bookings_by_id = {b.id: b for b in session.scalars(select(Booking)).all()}
        out: list[dict[str, Any]] = []
        for req in reqs:
            r = rooms_by_id.get(req.room_id)
            b = bookings_by_id.get(req.booking_id)
            code = session.scalar(
                select(AccessCode)
                .where(AccessCode.lost_item_request_id == req.id, AccessCode.code_type == "LOST_ITEM_TEMP")
                .order_by(AccessCode.valid_from.desc())
            )
            out.append(
                {
                    "id": str(req.id),
                    "request_code": req.request_code,
                    "booking_code": b.booking_code if b else "",
                    "guest_full_name": b.guest_full_name if b else "",
                    "guest_phone": b.guest_phone if b else "",
                    "room_code": r.code if r else "",
                    "room_readiness_status": r.readiness_status if r else "",
                    "item_description": req.item_description,
                    "approved_start_at": ensure_vn_tz(req.approved_start_at).isoformat() if req.approved_start_at else None,
                    "approved_end_at": ensure_vn_tz(req.approved_end_at).isoformat() if req.approved_end_at else None,
                    "status": req.status,
                    "code_state": code.code_state if code else None,
                }
            )
        return out
