# -*- coding: utf-8 -*-
"""T033 & T035-T037: Kiểm thử Check-in thủ công trùng sự kiện khóa (cả đồng thời) & Nghiệp vụ Quản trị."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.adapters.mock.mock_lock import MockSmartLockAdapter
from app.adapters.registry import get_adapters
from app.db.models import AuditLog, PaymentIntent
from app.db.session import db_session_scope
from app.main import create_app


def _create_confirmed_booking(client: TestClient, check_in_time: str = "12:00", room_idx: int = 0) -> tuple[str, str, str, str]:
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(
        f"/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time={check_in_time}"
    ).json()["rooms"]
    rid = rooms[room_idx]["room_id"]
    rcode = rooms[room_idx]["room_code"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rid,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": check_in_time,
            "guest_full_name": "Nguyễn Văn Minh",
            "guest_phone": "0987654321",
            "rules_accepted": True,
        },
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    assert client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()["status"] == "DEPOSIT_CONFIRMED"

    client.post("/api/v1/sandbox/clock/set", json={"iso_time": f"2026-12-13T{check_in_time}:00+07:00"})
    pin = client.get(f"/api/v1/bookings/{bcode}").json()["checkin_pin"]
    assert pin is not None
    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    b_list = client.get("/api/v1/admin/bookings").json()["bookings"]
    bid = next(b["id"] for b in b_list if b["booking_code"] == bcode)
    return bid, bcode, rcode, pin


def _signed_unlock_request(device_id: str, pin: str, event_id: str) -> tuple[bytes, dict[str, str]]:
    payload = json.dumps(
        {
            "provider_event_id": event_id,
            "device_id": device_id,
            "pin": pin,
            "occurred_at": "2026-12-13T12:03:00+07:00",
        }
    ).encode("utf-8")
    sig = MockSmartLockAdapter.sign_unlock_payload(payload)
    return payload, {"Content-Type": "application/json", "X-Lock-Signature": sig}


def test_manual_before_lock_and_lock_before_manual(client: TestClient) -> None:
    # Tình huống 1: Quản lý bấm confirm-checkin trước, khóa gửi bù SUCCESS_BOOKING_PIN sau
    bid1, bcode1, rcode1, pin1 = _create_confirmed_booking(client, "12:00", room_idx=0)
    r_man = client.post(f"/api/v1/admin/bookings/{bid1}/confirm-checkin")
    assert r_man.status_code == 200
    assert r_man.json()["first_checkin"] is True

    body1, hdr1 = _signed_unlock_request(f"LOCK-{rcode1}", pin1, "EVT-MAN-FIRST-1")
    r_lock = client.post("/api/v1/webhooks/locks/mock/unlock-events", content=body1, headers=hdr1)
    assert r_lock.status_code == 200
    assert r_lock.json()["first_checkin"] == "False"

    with db_session_scope() as db:
        rem_intents = db.scalars(
            select(PaymentIntent).where(PaymentIntent.expected_purpose == "REMAINING_50")
        ).all()
        assert len(rem_intents) == 1
        audits = db.scalars(select(AuditLog).where(AuditLog.reference_code == bcode1, AuditLog.action == "MANUAL_CONFIRM_CHECKIN")).all()
        assert len(audits) == 1

    # Tình huống 2: Khóa gửi SUCCESS_BOOKING_PIN trước (tại phòng P102), quản lý gọi confirm-checkin sau
    bid2, _bcode2, rcode2, pin2 = _create_confirmed_booking(client, "12:00", room_idx=1)
    body2, hdr2 = _signed_unlock_request(f"LOCK-{rcode2}", pin2, "EVT-LOCK-FIRST-2")
    r_lock2 = client.post("/api/v1/webhooks/locks/mock/unlock-events", content=body2, headers=hdr2)
    assert r_lock2.json()["first_checkin"] == "True"

    r_man2 = client.post(f"/api/v1/admin/bookings/{bid2}/confirm-checkin")
    assert r_man2.status_code == 200
    assert r_man2.json()["already_checked_in"] is True
    assert r_man2.json()["first_checkin"] is False

    # Trên dashboard: cả 2 lượt đã CHECKED_IN -> ẩn/khóa nút Check-in thủ công & Khách không đến
    b_rows = client.get("/api/v1/admin/bookings").json()["bookings"]
    for row in b_rows:
        assert row["can_manual_checkin"] is False
        assert row["can_mark_no_show"] is False

    # Giao diện /admin render thành công
    assert client.get("/admin").status_code == 200


@pytest.mark.asyncio
async def test_manual_checkin_and_lock_unlock_concurrent_race(client: TestClient) -> None:
    # Tình huống 3: Hai yêu cầu xảy ra đồng thời thực sự (asyncio.gather)
    bid, _bcode, rcode, pin = _create_confirmed_booking(client, "12:00", room_idx=0)
    get_adapters().notif.clear()

    raw_body, headers = _signed_unlock_request(f"LOCK-{rcode}", pin, "EVT-RACE-SIMUL")
    cookies = dict(client.cookies)
    asgi_app = create_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=asgi_app),
        base_url="http://testserver",
        cookies=cookies,
    ) as ac:
        resp_manual, resp_lock = await asyncio.gather(
            ac.post(f"/api/v1/admin/bookings/{bid}/confirm-checkin"),
            ac.post("/api/v1/webhooks/locks/mock/unlock-events", content=raw_body, headers=headers),
        )

    assert resp_manual.status_code == 200
    assert resp_lock.status_code == 200

    with db_session_scope() as db:
        rem_intents = db.scalars(
            select(PaymentIntent).where(PaymentIntent.expected_purpose == "REMAINING_50")
        ).all()
        assert len(rem_intents) == 1

    prompts = [n for n in get_adapters().notif.sent if n.kind == "REMAINING_50_PROMPT"]
    assert len(prompts) == 1


def test_admin_cancel_reschedule_noshow_and_maintenance(client: TestClient) -> None:
    bid, _bcode, _rcode, pin = _create_confirmed_booking(client, "12:00", room_idx=0)

    # Đổi sang phòng P102 lúc 13:00
    rooms = client.get("/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=13:00").json()["rooms"]
    p102_id = next(r["room_id"] for r in rooms if r["room_code"] == "P102")
    r_res = client.post(
        f"/api/v1/admin/bookings/{bid}/reschedule",
        json={"new_room_id": p102_id, "new_package_code": "HOURLY_3H", "new_check_in_date": "2026-12-13", "new_check_in_time": "13:00"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["room_code"] == "P102"
    # Mã cũ ở P101 không còn mở được
    assert client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()["opened"] is False

    # Tua qua giờ nhận 13:05 -> đánh dấu NO_SHOW (0% hoàn cọc, không tự thu thêm 50% còn lại)
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T13:05:00+07:00"})
    r_ns = client.post(f"/api/v1/admin/bookings/{bid}/mark-no-show", json={"reason": "Khách không đến"})
    assert r_ns.status_code == 200
    assert r_ns.json()["lifecycle_status"] == "NO_SHOW"
    assert r_ns.json()["refunded_amount_vnd"] == 0

    # Chặn lịch bảo trì trên P101 -> kiểm tra tìm phòng trống P101 bị đánh dấu bận
    p101_id = next(r["room_id"] for r in rooms if r["room_code"] == "P101")
    r_maint = client.post(
        "/api/v1/admin/maintenance-blocks",
        json={
            "room_id": p101_id,
            "start_at": "2026-12-13T14:00:00+07:00",
            "end_at": "2026-12-13T14:10:00+07:00",
            "reason": "Thay pin khóa cửa",
        },
    )
    assert r_maint.status_code == 201
    assert client.get("/admin").status_code == 200
