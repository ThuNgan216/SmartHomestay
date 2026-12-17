# -*- coding: utf-8 -*-
"""Kiểm thử tích hợp SePay VietQR & Webhook API Key (xác thực, đối chiếu mã, lũy đẳng)."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.mock.mock_clock import SimulatedClock
from app.adapters.registry import reset_adapters
from app.config import VN_TZ, get_settings
from app.db.models import Room
from app.db.session import db_session_scope


def test_sepay_vietqr_and_webhook_deposit_idempotent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SEPAY_BANK_CODE", "MB")
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", "0901234567")
    monkeypatch.setenv("SEPAY_ACCOUNT_NAME", "LE CHU CO SO")
    monkeypatch.setenv("SEPAY_WEBHOOK_API_KEY", "sepay-secret-key-test")
    get_settings.cache_clear()

    try:
        client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Khach SePay",
                "phone": "0912345670",
                "email_or_phone": "0912345670",
                "password": "Password@1234",
            },
        )
        with db_session_scope() as db:
            room = db.query(Room).filter(Room.code == "P102").one()
            room_id = str(room.id)

        draft = client.post(
            "/api/v1/bookings/drafts",
            json={
                "room_id": room_id,
                "package_code": "HOURLY_3H",
                "check_in_date": "2026-12-22",
                "check_in_time": "10:00",
                "guest_full_name": "Khach SePay",
                "guest_phone": "0912345670",
                "rules_accepted": True,
            },
        )
        assert draft.status_code == 201
        bcode = draft.json()["booking_code"]

        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
        v_res = client.post(
            f"/api/v1/bookings/{bcode}/verify-age",
            content=jpeg,
            headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"},
        )
        assert v_res.status_code == 200

        # Chuyển bộ điều hợp sang SePay sau bước xác minh tuổi bằng OCR giả lập.
        monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
        monkeypatch.setenv("SEPAY_WEBHOOK_AUTH_MODE", "api_key")
        get_settings.cache_clear()
        adapters = reset_adapters()
        test_clock = SimulatedClock()
        test_clock.set_time(datetime(2026, 12, 22, 9, 45, tzinfo=VN_TZ))
        adapters.clock = test_clock

        dep = client.post(f"/api/v1/bookings/{bcode}/deposit-intents")
        assert dep.status_code == 200
        dep_data = dep.json()
        intent_code = dep_data["intent_code"]
        amount = dep_data["expected_amount_vnd"]
        assert dep_data["vietqr_url"].startswith("https://vietqr.app/img?")
        assert dep_data["bank_code"] == "MB"

        # 1. Sai API Key -> 401
        bad = client.post(
            "/api/v1/webhooks/payments/sepay",
            json={"id": 999001, "transferType": "in", "transferAmount": amount, "content": intent_code},
            headers={"Authorization": "Apikey wrong-key"},
        )
        assert bad.status_code == 401

        # 2. Đúng API Key, nội dung CK ngân hàng xóa dấu '-' -> xác nhận cọc & cấp mã cửa
        compact_content = f"NGUYEN VAN A CK {intent_code.replace('-', '')}"
        payload = {
            "id": 999002,
            "gateway": "MBBank",
            "transactionDate": "2026-12-22 09:45:00",
            "accountNumber": "0901234567",
            "transferType": "in",
            "transferAmount": amount,
            "content": compact_content,
        }
        ok = client.post(
            "/api/v1/webhooks/payments/sepay",
            json=payload,
            headers={"Authorization": "Apikey sepay-secret-key-test"},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "DEPOSIT_CONFIRMED"

        # 3. Giao dịch trùng ID gửi lại -> lũy đẳng
        dup = client.post(
            "/api/v1/webhooks/payments/sepay",
            json=payload,
            headers={"Authorization": "Apikey sepay-secret-key-test"},
        )
        assert dup.status_code == 200
        assert dup.json()["status"] == "DUPLICATE_IGNORED"

        detail = client.get(f"/api/v1/bookings/{bcode}").json()
        assert detail["deposit_status"] == "PAID"
        assert detail["paid_amount_vnd"] == amount
    finally:
        get_settings.cache_clear()
