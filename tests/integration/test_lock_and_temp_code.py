# -*- coding: utf-8 -*-
"""T022: Kiểm thử mốc nghiệm thu 11:45 -> 12:00 -> 12:03, đặt sát giờ, phòng chưa READY & khóa /sandbox ở Prod."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def _book_with_50_deposit(client: TestClient, check_in_time: str = "12:00") -> str:
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(f"/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time={check_in_time}").json()["rooms"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rooms[0]["room_id"],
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
    res = client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()
    assert res["status"] == "DEPOSIT_CONFIRMED"
    return bcode


def test_milestones_1145_1200_1203_and_single_remaining_request(client: TestClient) -> None:
    bcode = _book_with_50_deposit(client, "12:00")

    # 1. Mốc 11:45 -> Gửi mã 6 số dù chưa trả 50% còn lại; chưa mở được cửa & chưa phát sinh 50% còn lại
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T11:45:00+07:00"})
    v_1145 = client.get(f"/api/v1/bookings/{bcode}").json()
    pin = v_1145["checkin_pin"]
    assert pin is not None and len(pin) == 6 and pin.isdigit()
    assert v_1145["show_pay_remaining_button"] is False
    assert v_1145["remaining_payment_status"] == "NOT_REQUESTED"

    r_early = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()
    assert r_early["opened"] is False

    # 2. Mốc 12:00 (phòng READY) -> ACTIVATED (mở được), nhưng chưa mở cửa thì CHƯA check-in & CHƯA thu 50%
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:00:00+07:00"})
    v_1200 = client.get(f"/api/v1/bookings/{bcode}").json()
    assert v_1200["lock_sync_status"] == "ACTIVATED"
    assert v_1200["show_pay_remaining_button"] is False

    # Nhập sai mã lúc 12:01 -> không tính check-in
    r_wrong = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": "000000"}).json()
    assert r_wrong["opened"] is False
    assert client.get(f"/api/v1/bookings/{bcode}").json()["checked_in_at"] is None

    # 3. Mốc 12:03 -> Mở cửa lần đầu bằng đúng mã -> ghi nhận CHECKED_IN + bật nút Thanh toán 50% còn lại
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:03:00+07:00"})
    r_ok1 = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()
    assert r_ok1["opened"] is True
    assert r_ok1["server_event"]["first_checkin"] == "True"

    v_1203 = client.get(f"/api/v1/bookings/{bcode}").json()
    assert v_1203["checked_in_at"] is not None
    assert v_1203["remaining_payment_status_vi"] == "Chờ thanh toán"
    assert v_1203["show_pay_remaining_button"] is True

    # Mở cửa lần 2 lúc 13:00 khi CHƯA trả 50% -> vẫn mở bình thường và không tạo lặp yêu cầu
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T13:00:00+07:00"})
    r_ok2 = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()
    assert r_ok2["opened"] is True
    assert r_ok2["server_event"]["first_checkin"] == "False"

    # Khóa mất mạng WiFi lúc 15:15 -> đồng hồ RTC nội bộ tự ngắt hiệu lực mã
    client.post("/api/v1/sandbox/locks/P101/network-state", json={"online": False})
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:15:00+07:00"})
    r_exp = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()
    assert r_exp["opened"] is False


def test_room_not_ready_at_checkin_holds_pin_and_alerts(client: TestClient) -> None:
    bcode = _book_with_50_deposit(client, "12:00")
    client.post("/api/v1/sandbox/rooms/P101/readiness", json={"readiness_status": "CLEANING_PENDING"})
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:00:00+07:00"})
    v = client.get(f"/api/v1/bookings/{bcode}").json()
    assert v["lock_sync_status"] == "SYNCED"
    assert v["room_not_ready_at_checkin"] is True


def test_sandbox_disabled_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/db")
    monkeypatch.setenv("CCCD_PROVIDER", "vnpt_ekyc")
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.setenv("SMARTLOCK_PROVIDER", "manual")
    monkeypatch.setenv("NOTIFICATION_PROVIDER", "zalo_zbs_vnpt_sms")
    monkeypatch.setenv("SEPAY_BANK_CODE", "MB")
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", "0123456789")
    monkeypatch.setenv("SEPAY_WEBHOOK_AUTH_MODE", "hmac_sha256")
    monkeypatch.setenv("SEPAY_WEBHOOK_HMAC_SECRET", "test-production-webhook-secret")
    monkeypatch.setenv("CCCD_ENCRYPTION_KEY_HEX", "abcdef0123456789" * 4)
    get_settings.cache_clear()
    prod_app = create_app()
    paths = {getattr(r, "path", "") for r in prod_app.routes}
    assert not any(p.startswith("/api/v1/sandbox") for p in paths)
    assert TestClient(prod_app).get("/api/v1/sandbox/state").status_code == 404
    get_settings.cache_clear()
