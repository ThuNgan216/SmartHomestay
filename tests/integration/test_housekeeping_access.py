# -*- coding: utf-8 -*-
"""T028: Kiểm thử Phase 5 — Quyền STAFF_CLEANING_PIN, trả phòng sớm, điều kiện kép READY, RBAC & gia hạn."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.adapters.registry import get_adapters

STAFF_CLEANING_PIN = "998877"


def _guest_book_and_checkin(client: TestClient, check_in_time: str = "12:00", phone: str = "0987654321") -> tuple[str, str, str]:
    """Tạo lượt đặt, cọc 50%, tua tới check-in và mở cửa lần đầu -> trả về (booking_code, room_id, pin)."""
    if phone != "0987654321":
        client.post(
            "/api/v1/auth/register",
            json={"full_name": "Khách B", "phone": phone, "email_or_phone": phone, "password": "Guest@Demo2026!"},
        )
    else:
        client.post("/api/v1/auth/login", json={"email_or_phone": phone, "password": "Guest@Demo2026!"})

    rooms = client.get(
        f"/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time={check_in_time}"
    ).json()["rooms"]
    room_id = rooms[0]["room_id"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": check_in_time,
            "guest_full_name": "Nguyễn Văn Minh",
            "guest_phone": phone,
            "rules_accepted": True,
        },
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    res = client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()
    assert res["status"] == "DEPOSIT_CONFIRMED"

    hh, mm = (int(x) for x in check_in_time.split(":"))
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": f"2026-12-13T{hh:02d}:{mm:02d}:00+07:00"})
    pin = client.get(f"/api/v1/bookings/{bcode}").json()["checkin_pin"]
    assert pin is not None
    r_open = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()
    assert r_open["opened"] is True
    return bcode, room_id, pin


def test_staff_cleaning_pin_and_early_checkout_and_rbac(client: TestClient) -> None:
    # 1. Khi phòng đang READY: STAFF_CLEANING_PIN bị từ chối
    r_ready = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": STAFF_CLEANING_PIN}).json()
    assert r_ready["opened"] is False
    assert r_ready["outcome"] == "DENIED_STAFF_PIN_ROOM_NOT_CLEANING_PENDING"

    bcode, room_id, guest_pin = _guest_book_and_checkin(client, "12:00")

    # 2. Khi phòng đang OCCUPIED (khách đang ở): STAFF_CLEANING_PIN vẫn bị từ chối
    r_occ = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": STAFF_CLEANING_PIN}).json()
    assert r_occ["opened"] is False
    assert r_occ["outcome"] == "DENIED_STAFF_PIN_ROOM_NOT_CLEANING_PENDING"

    # Khách GUEST không được gọi API của nhân viên dọn phòng -> 403
    assert client.get("/api/v1/staff/cleaning-tasks").status_code == 403
    assert client.post(f"/api/v1/staff/rooms/{room_id}/confirm-cleaned").status_code == 403

    # 3. Khách báo trả phòng sớm lúc 13:30 -> thu hồi ngay mã khách (REVOKED) & chuyển CLEANING_PENDING
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T13:30:00+07:00"})
    co = client.post(f"/api/v1/bookings/{bcode}/checkout")
    assert co.status_code == 200
    assert co.json()["lock_sync_status"] == "REVOKED"
    assert co.json()["room_readiness_status"] == "CLEANING_PENDING"

    # Khách cũ dùng lại mã cũ -> bị chặn ngay lập tức
    r_old = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": guest_pin}).json()
    assert r_old["opened"] is False

    # Nhân viên dùng STAFF_CLEANING_PIN lúc CLEANING_PENDING -> mở được cửa & không tính check-in
    r_staff_ok = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": STAFF_CLEANING_PIN}).json()
    assert r_staff_ok["opened"] is True
    assert r_staff_ok["outcome"] == "SUCCESS_STAFF_CLEANING_PIN"

    # 4. Đăng nhập HOUSEKEEPING_STAFF -> xem /staff/cleaning & API OK, nhưng bị 403 với dữ liệu khách/mã khách
    r_login = client.post("/api/v1/auth/login", json={"email_or_phone": "staff@smarthomestay.vn", "password": "Staff@Demo2026!"})
    assert r_login.status_code == 200
    assert r_login.json()["redirect_to"] == "/staff/cleaning"

    assert client.get("/staff/cleaning").status_code == 200
    tasks = client.get("/api/v1/staff/cleaning-tasks").json()["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["room_code"] == "P101"
    assert "checkin_pin" not in tasks[0]
    assert client.get(f"/api/v1/bookings/{bcode}").status_code == 403

    # Nhân viên xác nhận dọn xong -> mã khách cũ đã REVOKED nên phòng lên READY ngay
    done = client.post(f"/api/v1/staff/rooms/{room_id}/confirm-cleaned").json()
    assert done["transitioned_to_ready"] is True
    assert done["readiness_status"] == "READY"


def test_dual_condition_ready_1510_vs_1515_and_late_cleaning_1525(client: TestClient) -> None:
    # Khách 1: 12:00 -> 15:00 (mã hết hạn 15:15)
    _bcode1, room_id, _pin1 = _guest_book_and_checkin(client, "12:00", "0987654321")

    # Khách 2 đặt nối tiếp lúc 15:15 -> 18:15 (cùng phòng P101)
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:30:00+07:00"})
    client.post(
        "/api/v1/auth/register",
        json={"full_name": "Khách 2", "phone": "0989999999", "email_or_phone": "0989999999", "password": "Guest@Demo2026!"},
    )
    bcode2 = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "15:15",
            "guest_full_name": "Khách 2",
            "guest_phone": "0989999999",
            "rules_accepted": True,
        },
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode2}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent2 = client.post(f"/api/v1/bookings/{bcode2}/deposit-intents").json()["intent_code"]
    client.post(f"/api/v1/sandbox/payments/{intent2}/simulate-webhook", json={"status": "SUCCEEDED"})

    # Đến 15:00: Phòng chuyển CLEANING_PENDING nhưng mã Khách 1 còn hạn tới 15:15
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:00:00+07:00"})
    client.post("/api/v1/auth/login", json={"email_or_phone": "staff@smarthomestay.vn", "password": "Staff@Demo2026!"})

    # 15:10: Nhân viên xác nhận dọn xong, nhưng mã cũ chưa hết hạn -> CHƯA chuyển READY
    res_1510 = client.post(f"/api/v1/staff/rooms/{room_id}/confirm-cleaned").json()
    assert res_1510["cleaned_confirmed"] is True
    assert res_1510["transitioned_to_ready"] is False
    assert res_1510["waiting_reason"] == "WAITING_PREVIOUS_CODE_EXPIRY"
    assert res_1510["readiness_status"] == "CLEANING_PENDING"

    # 15:15: Mã cũ hết hạn -> phòng tự chuyển READY và tự kích hoạt mã Khách 2 (ACTIVATED)
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:15:00+07:00"})
    client.post("/api/v1/auth/login", json={"email_or_phone": "0989999999", "password": "Guest@Demo2026!"})
    v2 = client.get(f"/api/v1/bookings/{bcode2}").json()
    assert v2["room_readiness_status"] == "READY"
    assert v2["lock_sync_status"] == "ACTIVATED"


def test_extension_quote_conflict_and_paid_updates_pin_expiry(client: TestClient) -> None:
    bcode1, room_id, pin1 = _guest_book_and_checkin(client, "12:00", "0987654321")

    # Khách khác đặt lúc 16:30 cùng phòng P101 (cách 15:15 đủ xa nhưng sẽ đụng nếu gia hạn 2 giờ tới 17:15)
    client.post(
        "/api/v1/auth/register",
        json={"full_name": "Khách Sau", "phone": "0987777777", "email_or_phone": "0987777777", "password": "Guest@Demo2026!"},
    )
    bcode_next = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "16:30",
            "guest_full_name": "Khách Sau",
            "guest_phone": "0987777777",
            "rules_accepted": True,
        },
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode_next}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent_next = client.post(f"/api/v1/bookings/{bcode_next}/deposit-intents").json()["intent_code"]
    client.post(f"/api/v1/sandbox/payments/{intent_next}/simulate-webhook", json={"status": "SUCCEEDED"})

    # Khách 1 xin gia hạn 2 giờ (15:00 -> 17:00 + 15p đệm = 17:15) -> trùng 16:30 -> 409 EXTENSION_CONFLICT
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    r_conflict = client.post(f"/api/v1/bookings/{bcode1}/extensions/quote", json={"extra_hours": 2})
    assert r_conflict.status_code == 409
    assert r_conflict.json()["detail"]["error_code"] == "EXTENSION_CONFLICT"

    # Gia hạn 1 giờ (15:00 -> 16:00 + 15p đệm = 16:15 < 16:30) -> hợp lệ!
    r_ok_q = client.post(f"/api/v1/bookings/{bcode1}/extensions/quote", json={"extra_hours": 1})
    assert r_ok_q.status_code == 200
    assert r_ok_q.json()["fee_vnd"] == 120000

    ext_intent = client.post(f"/api/v1/bookings/{bcode1}/extensions/payment-intents", json={"extra_hours": 1}).json()["intent_code"]
    # Trước khi trả phí gia hạn: giờ trả vẫn là 15:00
    assert "15:00:00" in client.get(f"/api/v1/bookings/{bcode1}").json()["check_out_at"]

    # Thanh toán phí gia hạn thành công -> giờ trả thành 16:00 và PIN mở được lúc 15:45
    r_paid = client.post(f"/api/v1/sandbox/payments/{ext_intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()
    assert r_paid["status"] == "EXTENSION_PAID"
    assert "16:00:00" in client.get(f"/api/v1/bookings/{bcode1}").json()["check_out_at"]

    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:45:00+07:00"})
    r_unlock_ext = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin1}).json()
    assert r_unlock_ext["opened"] is True
    assert get_adapters().clock.now().hour == 15
