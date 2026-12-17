# -*- coding: utf-8 -*-
"""API Chế độ mô phỏng /api/v1/sandbox/* (CHỈ ĐĂNG KÝ khi APP_ENV là development hoặc test)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mock.mock_clock import SimulatedClock
from app.adapters.mock.mock_payment import MockPaymentGatewayAdapter
from app.adapters.registry import get_adapters
from app.config import VN_TZ
from app.db.models import Booking, PaymentIntent, Room
from app.db.session import get_db
from app.services.access_code_service import AccessCodeService
from app.services.job_scheduler_service import JobSchedulerService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/api/v1/sandbox", tags=["Chế độ mô phỏng (Dev/Test)"])


class ClockAdvanceIn(BaseModel):
    minutes: int = 0
    hours: int = 0


class ClockSetIn(BaseModel):
    iso_time: str


class SimulateWebhookIn(BaseModel):
    status: str = "SUCCEEDED"
    amount_vnd: int | None = None
    reported_purpose: str | None = None
    provider_txn_id: str | None = None
    provider_paid_at: str | None = None


class TryUnlockIn(BaseModel):
    pin: str


class RoomStateIn(BaseModel):
    readiness_status: str  # READY | CLEANING_PENDING


class LockNetworkIn(BaseModel):
    online: bool


@router.get("/state")
def get_sandbox_state() -> dict:
    adapters = get_adapters()
    return {
        "now": adapters.clock.now().isoformat(),
        "notifications": [vars(n) for n in adapters.notif.sent[-10:]],
    }


@router.post("/clock/advance")
def advance_clock(body: ClockAdvanceIn, db: Session = Depends(get_db)) -> dict:
    adapters = get_adapters()
    if not isinstance(adapters.clock, SimulatedClock):
        raise HTTPException(status_code=400, detail="Đồng hồ hiện tại không ở chế độ mô phỏng.")
    new_now = adapters.clock.advance(minutes=body.minutes, hours=body.hours)
    ran = JobSchedulerService().run_due_jobs(db, now=new_now)
    db.commit()
    return {"now": new_now.isoformat(), "jobs_processed": ran}


@router.post("/clock/set")
def set_clock(body: ClockSetIn, db: Session = Depends(get_db)) -> dict:
    adapters = get_adapters()
    if not isinstance(adapters.clock, SimulatedClock):
        raise HTTPException(status_code=400, detail="Đồng hồ hiện tại không ở chế độ mô phỏng.")
    dt = datetime.fromisoformat(body.iso_time)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    new_now = adapters.clock.set_time(dt)
    ran = JobSchedulerService().run_due_jobs(db, now=new_now)
    db.commit()
    return {"now": new_now.isoformat(), "jobs_processed": ran}


@router.post("/payments/{intent_code}/simulate-webhook")
def simulate_payment_webhook(
    intent_code: str,
    body: SimulateWebhookIn,
    db: Session = Depends(get_db),
) -> dict:
    intent = db.scalar(select(PaymentIntent).where(PaymentIntent.intent_code == intent_code))
    if intent is None:
        raise HTTPException(status_code=404, detail={"error_code": "INTENT_NOT_FOUND", "message_vi": "Không thấy lệnh thu.", "details": {}})
    booking = db.get(Booking, intent.booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail={"error_code": "BOOKING_NOT_FOUND", "message_vi": "Không thấy lượt đặt.", "details": {}})

    adapters = get_adapters()
    if not isinstance(adapters.payment, MockPaymentGatewayAdapter):
        raise HTTPException(status_code=409, detail="Thanh toán mô phỏng đã bị tắt khi dùng SePay.")
    now = adapters.clock.now()
    payload = {
        "provider_txn_id": body.provider_txn_id or f"MOCK-TXN-{uuid.uuid4().hex[:8].upper()}",
        "intent_code": intent.intent_code,
        "booking_code": booking.booking_code,
        "reported_purpose": body.reported_purpose or intent.expected_purpose,
        "amount_vnd": body.amount_vnd if body.amount_vnd is not None else intent.expected_amount_vnd,
        "provider_paid_at": body.provider_paid_at or now.isoformat(),
        "status": body.status,
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = adapters.payment.sign_payload(raw)
    verified = adapters.payment.verify_webhook({"X-Mock-Signature": sig}, raw)
    res = PaymentService().process_verified_webhook(db, webhook=verified, webhook_received_at=now)
    if res.get("status") == "DEPOSIT_CONFIRMED":
        AccessCodeService().issue_and_sync_checkin_code(db, booking, now)
    db.commit()
    return res


@router.post("/locks/{room_code}/network-state")
def set_lock_network(room_code: str, body: LockNetworkIn, db: Session = Depends(get_db)) -> dict:
    room = db.scalar(select(Room).where(Room.code == room_code))
    if room is None:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Không thấy phòng.", "details": {}})
    get_adapters().lock.set_network_online(room.smart_lock_device_id, body.online)
    return {"room_code": room_code, "online": body.online}


@router.post("/rooms/{room_code}/readiness")
def set_room_readiness(room_code: str, body: RoomStateIn, db: Session = Depends(get_db)) -> dict:
    room = db.scalar(select(Room).where(Room.code == room_code))
    if room is None:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Không thấy phòng.", "details": {}})
    room.readiness_status = body.readiness_status
    db.flush()
    if body.readiness_status == "READY":
        JobSchedulerService().run_due_jobs(db, now=get_adapters().clock.now())
    db.commit()
    return {"room_code": room_code, "readiness_status": room.readiness_status}


@router.post("/locks/{room_code}/try-unlock")
def try_unlock_room(room_code: str, body: TryUnlockIn, db: Session = Depends(get_db)) -> dict:
    room = db.scalar(select(Room).where(Room.code == room_code))
    if room is None:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Không thấy phòng.", "details": {}})

    adapters = get_adapters()
    now = adapters.clock.now()
    opened, outcome = adapters.lock.try_unlock_rtc(room.smart_lock_device_id, body.pin, now)

    if not opened:
        from app.services.housekeeping_service import HousekeepingService

        staff_opened, staff_outcome = HousekeepingService.verify_staff_cleaning_pin_access(room, body.pin)
        if staff_outcome != "DENIED_WRONG_PIN":
            return {
                "opened": staff_opened,
                "outcome": staff_outcome,
                "server_event": {"triggered_first_checkin": False},
            }

    evt_res = AccessCodeService().handle_unlock_event(
        db,
        provider_event_id=f"LOCK-EVT-{uuid.uuid4().hex[:10]}",
        device_id=room.smart_lock_device_id,
        pin=body.pin,
        occurred_at=now,
    )
    db.commit()
    return {"opened": opened, "lock_outcome": outcome, "server_event": evt_res, "now": now.isoformat()}
