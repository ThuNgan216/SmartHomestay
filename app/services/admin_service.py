# -*- coding: utf-8 -*-
"""Dịch vụ Quản trị (OWNER & MANAGER): RBAC tài khoản, Cấu hình, Bảo trì, Check-in thủ công, Hủy/Đổi/NO_SHOW & Đối soát."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.db.models import (
    AccessCode,
    AuditLog,
    Booking,
    Homestay,
    HouseRuleVersion,
    MaintenanceBlock,
    PaymentTransaction,
    Room,
    RoomPackagePrice,
    RoomScheduleSlot,
    User,
)
from app.domain.permissions import (
    DEFAULT_PERMISSIONS_BY_ROLE,
    ROLE_HOUSEKEEPING_STAFF,
    ROLE_MANAGER,
    ROLE_OWNER,
)
from app.domain.pricing import calculate_refund_amount
from app.domain.schedule import PACKAGE_DURATIONS_HOURS, compute_stay_window, ensure_vn_tz
from app.services.access_code_service import AccessCodeService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.booking_service import RoomConflictError
from app.services.job_scheduler_service import JobSchedulerService


class AdminService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()
        self.scheduler = JobSchedulerService()

    # ------------------------------------------------------------------
    # T034: OWNER quản lý tài khoản nội bộ & phân quyền RBAC chi tiết
    # ------------------------------------------------------------------
    @staticmethod
    def list_internal_users(session: Session, *, homestay_id: uuid.UUID | None) -> list[dict[str, Any]]:
        stmt = select(User).where(User.role.in_([ROLE_OWNER, ROLE_MANAGER, ROLE_HOUSEKEEPING_STAFF]))
        if homestay_id is not None:
            stmt = stmt.where(User.homestay_id == homestay_id)
        users = session.scalars(stmt.order_by(User.created_at.asc())).all()
        return [
            {
                "id": str(u.id),
                "email_or_phone": u.email_or_phone,
                "full_name": u.full_name,
                "phone": u.phone,
                "role": u.role,
                "permissions": list(u.permissions_json or []),
                "is_active": u.is_active,
            }
            for u in users
        ]

    def create_internal_user(
        self,
        session: Session,
        *,
        actor_owner: User,
        email_or_phone: str,
        full_name: str,
        phone: str,
        password: str,
        role: str,
        permissions: list[str] | None,
        now: datetime,
    ) -> User:
        if actor_owner.role != ROLE_OWNER:
            raise PermissionError("OWNER_ONLY")
        if role not in (ROLE_MANAGER, ROLE_HOUSEKEEPING_STAFF):
            raise ValueError("INVALID_INTERNAL_ROLE")

        existing = session.scalar(select(User).where(User.email_or_phone == email_or_phone.strip().lower()))
        if existing is not None:
            raise ValueError("EMAIL_OR_PHONE_EXISTS")

        final_perms = list(permissions) if permissions is not None else list(DEFAULT_PERMISSIONS_BY_ROLE[role])
        user = User(
            homestay_id=actor_owner.homestay_id,
            email_or_phone=email_or_phone.strip().lower(),
            full_name=full_name.strip(),
            phone=phone.strip(),
            password_hash=AuthService.hash_password(password),
            role=role,
            permissions_json=final_perms,
            debt_blocked=False,
            is_active=True,
            created_at=ensure_vn_tz(now),
        )
        session.add(user)
        session.flush()

        self.audit.log_action(
            session,
            actor_user_id=actor_owner.id,
            actor_role=actor_owner.role,
            action="CREATE_INTERNAL_USER",
            reference_type="USER",
            reference_code=user.email_or_phone[:40],
            created_at=ensure_vn_tz(now),
            reason=f"Tạo tài khoản {role} với {len(final_perms)} quyền.",
        )
        return user

    def update_user_permissions(
        self,
        session: Session,
        *,
        actor_owner: User,
        target_user_id: uuid.UUID,
        permissions: list[str] | None,
        is_active: bool | None,
        now: datetime,
    ) -> User:
        if actor_owner.role != ROLE_OWNER:
            raise PermissionError("OWNER_ONLY")
        target = session.get(User, target_user_id)
        if target is None:
            raise ValueError("USER_NOT_FOUND")
        if target.id == actor_owner.id and is_active is False:
            raise ValueError("CANNOT_DEACTIVATE_SELF")

        if permissions is not None:
            target.permissions_json = list(dict.fromkeys(permissions))
        if is_active is not None:
            target.is_active = is_active
        session.flush()

        self.audit.log_action(
            session,
            actor_user_id=actor_owner.id,
            actor_role=actor_owner.role,
            action="UPDATE_USER_RBAC",
            reference_type="USER",
            reference_code=target.email_or_phone[:40],
            created_at=ensure_vn_tz(now),
            reason=f"Cập nhật quyền/trạng thái: active={target.is_active}, perms={len(target.permissions_json or [])}.",
        )
        return target

    # ------------------------------------------------------------------
    # T035: Cấu hình phòng, giá 4 gói, nội quy, SĐT hỗ trợ, chính sách & bảo trì
    # ------------------------------------------------------------------
    def create_room(
        self,
        session: Session,
        *,
        actor: User,
        code: str,
        name: str,
        description: str,
        max_guests: int,
        extension_hourly_price_vnd: int,
        package_prices: dict[str, int],
        now: datetime,
    ) -> Room:
        now_vn = ensure_vn_tz(now)
        clean_code = code.strip().upper()
        clean_name = name.strip()
        if not clean_code or len(clean_code) > 30:
            raise ValueError("INVALID_ROOM_CODE")
        if not clean_name:
            raise ValueError("INVALID_ROOM_NAME")
        if max_guests <= 0:
            raise ValueError("INVALID_MAX_GUESTS")
        if extension_hourly_price_vnd <= 0:
            raise ValueError("INVALID_PRICE")

        existing = session.scalar(select(Room).where(Room.code == clean_code))
        if existing is not None:
            raise ValueError("ROOM_CODE_EXISTS")

        for pkg_code in PACKAGE_DURATIONS_HOURS:
            price_vnd = package_prices.get(pkg_code, 0)
            if price_vnd <= 0:
                raise ValueError("INVALID_PACKAGE_PRICE")

        room = Room(
            homestay_id=actor.homestay_id,
            code=clean_code,
            name=clean_name,
            description=description.strip(),
            max_guests=max_guests,
            smart_lock_device_id=f"lock-{clean_code.lower()}",
            lock_capabilities_json={"supports_pin": True, "supports_temp_pin": True},
            readiness_status="READY",
            extension_hourly_price_vnd=extension_hourly_price_vnd,
            is_published=True,
        )
        session.add(room)
        session.flush()

        for pkg_code, duration_hours in PACKAGE_DURATIONS_HOURS.items():
            session.add(
                RoomPackagePrice(
                    room_id=room.id,
                    package_code=pkg_code,
                    duration_hours=duration_hours,
                    price_vnd=int(package_prices[pkg_code]),
                    updated_at=now_vn,
                )
            )

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="CREATE_ROOM",
            reference_type="ROOM",
            reference_code=room.code,
            created_at=now_vn,
            reason=f"Thêm phòng mới {room.code} — {room.name}.",
        )
        return room

    def update_room_and_prices(
        self,
        session: Session,
        *,
        actor: User,
        room_id: uuid.UUID,
        name: str | None,
        description: str | None,
        max_guests: int | None,
        extension_hourly_price_vnd: int | None,
        is_published: bool | None,
        package_prices: dict[str, int] | None,
        now: datetime,
    ) -> Room:
        now_vn = ensure_vn_tz(now)
        room = session.get(Room, room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")
        if name is not None:
            room.name = name.strip()
        if description is not None:
            room.description = description.strip()
        if max_guests is not None:
            if max_guests <= 0:
                raise ValueError("INVALID_MAX_GUESTS")
            room.max_guests = max_guests
        if extension_hourly_price_vnd is not None:
            if extension_hourly_price_vnd <= 0:
                raise ValueError("INVALID_PRICE")
            room.extension_hourly_price_vnd = extension_hourly_price_vnd
        if is_published is not None:
            room.is_published = is_published

        if package_prices:
            for pkg_code, price_vnd in package_prices.items():
                if pkg_code not in PACKAGE_DURATIONS_HOURS or price_vnd <= 0:
                    raise ValueError("INVALID_PACKAGE_PRICE")
                row = session.scalar(
                    select(RoomPackagePrice).where(
                        RoomPackagePrice.room_id == room.id,
                        RoomPackagePrice.package_code == pkg_code,
                    )
                )
                if row is None:
                    session.add(
                        RoomPackagePrice(
                            room_id=room.id,
                            package_code=pkg_code,
                            duration_hours=PACKAGE_DURATIONS_HOURS[pkg_code],
                            price_vnd=price_vnd,
                            updated_at=now_vn,
                        )
                    )
                else:
                    row.price_vnd = price_vnd
                    row.updated_at = now_vn

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="UPDATE_ROOM_CONFIG",
            reference_type="ROOM",
            reference_code=room.code,
            created_at=now_vn,
            reason="Cập nhật thông tin phòng và giá gói.",
        )
        session.flush()
        return room

    def publish_house_rule_version(
        self,
        session: Session,
        *,
        actor: User,
        homestay_id: uuid.UUID,
        room_id: uuid.UUID | None,
        content_vi: str,
        now: datetime,
    ) -> HouseRuleVersion:
        now_vn = ensure_vn_tz(now)
        hs = session.get(Homestay, homestay_id)
        if hs is None:
            raise ValueError("HOMESTAY_NOT_FOUND")

        stmt = select(HouseRuleVersion).where(HouseRuleVersion.homestay_id == homestay_id)
        if room_id is None:
            stmt = stmt.where(HouseRuleVersion.room_id.is_(None))
        else:
            stmt = stmt.where(HouseRuleVersion.room_id == room_id)
        latest = session.scalar(stmt.order_by(HouseRuleVersion.version_number.desc()))
        next_ver = (latest.version_number + 1) if latest else 1

        ver = HouseRuleVersion(
            homestay_id=homestay_id,
            room_id=room_id,
            version_number=next_ver,
            content_vi=content_vi.strip(),
            created_by_user_id=actor.id,
            created_at=now_vn,
        )
        session.add(ver)
        session.flush()

        if room_id is None:
            hs.current_general_rule_version_id = ver.id
            hs.updated_at = now_vn
        else:
            room = session.get(Room, room_id)
            if room is None:
                raise ValueError("ROOM_NOT_FOUND")
            room.current_room_rule_version_id = ver.id

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="PUBLISH_HOUSE_RULE",
            reference_type="HOUSE_RULE",
            reference_code=f"RULE-V{next_ver}",
            created_at=now_vn,
            reason="Ban hành phiên bản nội quy mới.",
        )
        session.flush()
        return ver

    def update_homestay_settings(
        self,
        session: Session,
        *,
        actor: User,
        homestay_id: uuid.UUID,
        support_phone: str | None,
        cancellation_policy_json: dict[str, Any] | None,
        policy_text_vi: str | None,
        now: datetime,
    ) -> Homestay:
        now_vn = ensure_vn_tz(now)
        hs = session.get(Homestay, homestay_id)
        if hs is None:
            raise ValueError("HOMESTAY_NOT_FOUND")

        if (cancellation_policy_json is not None or policy_text_vi is not None) and actor.role != ROLE_OWNER:
            raise PermissionError("OWNER_REQUIRED_FOR_DEFAULT_POLICY")

        if support_phone is not None:
            hs.support_phone = support_phone.strip()
        if cancellation_policy_json is not None:
            hs.cancellation_policy_json = cancellation_policy_json
        if policy_text_vi is not None:
            hs.policy_text_vi = policy_text_vi.strip()
        hs.updated_at = now_vn

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="UPDATE_HOMESTAY_SETTINGS",
            reference_type="HOMESTAY",
            reference_code="HOMESTAY",
            created_at=now_vn,
            reason="Cập nhật SĐT hỗ trợ / chính sách homestay.",
        )
        session.flush()
        return hs

    def create_maintenance_block(
        self,
        session: Session,
        *,
        actor: User,
        room_id: uuid.UUID,
        start_at: datetime,
        end_at: datetime,
        reason: str,
        now: datetime,
    ) -> MaintenanceBlock:
        now_vn = ensure_vn_tz(now)
        s_vn = ensure_vn_tz(start_at)
        e_vn = ensure_vn_tz(end_at)
        if e_vn <= s_vn:
            raise ValueError("INVALID_MAINTENANCE_WINDOW")
        room = session.get(Room, room_id)
        if room is None:
            raise ValueError("ROOM_NOT_FOUND")

        block = MaintenanceBlock(
            room_id=room.id,
            created_by_user_id=actor.id,
            start_at=s_vn,
            end_at=e_vn,
            reason=reason.strip(),
        )
        session.add(block)
        session.flush()

        slot = RoomScheduleSlot(
            room_id=room.id,
            slot_type="MAINTENANCE",
            occupied_start_at=s_vn,
            occupied_end_at=e_vn,
            is_active=True,
            maintenance_block_id=block.id,
        )
        try:
            session.add(slot)
            session.flush()
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            raise RoomConflictError("Khung giờ bảo trì bị trùng với lượt đặt hoặc lịch giữ hiện có.") from exc

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="CREATE_MAINTENANCE_BLOCK",
            reference_type="ROOM",
            reference_code=room.code,
            created_at=now_vn,
            reason=f"Chặn lịch bảo trì: {reason.strip()}",
        )
        session.flush()
        return block

    # ------------------------------------------------------------------
    # T036: Danh sách booking, Check-in thủ công lũy đẳng, Hủy, Đổi, NO_SHOW, Đối soát
    # ------------------------------------------------------------------
    @staticmethod
    def list_admin_bookings(session: Session, now: datetime) -> list[dict[str, Any]]:
        now_vn = ensure_vn_tz(now)
        bookings = session.scalars(select(Booking).order_by(Booking.check_in_at.asc())).all()
        rooms_by_id = {r.id: r for r in session.scalars(select(Room)).all()}
        out: list[dict[str, Any]] = []
        for b in bookings:
            r = rooms_by_id.get(b.room_id)
            cin = ensure_vn_tz(b.check_in_at)
            cout = ensure_vn_tz(b.check_out_at)
            buf = ensure_vn_tz(b.buffer_end_at)
            room_ready = bool(r is not None and r.readiness_status == "READY")
            can_manual_checkin = bool(
                b.lifecycle_status == "CONFIRMED"
                and b.checked_in_at is None
                and room_ready
                and now_vn >= cin
            )
            can_mark_no_show = bool(
                b.lifecycle_status == "CONFIRMED"
                and b.checked_in_at is None
                and now_vn > cin
            )
            rem_vi = {
                "NOT_REQUESTED": "Chưa phát sinh",
                "AWAITING_PAYMENT": "Chờ thanh toán",
                "PAID": "Đã thanh toán đủ",
                "OVERDUE_DEBT": "Quá hạn thanh toán",
            }.get(b.remaining_payment_status, b.remaining_payment_status)
            out.append(
                {
                    "id": str(b.id),
                    "booking_code": b.booking_code,
                    "room_id": str(b.room_id),
                    "room_code": r.code if r else "",
                    "room_readiness_status": r.readiness_status if r else "READY",
                    "guest_full_name": b.guest_full_name,
                    "guest_phone": b.guest_phone,
                    "package_code": b.package_code,
                    "check_in_at": cin.isoformat(),
                    "check_out_at": cout.isoformat(),
                    "buffer_end_at": buf.isoformat(),
                    "quoted_total_vnd": b.quoted_total_vnd,
                    "deposit_required_vnd": b.deposit_required_vnd,
                    "paid_amount_vnd": b.paid_amount_vnd,
                    "refunded_amount_vnd": b.refunded_amount_vnd,
                    "lifecycle_status": b.lifecycle_status,
                    "age_check_status": b.age_check_status,
                    "deposit_status": b.deposit_status,
                    "remaining_payment_status": b.remaining_payment_status,
                    "remaining_payment_status_vi": rem_vi,
                    "lock_sync_status": b.lock_sync_status,
                    "code_delivery_status": b.code_delivery_status,
                    "cleaning_status": b.cleaning_status,
                    "checked_in_at": ensure_vn_tz(b.checked_in_at).isoformat() if b.checked_in_at else None,
                    "checkin_source": b.checkin_source,
                    "can_manual_checkin": can_manual_checkin,
                    "can_mark_no_show": can_mark_no_show,
                }
            )
        return out

    def manual_confirm_checkin(
        self,
        session: Session,
        *,
        actor: User,
        booking_id: uuid.UUID,
        now: datetime,
    ) -> dict[str, Any]:
        now_vn = ensure_vn_tz(now)
        booking = session.get(Booking, booking_id)
        if booking is None:
            raise ValueError("BOOKING_NOT_FOUND")

        if booking.checked_in_at is not None:
            return {
                "booking_code": booking.booking_code,
                "lifecycle_status": booking.lifecycle_status,
                "remaining_payment_status": booking.remaining_payment_status,
                "already_checked_in": True,
                "first_checkin": False,
            }

        if booking.lifecycle_status != "CONFIRMED":
            raise ValueError("BOOKING_NOT_CONFIRMED")
        if now_vn < ensure_vn_tz(booking.check_in_at):
            raise ValueError("CHECKIN_TIME_NOT_REACHED")
        room = session.get(Room, booking.room_id)
        if room is None or room.readiness_status != "READY":
            raise ValueError("ROOM_NOT_READY")

        first = AccessCodeService().record_first_checkin_if_needed(
            session,
            booking=booking,
            source="MANAGER_MANUAL",
            now=now_vn,
            confirmed_by_user_id=actor.id,
        )
        if first:
            self.audit.log_action(
                session,
                actor_user_id=actor.id,
                actor_role=actor.role,
                action="MANUAL_CONFIRM_CHECKIN",
                reference_type="BOOKING",
                reference_code=booking.booking_code,
                created_at=now_vn,
                reason="Quản lý xác nhận check-in thủ công.",
            )
        session.flush()
        return {
            "booking_code": booking.booking_code,
            "lifecycle_status": booking.lifecycle_status,
            "remaining_payment_status": booking.remaining_payment_status,
            "already_checked_in": not first,
            "first_checkin": first,
        }

    def _revoke_booking_codes_and_jobs(self, session: Session, booking: Booking, now_vn: datetime) -> None:
        room = session.get(Room, booking.room_id)
        adapters = get_adapters()
        codes = session.scalars(
            select(AccessCode).where(
                AccessCode.booking_id == booking.id,
                AccessCode.code_type == "BOOKING_CHECKIN",
                AccessCode.code_state.notin_(["REVOKED", "EXPIRED"]),
            )
        ).all()
        for code in codes:
            if room and code.provider_code_ref:
                adapters.lock.revoke_code(room.smart_lock_device_id, code.provider_code_ref)
            code.code_state = "REVOKED"
            code.revoked_confirmed_at = now_vn
            self.scheduler.cancel_pending_jobs_for_target(session, code.id)

        self.scheduler.cancel_pending_jobs_for_target(session, booking.id)
        if codes:
            booking.lock_sync_status = "REVOKED"

        slots = session.scalars(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.booking_id == booking.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
            )
        ).all()
        for s in slots:
            s.is_active = False

    def cancel_booking(
        self,
        session: Session,
        *,
        actor: User,
        booking_id: uuid.UUID,
        is_owner_fault: bool,
        reason: str,
        now: datetime,
    ) -> dict[str, Any]:
        now_vn = ensure_vn_tz(now)
        booking = session.get(Booking, booking_id)
        if booking is None:
            raise ValueError("BOOKING_NOT_FOUND")
        if booking.lifecycle_status in ("CANCELLED", "NO_SHOW", "COMPLETED"):
            raise ValueError("BOOKING_ALREADY_CLOSED")
        if booking.checked_in_at is not None and not is_owner_fault:
            raise ValueError("ALREADY_CHECKED_IN_USE_EARLY_CHECKOUT")

        refund_vnd = calculate_refund_amount(
            deposit_paid_vnd=min(booking.paid_amount_vnd, booking.deposit_required_vnd),
            cancel_requested_at=now_vn,
            check_in_at=ensure_vn_tz(booking.check_in_at),
            is_owner_fault=is_owner_fault,
            total_paid_vnd=booking.paid_amount_vnd,
        )
        self._revoke_booking_codes_and_jobs(session, booking, now_vn)
        booking.lifecycle_status = "CANCELLED"
        booking.refunded_amount_vnd = refund_vnd

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="CANCEL_BOOKING_OWNER_FAULT" if is_owner_fault else "CANCEL_BOOKING",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            created_at=now_vn,
            reason=f"{reason.strip()} (Hoàn: {refund_vnd}đ)",
        )
        session.flush()
        return {
            "booking_code": booking.booking_code,
            "lifecycle_status": booking.lifecycle_status,
            "refunded_amount_vnd": refund_vnd,
            "lock_sync_status": booking.lock_sync_status,
        }

    def reschedule_or_change_room(
        self,
        session: Session,
        *,
        actor: User,
        booking_id: uuid.UUID,
        new_room_id: uuid.UUID,
        new_package_code: str,
        new_check_in_date: date,
        new_check_in_time: time | None,
        now: datetime,
    ) -> dict[str, Any]:
        now_vn = ensure_vn_tz(now)
        booking = session.get(Booking, booking_id)
        if booking is None:
            raise ValueError("BOOKING_NOT_FOUND")
        if booking.lifecycle_status != "CONFIRMED" or booking.checked_in_at is not None:
            raise ValueError("CANNOT_RESCHEDULE_AFTER_CHECKIN")

        new_room = session.get(Room, new_room_id)
        if new_room is None:
            raise ValueError("ROOM_NOT_FOUND")

        window = compute_stay_window(new_package_code, new_check_in_date, new_check_in_time)

        # Kiểm tra xung đột lịch mới (trừ chính slot của lượt đặt này)
        conflict = session.scalar(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.room_id == new_room.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                (RoomScheduleSlot.booking_id != booking.id) | (RoomScheduleSlot.booking_id.is_(None)),
                RoomScheduleSlot.occupied_start_at < window.buffer_end_at,
                RoomScheduleSlot.occupied_end_at > window.check_in_at,
            )
        )
        if conflict is not None:
            raise RoomConflictError("Lịch phòng mới bị trùng với lượt đặt hoặc bảo trì khác.")

        self._revoke_booking_codes_and_jobs(session, booking, now_vn)

        booking.room_id = new_room.id
        booking.package_code = new_package_code
        booking.check_in_at = window.check_in_at
        booking.check_out_at = window.check_out_at
        booking.buffer_end_at = window.buffer_end_at
        booking.code_delivery_status = "PENDING_CONDITIONS"

        new_slot = RoomScheduleSlot(
            room_id=new_room.id,
            slot_type="BOOKING_CONFIRMED",
            occupied_start_at=window.check_in_at,
            occupied_end_at=window.buffer_end_at,
            is_active=True,
            booking_id=booking.id,
        )
        try:
            session.add(new_slot)
            session.flush()
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            raise RoomConflictError("Lịch phòng mới vừa có người giữ.") from exc

        AccessCodeService().issue_and_sync_checkin_code(session, booking, now_vn)
        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="RESCHEDULE_OR_CHANGE_ROOM",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            created_at=now_vn,
            reason=f"Đổi sang phòng {new_room.code} lúc {window.check_in_at.isoformat()}.",
        )
        session.flush()
        return {
            "booking_code": booking.booking_code,
            "room_code": new_room.code,
            "check_in_at": window.check_in_at.isoformat(),
            "check_out_at": window.check_out_at.isoformat(),
            "lock_sync_status": booking.lock_sync_status,
        }

    def mark_no_show(
        self,
        session: Session,
        *,
        actor: User,
        booking_id: uuid.UUID,
        reason: str,
        now: datetime,
    ) -> dict[str, Any]:
        now_vn = ensure_vn_tz(now)
        booking = session.get(Booking, booking_id)
        if booking is None:
            raise ValueError("BOOKING_NOT_FOUND")
        if booking.lifecycle_status != "CONFIRMED" or booking.checked_in_at is not None:
            raise ValueError("CANNOT_MARK_NO_SHOW")
        if now_vn <= ensure_vn_tz(booking.check_in_at):
            raise ValueError("CHECKIN_WINDOW_NOT_PASSED")

        self._revoke_booking_codes_and_jobs(session, booking, now_vn)
        booking.lifecycle_status = "NO_SHOW"
        booking.refunded_amount_vnd = 0
        booking.no_show_marked_at = now_vn
        booking.no_show_reason = reason.strip()

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="MARK_NO_SHOW",
            reference_type="BOOKING",
            reference_code=booking.booking_code,
            created_at=now_vn,
            reason=f"Đánh dấu NO_SHOW (0% hoàn cọc, không thu thêm 50% còn lại): {reason.strip()}",
        )
        session.flush()
        return {
            "booking_code": booking.booking_code,
            "lifecycle_status": booking.lifecycle_status,
            "refunded_amount_vnd": 0,
            "remaining_payment_status": booking.remaining_payment_status,
        }

    def resolve_reconciliation(
        self,
        session: Session,
        *,
        actor: User,
        txn_id: uuid.UUID,
        resolution_note: str,
        now: datetime,
    ) -> dict[str, Any]:
        now_vn = ensure_vn_tz(now)
        txn = session.get(PaymentTransaction, txn_id)
        if txn is None:
            raise ValueError("TRANSACTION_NOT_FOUND")
        if txn.status != "NEEDS_RECONCILIATION":
            raise ValueError("TRANSACTION_NOT_PENDING_RECONCILIATION")

        txn.status = "RESOLVED_MANUAL"
        txn.reconciliation_note = resolution_note.strip()
        ref_code = txn.provider_txn_id[:40]
        if txn.booking_id:
            b = session.get(Booking, txn.booking_id)
            if b is not None:
                ref_code = b.booking_code
                if b.deposit_status == "NEEDS_RECONCILIATION":
                    b.deposit_status = "RECONCILED_MANUAL"

        self.audit.log_action(
            session,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="RECONCILE_PAYMENT",
            reference_type="PAYMENT_TXN",
            reference_code=ref_code,
            created_at=now_vn,
            reason=resolution_note.strip(),
        )
        session.flush()
        return {"txn_id": str(txn.id), "status": txn.status, "reconciliation_note": txn.reconciliation_note}

    @staticmethod
    def list_reconciliations(session: Session) -> list[dict[str, Any]]:
        txns = session.scalars(
            select(PaymentTransaction)
            .where(PaymentTransaction.status == "NEEDS_RECONCILIATION")
            .order_by(PaymentTransaction.webhook_received_at.desc())
        ).all()
        return [
            {
                "id": str(t.id),
                "provider_name": t.provider_name,
                "provider_txn_id": t.provider_txn_id,
                "reported_purpose": t.reported_purpose,
                "amount_vnd": t.amount_vnd,
                "mismatch_reason": t.mismatch_reason,
                "webhook_received_at": ensure_vn_tz(t.webhook_received_at).isoformat(),
            }
            for t in txns
        ]

    @staticmethod
    def list_overdue_debts(session: Session) -> list[dict[str, Any]]:
        rows = session.scalars(
            select(Booking).where(Booking.remaining_payment_status == "OVERDUE_DEBT")
        ).all()
        return [
            {
                "booking_code": b.booking_code,
                "guest_full_name": b.guest_full_name,
                "guest_phone": b.guest_phone,
                "overdue_amount_vnd": max(0, b.quoted_total_vnd - b.paid_amount_vnd),
            }
            for b in rows
        ]

    @staticmethod
    def list_audit_logs(session: Session, limit: int = 50) -> list[dict[str, Any]]:
        logs = session.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
        return [
            {
                "id": str(log.id),
                "actor_role": log.actor_role,
                "action": log.action,
                "reference_type": log.reference_type,
                "reference_code": log.reference_code,
                "reason": log.reason,
                "created_at": ensure_vn_tz(log.created_at).isoformat(),
            }
            for log in logs
        ]
