# -*- coding: utf-8 -*-
"""API Webhook nhận kết quả thanh toán và sự kiện mở khóa thông minh."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.adapters.sepay_payment import SePayPaymentAdapter
from app.db.models import Booking
from app.db.session import get_db, run_in_immediate_tx
from app.services.access_code_service import AccessCodeService
from app.services.payment_service import PaymentService

router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"])


@router.post("/payments/{provider}")
async def handle_payment_webhook(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    raw_body = await request.body()
    adapters = get_adapters()
    try:
        if provider.lower() == "sepay":
            verified = SePayPaymentAdapter().parse_and_verify_webhook(db, request.headers, raw_body)
            if verified is None:
                return {"success": True, "status": "IGNORED"}
        else:
            verified = adapters.payment.verify_webhook(request.headers, raw_body)
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail={"error_code": "INVALID_WEBHOOK_SIGNATURE", "message_vi": "Chữ ký webhook không hợp lệ.", "details": {}},
        )

    now = adapters.clock.now()
    pay_svc = PaymentService()
    res = pay_svc.process_verified_webhook(db, webhook=verified, webhook_received_at=now)
    if res.get("status") == "DEPOSIT_CONFIRMED":
        booking = db.scalar(select(Booking).where(Booking.booking_code == verified.booking_code))
        if booking is not None:
            AccessCodeService().issue_and_sync_checkin_code(db, booking, now)
    db.commit()
    return res


@router.post("/locks/{provider}/unlock-events")
async def handle_lock_unlock_event(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    raw_body = await request.body()
    adapters = get_adapters()
    try:
        evt = adapters.lock.verify_unlock_webhook(request.headers, raw_body)
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail={"error_code": "INVALID_LOCK_SIGNATURE", "message_vi": "Chữ ký sự kiện khóa không hợp lệ.", "details": {}},
        )

    def _tx(tx_db: Session) -> dict:
        return AccessCodeService().handle_unlock_event(
            tx_db,
            provider_event_id=evt.provider_event_id,
            device_id=evt.device_id,
            pin=evt.pin,
            occurred_at=evt.occurred_at,
        )

    res = run_in_immediate_tx(db, _tx)
    return res
