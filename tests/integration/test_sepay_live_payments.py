# -*- coding: utf-8 -*-
"""Kiểm thử adapter SePay thật ở lớp QR và webhook."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.adapters.mock.mock_clock import SimulatedClock
from app.adapters.registry import reset_adapters
from app.adapters.sepay_payment import SePayPaymentAdapter, build_sepay_vietqr_url
from app.config import VN_TZ, get_settings


def _configure_sepay(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.setenv("SEPAY_BANK_CODE", "MB")
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", "0123456789")
    monkeypatch.setenv("SEPAY_ACCOUNT_NAME", "NGUYEN VAN A")
    monkeypatch.setenv("SEPAY_WEBHOOK_AUTH_MODE", "hmac_sha256")
    monkeypatch.setenv("SEPAY_WEBHOOK_HMAC_SECRET", "test-sepay-hmac-secret")
    monkeypatch.setenv("SEPAY_WEBHOOK_API_KEY", "")
    get_settings.cache_clear()


def _setup_verified_booking(client: TestClient, phone: str) -> str:
    login = client.post(
        "/api/v1/auth/login",
        json={"email_or_phone": phone, "password": "Guest@Demo2026!"},
    )
    if login.status_code != 200:
        client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Khách SePay",
                "phone": phone,
                "email_or_phone": phone,
                "password": "Guest@Demo2026!",
            },
        )
    rooms = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00"
    ).json()["rooms"]
    draft = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rooms[0]["room_id"],
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "12:00",
            "guest_full_name": "Khách SePay",
            "guest_phone": phone,
            "rules_accepted": True,
        },
    ).json()
    booking_code = draft["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(
        f"/api/v1/bookings/{booking_code}/verify-age",
        content=jpeg,
        headers={
            "Content-Type": "image/jpeg",
            "X-Sandbox-Cccd-Scenario": "adult",
        },
    )
    return booking_code


def _setup_pending_deposit(client: TestClient, phone: str) -> tuple[str, str, int]:
    booking_code = _setup_verified_booking(client, phone)
    intent = client.post(f"/api/v1/bookings/{booking_code}/deposit-intents").json()
    return booking_code, intent["intent_code"], intent["expected_amount_vnd"]


def _sepay_signature(raw_body: bytes, timestamp: str, secret: str) -> str:
    signed = timestamp.encode("ascii") + b"." + raw_body
    return "sha256=" + hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()


def _sepay_headers(raw_body: bytes, timestamp: str | None = None) -> dict[str, str]:
    ts = timestamp or str(int(time.time()))
    return {
        "X-SePay-Timestamp": ts,
        "X-SePay-Signature": _sepay_signature(raw_body, ts, "test-sepay-hmac-secret"),
        "Content-Type": "application/json",
    }


def test_sepay_builds_dynamic_qr_with_server_amount_and_reference(monkeypatch) -> None:
    _configure_sepay(monkeypatch)
    url = build_sepay_vietqr_url(intent_code="INT-DEP-SH-TEST-ABC123", amount_vnd=200000)
    assert url is not None
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "vietqr.app"
    assert query["bank"] == ["MB"]
    assert query["acc"] == ["0123456789"]
    assert query["amount"] == ["200000"]
    assert query["des"] == ["INT-DEP-SH-TEST-ABC123"]
    assert query["template"] == ["compact"]


def test_sepay_authenticates_hmac_and_rejects_replay_or_bad_signature(monkeypatch) -> None:
    _configure_sepay(monkeypatch)
    adapter = SePayPaymentAdapter()
    body = b'{"id":123,"transferType":"in"}'
    timestamp = str(int(time.time()))

    adapter.verify_webhook_auth(_sepay_headers(body, timestamp), body)

    bad_signature = {
        "X-SePay-Timestamp": timestamp,
        "X-SePay-Signature": "sha256=" + "0" * 64,
    }
    try:
        adapter.verify_webhook_auth(bad_signature, body)
        raise AssertionError("Chữ ký sai phải bị từ chối")
    except ValueError as exc:
        assert str(exc) == "INVALID_WEBHOOK_SIGNATURE"

    stale_timestamp = str(int(time.time()) - 301)
    try:
        adapter.verify_webhook_auth(_sepay_headers(body, stale_timestamp), body)
        raise AssertionError("Webhook quá cũ phải bị từ chối")
    except ValueError as exc:
        assert str(exc) == "STALE_WEBHOOK_TIMESTAMP"


def test_sepay_selected_adapter_returns_customer_qr_for_deposit(client, monkeypatch) -> None:
    booking_code = _setup_verified_booking(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 1, tzinfo=VN_TZ))
    adapters.clock = test_clock

    response = client.post(f"/api/v1/bookings/{booking_code}/deposit-intents")
    data = response.json()

    assert response.status_code == 200
    assert data["vietqr_url"].startswith("https://vietqr.app/img?")
    assert data["checkout_url"] == data["vietqr_url"]
    assert data["bank_code"] == "MB"
    assert data["account_number"] == "0123456789"
    assert data["expected_amount_vnd"] == 200000
    assert data["intent_code"] in parse_qs(urlparse(data["vietqr_url"]).query)["des"][0]


def test_sepay_returns_qr_for_remaining_and_extension_fees(client, monkeypatch) -> None:
    booking_code, deposit_intent, _amount = _setup_pending_deposit(client, "0987654321")
    client.post(f"/api/v1/sandbox/payments/{deposit_intent}/simulate-webhook", json={"status": "SUCCEEDED"})
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:03:00+07:00"})
    booking = client.get(f"/api/v1/bookings/{booking_code}").json()
    pin = booking["checkin_pin"]
    assert pin is not None
    unlocked = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin})
    assert unlocked.json()["opened"] is True

    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 12, 3, tzinfo=VN_TZ))
    adapters.clock = test_clock

    remaining = client.post(f"/api/v1/bookings/{booking_code}/remaining-payment-intents")
    extension = client.post(
        f"/api/v1/bookings/{booking_code}/extensions/payment-intents",
        json={"extra_hours": 1},
    )

    assert remaining.status_code == 200
    assert remaining.json()["expected_purpose"] == "REMAINING_50"
    assert remaining.json()["vietqr_url"].startswith("https://vietqr.app/img?")
    assert remaining.json()["expected_amount_vnd"] == 200000
    assert extension.status_code == 200
    assert extension.json()["expected_purpose"] == "EXTENSION_FEE"
    assert extension.json()["vietqr_url"].startswith("https://vietqr.app/img?")
    assert extension.json()["expected_amount_vnd"] > 0


def test_sepay_returns_qr_for_overdue_debt_settlement(client, monkeypatch) -> None:
    booking_code, deposit_intent, _amount = _setup_pending_deposit(client, "0987654321")
    client.post(f"/api/v1/sandbox/payments/{deposit_intent}/simulate-webhook", json={"status": "SUCCEEDED"})
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:03:00+07:00"})
    booking = client.get(f"/api/v1/bookings/{booking_code}").json()
    pin = booking["checkin_pin"]
    assert pin is not None
    unlocked = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin})
    assert unlocked.json()["opened"] is True
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:00:00+07:00"})
    assert client.get(f"/api/v1/bookings/{booking_code}").json()["remaining_payment_status"] == "OVERDUE_DEBT"

    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 15, 0, tzinfo=VN_TZ))
    adapters.clock = test_clock
    response = client.post(f"/api/v1/bookings/{booking_code}/debt-settlement-intent")

    assert response.status_code == 200
    assert response.json()["expected_purpose"] == "REMAINING_50"
    assert response.json()["vietqr_url"].startswith("https://vietqr.app/img?")
    assert response.json()["expected_amount_vnd"] == 200000


def test_sepay_disables_simulated_payment_webhook(client, monkeypatch) -> None:
    _booking_code, intent_code, _amount = _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    reset_adapters()

    response = client.post(
        f"/api/v1/sandbox/payments/{intent_code}/simulate-webhook",
        json={"status": "SUCCEEDED"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Thanh toán mô phỏng đã bị tắt khi dùng SePay."


def test_sepay_webhook_confirms_deposit_and_is_idempotent(client, monkeypatch) -> None:
    _booking_code, intent_code, amount = _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 1, tzinfo=VN_TZ))
    adapters.clock = test_clock

    raw = json.dumps(
        {
            "id": 9288801,
            "gateway": "MBBank",
            "transactionDate": "2026-12-13 10:00:30",
            "accountNumber": "0123456789",
            "code": intent_code,
            "content": f"{intent_code} chuyen tien",
            "transferType": "in",
            "transferAmount": amount,
            "referenceCode": "MB-TRANSFER-9288801",
        },
        separators=(",", ":"),
    ).encode()
    headers = _sepay_headers(raw)

    first = client.post("/api/v1/webhooks/payments/sepay", content=raw, headers=headers)
    second = client.post("/api/v1/webhooks/payments/sepay", content=raw, headers=headers)

    assert first.status_code == 200
    assert first.json()["success"] is True
    assert first.json()["status"] == "DEPOSIT_CONFIRMED"
    assert second.status_code == 200
    assert second.json()["success"] is True
    assert second.json()["status"] == "DUPLICATE_IGNORED"


def test_sepay_webhook_rejects_invalid_signature_with_401(client, monkeypatch) -> None:
    _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 1, tzinfo=VN_TZ))
    adapters.clock = test_clock

    raw = b'{"id":9288802,"transferType":"in"}'
    response = client.post(
        "/api/v1/webhooks/payments/sepay",
        content=raw,
        headers={"X-SePay-Timestamp": str(int(time.time())), "X-SePay-Signature": "sha256=bad"},
    )
    assert response.status_code == 401
    assert response.json()["detail"]["error_code"] == "INVALID_WEBHOOK_SIGNATURE"


def test_sepay_ignores_transfer_to_another_bank_account(client, monkeypatch) -> None:
    _booking_code, intent_code, amount = _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 1, tzinfo=VN_TZ))
    adapters.clock = test_clock

    raw = json.dumps(
        {
            "id": 9288803,
            "accountNumber": "9999999999",
            "transactionDate": "2026-12-13 10:00:30",
            "code": intent_code,
            "content": intent_code,
            "transferType": "in",
            "transferAmount": amount,
        },
        separators=(",", ":"),
    ).encode()
    response = client.post(
        "/api/v1/webhooks/payments/sepay",
        content=raw,
        headers=_sepay_headers(raw),
    )

    assert response.status_code == 200
    assert response.json() == {"success": True, "status": "IGNORED"}


def test_sepay_amount_mismatch_is_accepted_for_reconciliation_not_booking(client, monkeypatch) -> None:
    _booking_code, intent_code, amount = _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 1, tzinfo=VN_TZ))
    adapters.clock = test_clock

    raw = json.dumps(
        {
            "id": 9288804,
            "accountNumber": "0123456789",
            "transactionDate": "2026-12-13 10:00:30",
            "code": intent_code,
            "content": intent_code,
            "transferType": "in",
            "transferAmount": amount - 1000,
        },
        separators=(",", ":"),
    ).encode()
    response = client.post(
        "/api/v1/webhooks/payments/sepay",
        content=raw,
        headers=_sepay_headers(raw),
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["status"] == "NEEDS_RECONCILIATION"
    assert response.json()["reason"] == "AMOUNT_MISMATCH"


def test_sepay_late_deposit_is_not_confirmed_after_hold_expired(client, monkeypatch) -> None:
    _booking_code, intent_code, amount = _setup_pending_deposit(client, "0987654321")
    _configure_sepay(monkeypatch)
    adapters = reset_adapters()
    test_clock = SimulatedClock()
    test_clock.set_time(datetime(2026, 12, 13, 10, 11, tzinfo=VN_TZ))
    adapters.clock = test_clock

    raw = json.dumps(
        {
            "id": 9288805,
            "accountNumber": "0123456789",
            "transactionDate": "2026-12-13 10:10:30",
            "code": intent_code,
            "content": intent_code,
            "transferType": "in",
            "transferAmount": amount,
        },
        separators=(",", ":"),
    ).encode()
    response = client.post(
        "/api/v1/webhooks/payments/sepay",
        content=raw,
        headers=_sepay_headers(raw),
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["status"] == "NEEDS_RECONCILIATION"
    assert response.json()["reason"] == "LATE_PAYMENT_AFTER_HOLD"
