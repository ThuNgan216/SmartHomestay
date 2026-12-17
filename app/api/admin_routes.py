# -*- coding: utf-8 -*-
"""API Phân hệ Chủ Homestay & Quản lý (/api/v1/admin/*) — gắn RbacPermissionGuard chặt chẽ."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.api.deps import require_permission, require_role
from app.db.models import User
from app.db.session import get_db, run_in_immediate_tx
from app.domain.permissions import (
    PERM_AUDIT_VIEW,
    PERM_BOOKING_CONFIRM_CHECKIN,
    PERM_BOOKING_RECONCILE,
    PERM_SETTINGS_MANAGE,
    PERM_TEMP_CODE_APPROVE,
    PERM_TEMP_CODE_RESET,
    PERM_TEMP_CODE_REVOKE,
    PERM_TEMP_CODE_VIEW,
    PERM_USERS_MANAGE_RBAC,
    ROLE_MANAGER,
    ROLE_OWNER,
)
from app.services.admin_service import AdminService
from app.services.booking_service import RoomConflictError
from app.services.lost_item_service import LostItemService

router = APIRouter(prefix="/api/v1/admin", tags=["Quản lý & Chủ Homestay"])


class CreateInternalUserIn(BaseModel):
    email_or_phone: str
    full_name: str
    phone: str
    password: str = Field(min_length=12, max_length=100, pattern=r"^\S+$")
    role: str
    permissions: list[str] | None = None


class UpdatePermissionsIn(BaseModel):
    permissions: list[str] | None = None
    is_active: bool | None = None


class CreateRoomIn(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    max_guests: int = Field(default=2, ge=1, le=20)
    extension_hourly_price_vnd: int = Field(default=120000, gt=0)
    package_prices: dict[str, int]


class UpdateRoomIn(BaseModel):
    name: str | None = None
    description: str | None = None
    max_guests: int | None = None
    extension_hourly_price_vnd: int | None = None
    is_published: bool | None = None
    package_prices: dict[str, int] | None = None


class PublishRuleIn(BaseModel):
    room_id: str | None = None
    content_vi: str = Field(min_length=5)


class HomestaySettingsIn(BaseModel):
    support_phone: str | None = None
    cancellation_policy_json: dict[str, Any] | None = None
    policy_text_vi: str | None = None


class MaintenanceBlockIn(BaseModel):
    room_id: str
    start_at: datetime
    end_at: datetime
    reason: str = Field(min_length=2)


class CancelBookingIn(BaseModel):
    is_owner_fault: bool = False
    reason: str = "Khách yêu cầu hủy"


class RescheduleIn(BaseModel):
    new_room_id: str
    new_package_code: str
    new_check_in_date: date
    new_check_in_time: time | None = None


class NoShowIn(BaseModel):
    reason: str = "Quá giờ nhận phòng không thấy khách đến"


class ReconcileIn(BaseModel):
    resolution_note: str = Field(min_length=3)


def _require_owner_rbac(
    owner: User = Depends(require_role(ROLE_OWNER)),
    _perm: User = Depends(require_permission(PERM_USERS_MANAGE_RBAC)),
) -> User:
    return owner


# ------------------------------------------------------------------
# T034: OWNER quản lý tài khoản nội bộ & phân quyền RBAC
# ------------------------------------------------------------------
@router.get("/users")
def list_users(
    owner: User = Depends(_require_owner_rbac),
    db: Session = Depends(get_db),
) -> dict:
    return {"users": AdminService.list_internal_users(db, homestay_id=owner.homestay_id)}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    body: CreateInternalUserIn,
    owner: User = Depends(_require_owner_rbac),
    db: Session = Depends(get_db),
) -> dict:
    now = get_adapters().clock.now()
    try:
        u = AdminService().create_internal_user(
            db,
            actor_owner=owner,
            email_or_phone=body.email_or_phone,
            full_name=body.full_name,
            phone=body.phone,
            password=body.password,
            role=body.role,
            permissions=body.permissions,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 409 if code == "EMAIL_OR_PHONE_EXISTS" else 400
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    return {
        "id": str(u.id),
        "email_or_phone": u.email_or_phone,
        "full_name": u.full_name,
        "role": u.role,
        "permissions": list(u.permissions_json or []),
        "is_active": u.is_active,
    }


@router.patch("/users/{user_id}/permissions")
def update_user_permissions(
    user_id: str,
    body: UpdatePermissionsIn,
    owner: User = Depends(_require_owner_rbac),
    db: Session = Depends(get_db),
) -> dict:
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "USER_NOT_FOUND", "message_vi": "Không thấy tài khoản.", "details": {}})
    now = get_adapters().clock.now()
    try:
        u = AdminService().update_user_permissions(
            db,
            actor_owner=owner,
            target_user_id=uid,
            permissions=body.permissions,
            is_active=body.is_active,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "USER_NOT_FOUND" else 400
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    return {
        "id": str(u.id),
        "permissions": list(u.permissions_json or []),
        "is_active": u.is_active,
    }


# ------------------------------------------------------------------
# T035: Cấu hình phòng, giá 4 gói, nội quy, SĐT, chính sách & bảo trì
# ------------------------------------------------------------------
@router.post("/rooms", status_code=status.HTTP_201_CREATED)
def create_room(
    body: CreateRoomIn,
    actor: User = Depends(require_permission(PERM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    now = get_adapters().clock.now()
    try:
        r = AdminService().create_room(
            db,
            actor=actor,
            code=body.code,
            name=body.name,
            description=body.description,
            max_guests=body.max_guests,
            extension_hourly_price_vnd=body.extension_hourly_price_vnd,
            package_prices=body.package_prices,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 409 if code == "ROOM_CODE_EXISTS" else 400
        msg = "Mã phòng này đã tồn tại." if code == "ROOM_CODE_EXISTS" else code
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": msg, "details": {}})
    return {"id": str(r.id), "code": r.code, "name": r.name}


@router.put("/rooms/{room_id}")
def update_room(
    room_id: str,
    body: UpdateRoomIn,
    actor: User = Depends(require_permission(PERM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(room_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Không thấy phòng.", "details": {}})
    now = get_adapters().clock.now()
    try:
        r = AdminService().update_room_and_prices(
            db,
            actor=actor,
            room_id=rid,
            name=body.name,
            description=body.description,
            max_guests=body.max_guests,
            extension_hourly_price_vnd=body.extension_hourly_price_vnd,
            is_published=body.is_published,
            package_prices=body.package_prices,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        raise HTTPException(status_code=404 if code == "ROOM_NOT_FOUND" else 400, detail={"error_code": code, "message_vi": code, "details": {}})
    return {"id": str(r.id), "code": r.code, "name": r.name}


@router.post("/house-rules", status_code=status.HTTP_201_CREATED)
def publish_house_rule(
    body: PublishRuleIn,
    actor: User = Depends(require_permission(PERM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if actor.homestay_id is None:
        raise HTTPException(status_code=400, detail={"error_code": "NO_HOMESTAY", "message_vi": "Tài khoản chưa gắn cơ sở.", "details": {}})
    rid = uuid.UUID(body.room_id) if body.room_id else None
    now = get_adapters().clock.now()
    try:
        ver = AdminService().publish_house_rule_version(
            db, actor=actor, homestay_id=actor.homestay_id, room_id=rid, content_vi=body.content_vi, now=now
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})
    return {"id": str(ver.id), "version_number": ver.version_number}


@router.put("/homestay/settings")
def update_homestay_settings(
    body: HomestaySettingsIn,
    actor: User = Depends(require_permission(PERM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    if actor.homestay_id is None:
        raise HTTPException(status_code=400, detail={"error_code": "NO_HOMESTAY", "message_vi": "Tài khoản chưa gắn cơ sở.", "details": {}})
    now = get_adapters().clock.now()
    try:
        hs = AdminService().update_homestay_settings(
            db,
            actor=actor,
            homestay_id=actor.homestay_id,
            support_phone=body.support_phone,
            cancellation_policy_json=body.cancellation_policy_json,
            policy_text_vi=body.policy_text_vi,
            now=now,
        )
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail={"error_code": str(exc), "message_vi": "Chỉ Chủ Homestay (OWNER) được thay đổi chính sách mặc định cấp cơ sở.", "details": {}})
    return {"support_phone": hs.support_phone, "policy_text_vi": hs.policy_text_vi}


@router.post("/maintenance-blocks", status_code=status.HTTP_201_CREATED)
def create_maintenance_block(
    body: MaintenanceBlockIn,
    actor: User = Depends(require_permission(PERM_SETTINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(body.room_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Không thấy phòng.", "details": {}})
    now = get_adapters().clock.now()
    try:
        blk = AdminService().create_maintenance_block(
            db, actor=actor, room_id=rid, start_at=body.start_at, end_at=body.end_at, reason=body.reason, now=now
        )
        db.commit()
    except RoomConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"error_code": "MAINTENANCE_CONFLICT", "message_vi": str(exc), "details": {}})
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})
    return {"id": str(blk.id), "reason": blk.reason}


# ------------------------------------------------------------------
# T036: Quản lý lượt đặt, Check-in thủ công lũy đẳng, Hủy/Đổi/NO_SHOW & Đối soát
# ------------------------------------------------------------------
@router.get("/bookings")
def list_admin_bookings(
    _actor: User = Depends(require_role(ROLE_OWNER, ROLE_MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    now = get_adapters().clock.now()
    return {"bookings": AdminService.list_admin_bookings(db, now)}


@router.post("/bookings/{booking_id}/confirm-checkin")
def manual_confirm_checkin(
    booking_id: str,
    actor: User = Depends(require_permission(PERM_BOOKING_CONFIRM_CHECKIN)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        bid = uuid.UUID(booking_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "BOOKING_NOT_FOUND", "message_vi": "Không thấy lượt đặt.", "details": {}})

    now = get_adapters().clock.now()

    def _tx(tx_db: Session) -> dict:
        actor_in_tx = tx_db.get(User, actor.id) or actor
        return AdminService().manual_confirm_checkin(tx_db, actor=actor_in_tx, booking_id=bid, now=now)

    try:
        return run_in_immediate_tx(db, _tx)
    except ValueError as exc:
        code = str(exc)
        sc = 404 if code == "BOOKING_NOT_FOUND" else 409
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: str,
    body: CancelBookingIn,
    actor: User = Depends(require_role(ROLE_OWNER, ROLE_MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        bid = uuid.UUID(booking_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "BOOKING_NOT_FOUND", "message_vi": "Không thấy lượt đặt.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = AdminService().cancel_booking(
            db, actor=actor, booking_id=bid, is_owner_fault=body.is_owner_fault, reason=body.reason, now=now
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        raise HTTPException(status_code=404 if code == "BOOKING_NOT_FOUND" else 409, detail={"error_code": code, "message_vi": code, "details": {}})
    return res


@router.post("/bookings/{booking_id}/reschedule")
def reschedule_booking(
    booking_id: str,
    body: RescheduleIn,
    actor: User = Depends(require_role(ROLE_OWNER, ROLE_MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        bid = uuid.UUID(booking_id)
        new_rid = uuid.UUID(body.new_room_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "NOT_FOUND", "message_vi": "Không thấy lượt đặt hoặc phòng.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = AdminService().reschedule_or_change_room(
            db,
            actor=actor,
            booking_id=bid,
            new_room_id=new_rid,
            new_package_code=body.new_package_code,
            new_check_in_date=body.new_check_in_date,
            new_check_in_time=body.new_check_in_time,
            now=now,
        )
        db.commit()
    except RoomConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"error_code": "ROOM_TIME_CONFLICT", "message_vi": str(exc), "details": {}})
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})
    return res


@router.post("/bookings/{booking_id}/mark-no-show")
def mark_booking_no_show(
    booking_id: str,
    body: NoShowIn,
    actor: User = Depends(require_role(ROLE_OWNER, ROLE_MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        bid = uuid.UUID(booking_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "BOOKING_NOT_FOUND", "message_vi": "Không thấy lượt đặt.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = AdminService().mark_no_show(db, actor=actor, booking_id=bid, reason=body.reason, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        raise HTTPException(status_code=404 if code == "BOOKING_NOT_FOUND" else 409, detail={"error_code": code, "message_vi": code, "details": {}})
    return res


@router.get("/reconciliations")
def list_reconciliations(
    _actor: User = Depends(require_permission(PERM_BOOKING_RECONCILE)),
    db: Session = Depends(get_db),
) -> dict:
    return {"transactions": AdminService.list_reconciliations(db)}


@router.post("/payments/{txn_id}/reconcile")
def resolve_reconciliation(
    txn_id: str,
    body: ReconcileIn,
    actor: User = Depends(require_permission(PERM_BOOKING_RECONCILE)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        tid = uuid.UUID(txn_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "TRANSACTION_NOT_FOUND", "message_vi": "Không thấy giao dịch.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = AdminService().resolve_reconciliation(
            db, actor=actor, txn_id=tid, resolution_note=body.resolution_note, now=now
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=404 if str(exc) == "TRANSACTION_NOT_FOUND" else 409, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})
    return res


@router.get("/debts")
def list_debts(
    _actor: User = Depends(require_permission(PERM_BOOKING_RECONCILE)),
    db: Session = Depends(get_db),
) -> dict:
    return {"debts": AdminService.list_overdue_debts(db)}


@router.get("/audit-logs")
def list_audit_logs(
    _actor: User = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: Session = Depends(get_db),
) -> dict:
    return {"logs": AdminService.list_audit_logs(db)}


# ------------------------------------------------------------------
# Bảo vệ RBAC cho 4 thao tác Mã tạm (T032; nghiệp vụ chi tiết triển khai ở Phase 7)
# ------------------------------------------------------------------
class ApproveLostItemIn(BaseModel):
    approved_start_at: datetime | None = None
    approved_end_at: datetime | None = None


class CompleteLostItemIn(BaseModel):
    reason: str = "Khách đã lấy xong đồ bỏ quên"


@router.get("/lost-items")
def list_lost_items(
    _actor: User = Depends(require_role(ROLE_OWNER, ROLE_MANAGER)),
    db: Session = Depends(get_db),
) -> dict:
    return {"requests": LostItemService.list_requests_for_admin(db)}


@router.post("/lost-items/{req_id}/approve")
def approve_lost_item(
    req_id: str,
    body: ApproveLostItemIn | None = None,
    actor: User = Depends(require_permission(PERM_TEMP_CODE_APPROVE)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(req_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "LOST_ITEM_REQUEST_NOT_FOUND", "message_vi": "Không thấy yêu cầu.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = LostItemService().approve_request(
            db,
            actor=actor,
            request_id=rid,
            approved_start_at=body.approved_start_at if body else None,
            approved_end_at=body.approved_end_at if body else None,
            now=now,
        )
        db.commit()
    except RoomConflictError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"error_code": "LOST_ITEM_TIME_CONFLICT", "message_vi": str(exc), "details": {}})
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "LOST_ITEM_REQUEST_NOT_FOUND" else 409
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"error_code": str(exc), "message_vi": "Khóa đồng bộ thất bại.", "details": {}})
    return res


@router.post("/lost-items/{req_id}/reveal-code")
def reveal_lost_item_code(
    req_id: str,
    actor: User = Depends(require_permission(PERM_TEMP_CODE_VIEW)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(req_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "LOST_ITEM_REQUEST_NOT_FOUND", "message_vi": "Không thấy yêu cầu.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = LostItemService().reveal_temp_code(db, actor=actor, request_id=rid, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "LOST_ITEM_REQUEST_NOT_FOUND" else 409
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    return res


@router.post("/lost-items/{req_id}/reset-code")
def reset_lost_item_code(
    req_id: str,
    actor: User = Depends(require_permission(PERM_TEMP_CODE_RESET)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(req_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "LOST_ITEM_REQUEST_NOT_FOUND", "message_vi": "Không thấy yêu cầu.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = LostItemService().reset_temp_code(db, actor=actor, request_id=rid, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "LOST_ITEM_REQUEST_NOT_FOUND" else 409
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"error_code": str(exc), "message_vi": "Khóa mất kết nối, chưa thể đặt lại mã.", "details": {}})
    return res


@router.post("/lost-items/{req_id}/complete")
def complete_lost_item_request(
    req_id: str,
    body: CompleteLostItemIn | None = None,
    actor: User = Depends(require_permission(PERM_TEMP_CODE_REVOKE)),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(req_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "LOST_ITEM_REQUEST_NOT_FOUND", "message_vi": "Không thấy yêu cầu.", "details": {}})
    now = get_adapters().clock.now()
    try:
        res = LostItemService().complete_or_revoke_temp_code(
            db, actor=actor, request_id=rid, reason=body.reason if body else "Hoàn tất", now=now
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "LOST_ITEM_REQUEST_NOT_FOUND" else 409
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    return res
