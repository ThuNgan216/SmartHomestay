# -*- coding: utf-8 -*-
"""API Phân hệ Nhân viên Dọn phòng (/api/v1/staff/*) — gắn RbacPermissionGuard."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.api.deps import require_permission
from app.db.models import User
from app.db.session import get_db
from app.services.housekeeping_service import HousekeepingService

router = APIRouter(prefix="/api/v1/staff", tags=["Nhân viên Dọn phòng"])


@router.get("/cleaning-tasks")
def list_cleaning_tasks(
    staff: User = Depends(require_permission("cleaning:view")),
    db: Session = Depends(get_db),
) -> dict:
    """Xem danh sách phòng CLEANING_PENDING (không lộ mã cửa khách, CCCD hay doanh thu)."""
    tasks = HousekeepingService.list_cleaning_tasks(db, homestay_id=staff.homestay_id)
    return {"tasks": tasks}


@router.post("/rooms/{room_id}/confirm-cleaned")
def confirm_room_cleaned(
    room_id: str,
    staff: User = Depends(require_permission("cleaning:confirm")),
    db: Session = Depends(get_db),
) -> dict:
    """Xác nhận đã dọn xong phòng; kiểm tra điều kiện kép để chuyển READY."""
    try:
        rid = uuid.UUID(room_id)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Phòng không tồn tại.", "details": {}},
        )

    now = get_adapters().clock.now()
    try:
        res = HousekeepingService().confirm_room_cleaned(db, room_id=rid, staff_user=staff, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        status_code = 404 if code == "ROOM_NOT_FOUND" else 409
        msg = "Phòng không tồn tại." if code == "ROOM_NOT_FOUND" else "Phòng hiện không ở trạng thái Chờ dọn (CLEANING_PENDING)."
        raise HTTPException(status_code=status_code, detail={"error_code": code, "message_vi": msg, "details": {}})
    return res
