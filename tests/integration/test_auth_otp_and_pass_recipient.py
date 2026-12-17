# -*- coding: utf-8 -*-
"""Kiểm thử Regex đăng ký, kiểm tra email tồn tại, OTP SĐT và kênh nhận mã cửa tách biệt hồ sơ khách."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.models import BookingPassRecipient, Room, User
from app.db.session import db_session_scope


def test_register_regex_email_exists_and_phone_otp(client: TestClient) -> None:
    # 1. Sai regex họ tên / email / SĐT bị từ chối
    bad_name = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Nguyen123@@@",
            "phone": "0911222333",
            "email_or_phone": "0911222333",
            "password": "Passphrase123",
        },
    )
    assert bad_name.status_code == 400

    bad_contact = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Nguyễn Văn Test",
            "phone": "",
            "email_or_phone": "khong-phai-email",
            "password": "Passphrase123",
        },
    )
    assert bad_contact.status_code == 400

    # 2. Đăng ký bằng Email (không bắt nhập SĐT nhận pass) và kiểm tra email tồn tại
    ok_email = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Trần Thị Minh",
            "phone": "",
            "email_or_phone": "minh.tran@example.com",
            "password": "Passphrase123",
        },
    )
    assert ok_email.status_code == 201
    assert ok_email.json()["user"]["phone"] == ""

    chk = client.get("/api/v1/auth/check-availability?identifier=minh.tran@example.com")
    assert chk.status_code == 200
    assert chk.json()["valid"] is True
    assert chk.json()["kind"] == "email"
    assert chk.json()["exists"] is True

    # 3. Đăng ký bằng SĐT với require_phone_otp=True: chưa OTP bị từ chối
    no_otp = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Lê Quốc Bảo",
            "phone": "0988777666",
            "email_or_phone": "0988777666",
            "password": "Passphrase123",
            "require_phone_otp": True,
        },
    )
    assert no_otp.status_code == 400
    assert no_otp.json()["detail"]["error_code"] == "OTP_REQUIRED"

    # Gửi OTP -> Xác thực OTP -> Đăng ký thành công
    send_resp = client.post("/api/v1/auth/otp/send", json={"target": "0988777666"})
    assert send_resp.status_code == 200
    otp_code = send_resp.json()["demo_otp"]

    ver_resp = client.post("/api/v1/auth/otp/verify", json={"target": "0988777666", "otp_code": otp_code})
    assert ver_resp.status_code == 200
    assert ver_resp.json()["verified"] is True

    ok_phone = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Lê Quốc Bảo",
            "phone": "0988777666",
            "email_or_phone": "0988777666",
            "password": "Passphrase123",
            "require_phone_otp": True,
        },
    )
    assert ok_phone.status_code == 201


def test_booking_pass_recipient_otp_does_not_overwrite_user_profile(client: TestClient) -> None:
    # Đăng ký bằng email (đặt giúp người thân)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Phạm Đặt Hộ",
            "phone": "",
            "email_or_phone": "datho@example.com",
            "password": "Passphrase123",
        },
    )
    assert reg.status_code == 201

    with db_session_scope() as db:
        room = db.query(Room).filter(Room.code == "P102").one()
        room_id = str(room.id)

    draft = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-18",
            "check_in_time": "10:00",
            "guest_full_name": "Phạm Đặt Hộ",
            "guest_phone": "0900000001",
            "rules_accepted": True,
        },
    )
    assert draft.status_code == 201
    booking_code = draft.json()["booking_code"]

    # Gửi OTP nhận mã cửa qua Zalo cho SĐT người thân
    send_pass = client.post(
        f"/api/v1/bookings/{booking_code}/pass-recipient/otp/send",
        json={"channel": "ZALO", "recipient": "0977666555"},
    )
    assert send_pass.status_code == 200
    otp = send_pass.json()["demo_otp"]

    ver_pass = client.post(
        f"/api/v1/bookings/{booking_code}/pass-recipient/otp/verify",
        json={"channel": "ZALO", "recipient": "0977666555", "otp_code": otp},
    )
    assert ver_pass.status_code == 200
    assert ver_pass.json()["verified"] is True

    # Kiểm tra BookingPassRecipient đã lưu, còn User.phone / email_or_phone KHÔNG bị ghi đè
    with db_session_scope() as db:
        u = db.query(User).filter(User.email_or_phone == "datho@example.com").one()
        assert u.phone == ""
        pr = db.query(BookingPassRecipient).one()
        assert pr.delivery_channel == "ZALO"
        assert pr.recipient_contact == "0977666555"
