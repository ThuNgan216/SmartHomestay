# -*- coding: utf-8 -*-
"""T015: Kiểm thử hợp đồng Webhook thanh toán (HMAC sai, trùng TXN, lệch tiền, tiền về muộn)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.adapters.registry import get_adapters


def _setup_pending_deposit(client: TestClient, phone: str = "0987654321") -> tuple[str, str, int]:
    r_login = client.post("/api/v1/auth/login", json={"email_or_phone": phone, "password": "Guest@Demo2026!"})
    if r_login.status_code != 200:
        client.post(
            "/api/v1/auth/register",
            json={"full_name": "Khách Test", "phone": phone, "email_or_phone": phone, "password": "Guest@Demo2026!"},
        )
    rooms = client.get("/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00").json()["rooms"]
    d = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rooms[0]["room_id"],
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "12:00",
            "guest_full_name": "Khách Test",
            "guest_phone": phone,
            "rules_accepted": True,
        },
    ).json()
    bcode = d["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    dep = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()
    return bcode, dep["intent_code"], dep["expected_amount_vnd"]


def test_webhook_invalid_signature_and_idempotency_and_mismatch(client: TestClient) -> None:
    bcode, intent_code, amount = _setup_pending_deposit(client)
    adapters = get_adapters()
    now_iso = adapters.clock.now().isoformat()

    # 1. Sai chữ ký HMAC -> 401
    bad_raw = json.dumps({"provider_txn_id": "TXN-1", "intent_code": intent_code, "booking_code": bcode, "reported_purpose": "DEPOSIT_50", "amount_vnd": amount, "provider_paid_at": now_iso}).encode("utf-8")
    r_bad = client.post("/api/v1/webhooks/payments/mock", content=bad_raw, headers={"X-Mock-Signature": "wrong-sig"})
    assert r_bad.status_code == 401

    # 2. Lệch số tiền -> NEEDS_RECONCILIATION
    mismatch_raw = json.dumps({"provider_txn_id": "TXN-MISMATCH", "intent_code": intent_code, "booking_code": bcode, "reported_purpose": "DEPOSIT_50", "amount_vnd": amount - 50000, "provider_paid_at": now_iso}).encode("utf-8")
    r_mis = client.post("/api/v1/webhooks/payments/mock", content=mismatch_raw, headers={"X-Mock-Signature": adapters.payment.sign_payload(mismatch_raw)})
    assert r_mis.status_code == 200
    assert r_mis.json()["status"] == "NEEDS_RECONCILIATION"

    # 3. Hợp lệ + Gửi lặp 2 lần cùng TXN -> chỉ ghi nhận 1 lần
    ok_raw = json.dumps({"provider_txn_id": "TXN-OK-1", "intent_code": intent_code, "booking_code": bcode, "reported_purpose": "DEPOSIT_50", "amount_vnd": amount, "provider_paid_at": now_iso}).encode("utf-8")
    sig_ok = adapters.payment.sign_payload(ok_raw)
    r1 = client.post("/api/v1/webhooks/payments/mock", content=ok_raw, headers={"X-Mock-Signature": sig_ok})
    r2 = client.post("/api/v1/webhooks/payments/mock", content=ok_raw, headers={"X-Mock-Signature": sig_ok})
    assert r1.json()["status"] == "DEPOSIT_CONFIRMED"
    assert r2.json()["status"] == "DUPLICATE_IGNORED"


def test_late_webhook_when_room_taken_goes_to_reconciliation(client: TestClient) -> None:
    _bcode1, intent1, _amount1 = _setup_pending_deposit(client, "0987654321")
    paid_before_expiry = get_adapters().clock.now().isoformat()

    # Tua qua 11 phút -> hết hạn giữ phòng 10 phút
    client.post("/api/v1/sandbox/clock/advance", json={"minutes": 11})

    # Khách 2 đặt và cọc thành công vào đúng khung giờ đó
    _bcode2, intent2, _amount2 = _setup_pending_deposit(client, "0988888888")
    r_ok2 = client.post(f"/api/v1/sandbox/payments/{intent2}/simulate-webhook", json={"status": "SUCCEEDED"})
    assert r_ok2.json()["status"] == "DEPOSIT_CONFIRMED"

    # Webhook của Khách 1 về muộn sau khi phòng đã cấp cho Khách 2 -> NEEDS_RECONCILIATION
    r_late1 = client.post(
        f"/api/v1/sandbox/payments/{intent1}/simulate-webhook",
        json={"status": "SUCCEEDED", "provider_paid_at": paid_before_expiry},
    )
    assert r_late1.json()["status"] == "NEEDS_RECONCILIATION"
    assert r_late1.json()["reason"] == "HOLD_EXPIRED_ROOM_TAKEN"
