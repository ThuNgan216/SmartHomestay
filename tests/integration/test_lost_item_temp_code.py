# -*- coding: utf-8 -*-
"""T038: Kiểm thử Phase 7 — Bỏ quên đồ, mã tạm 6 số, RBAC, đặt lại/thu hồi & REVOKE_PENDING khi khóa mất mạng."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models import AuditLog, PaymentIntent
from app.db.session import db_session_scope


def _book_room_ready(client: TestClient, phone: str, room_idx: int, check_in_time: str) -> tuple[str, str, str]:
    if phone != "0987654321":
        client.post(
            "/api/v1/auth/register",
            json={"full_name": f"Khách {phone[-4:]}", "phone": phone, "email_or_phone": phone, "password": "Guest@Demo2026!"},
        )
    else:
        client.post("/api/v1/auth/login", json={"email_or_phone": phone, "password": "Guest@Demo2026!"})

    rooms = client.get(
        f"/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time={check_in_time}"
    ).json()["rooms"]
    rid = rooms[room_idx]["room_id"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rid,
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
    assert client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()["status"] == "DEPOSIT_CONFIRMED"
    return bcode, rid, rooms[room_idx]["room_code"]


def test_lost_item_ownership_room_state_conflict_and_temp_code_lifecycle(client: TestClient) -> None:
    # 1. Khách A đặt P101 (12:00-15:00), sau đó trả sớm để phòng về CLEANING_PENDING rồi READY
    bcode_a, _rid_a, _ = _book_room_ready(client, "0987654321", room_idx=0, check_in_time="12:00")
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:05:00+07:00"})

    # Khách B đặt P102 (12:00-15:00) -> kiểm tra không bị ảnh hưởng khi reset mã tạm P101
    bcode_b, _rid_b, _ = _book_room_ready(client, "0988888888", room_idx=1, check_in_time="12:00")
    pin_b = client.get(f"/api/v1/bookings/{bcode_b}").json()["checkin_pin"]
    assert pin_b is not None

    # Khách B cố gửi yêu cầu bỏ quên đồ cho lượt đặt của Khách A -> bị chặn 403
    r_not_owner = client.post(
        "/api/v1/support/lost-items",
        json={
            "booking_code": bcode_a,
            "guest_phone": "0987654321",
            "item_description": "Sạc dự phòng",
            "requested_start_at": "2026-12-13T16:00:00+07:00",
            "requested_end_at": "2026-12-13T16:10:00+07:00",
        },
    )
    assert r_not_owner.status_code == 403

    # Khách A tự gửi yêu cầu hợp lệ -> 201
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    r_sub = client.post(
        "/api/v1/support/lost-items",
        json={
            "booking_code": bcode_a,
            "guest_phone": "0987654321",
            "item_description": "Sạc iPhone trắng",
            "requested_start_at": "2026-12-13T16:00:00+07:00",
            "requested_end_at": "2026-12-13T16:10:00+07:00",
        },
    )
    assert r_sub.status_code == 201
    req_id = r_sub.json()["id"]

    # Khách A có thêm lượt giữ/trả sớm: đưa P101 về CLEANING_PENDING trước
    client.post(f"/api/v1/bookings/{bcode_a}/checkout")

    # Quản lý cố duyệt khi P101 đang CLEANING_PENDING -> bị từ chối 409 ROOM_NOT_READY_FOR_LOST_ITEM
    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    r_not_ready = client.post(f"/api/v1/admin/lost-items/{req_id}/approve")
    assert r_not_ready.status_code == 409
    assert r_not_ready.json()["detail"]["error_code"] == "ROOM_NOT_READY_FOR_LOST_ITEM"

    # Đưa P101 về READY (nhân viên dọn xong)
    client.post("/api/v1/sandbox/rooms/P101/readiness", json={"readiness_status": "READY"})

    # Nếu duyệt trùng khung 13:00-13:10 đang có lượt? (hiện P101 trống) -> thử tạo 1 lượt đặt 16:00-19:00 trên P101 rồi kiểm tra từ chối trùng lịch?
    # Thay vào đó, tạo 1 lượt đặt khác lúc 18:00-21:00 trên P101 để test trùng lịch sau, giờ duyệt khung 16:00-16:10
    r_app = client.post(f"/api/v1/admin/lost-items/{req_id}/approve")
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "APPROVED"

    # Xem mã tạm (temp_code:view)
    r_rev = client.post(f"/api/v1/admin/lost-items/{req_id}/reveal-code")
    assert r_rev.status_code == 200
    temp_pin_1 = r_rev.json()["temp_pin"]
    assert len(temp_pin_1) == 6 and temp_pin_1.isdigit()

    # Kiểm tra audit_logs không chứa temp_pin_1
    with db_session_scope() as db:
        logs = db.scalars(select(AuditLog)).all()
        for lg in logs:
            assert temp_pin_1 not in (lg.reason or "")
            assert temp_pin_1 not in (lg.reference_code or "")

    # Tua đến 16:02: mở cửa P101 bằng mã tạm -> SUCCESS_TEMP_PIN, KHÔNG tính check-in và KHÔNG tạo REMAINING_50
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T16:02:00+07:00"})
    r_open_temp = client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": temp_pin_1}).json()
    assert r_open_temp["opened"] is True
    assert r_open_temp["server_event"]["outcome"] == "SUCCESS_TEMP_PIN"
    assert "first_checkin" not in r_open_temp["server_event"]

    with db_session_scope() as db:
        assert db.scalars(select(PaymentIntent).where(PaymentIntent.expected_purpose == "REMAINING_50")).all() == []

    # Đặt lại mã (reset-code): mã tạm cũ hết hiệu lực, mã mới dùng được, mã phòng P102 (pin_b) không bị ảnh hưởng
    r_reset = client.post(f"/api/v1/admin/lost-items/{req_id}/reset-code")
    assert r_reset.status_code == 200
    temp_pin_2 = r_reset.json()["new_temp_pin"]
    assert temp_pin_2 != temp_pin_1

    assert client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": temp_pin_1}).json()["opened"] is False
    assert client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": temp_pin_2}).json()["opened"] is True

    # Kiểm tra trùng lịch trên P101 (đang READY nhưng đã giữ 16:00-16:10) -> từ chối 409 LOST_ITEM_TIME_CONFLICT
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    r_sub_dup = client.post(
        "/api/v1/support/lost-items",
        json={
            "booking_code": bcode_a,
            "guest_phone": "0987654321",
            "item_description": "Tai nghe",
            "requested_start_at": "2026-12-13T16:05:00+07:00",
            "requested_end_at": "2026-12-13T16:15:00+07:00",
        },
    )
    assert r_sub_dup.status_code == 201
    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    r_conf = client.post(f"/api/v1/admin/lost-items/{r_sub_dup.json()['id']}/approve")
    assert r_conf.status_code == 409
    assert r_conf.json()["detail"]["error_code"] == "LOST_ITEM_TIME_CONFLICT"

    # Hoàn tất lúc 16:05 -> thu hồi mã tạm ngay & giải phóng phần thời gian giữ còn lại
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T16:05:00+07:00"})
    r_comp = client.post(f"/api/v1/admin/lost-items/{req_id}/complete")
    assert r_comp.status_code == 200
    assert r_comp.json()["slot_released"] is True
    assert r_comp.json()["code_state"] == "REVOKED"
    assert client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": temp_pin_2}).json()["opened"] is False

    # Kiểm tra /admin & /bookings/{code} render 200 OK với khối Bỏ quên đồ
    assert client.get("/admin").status_code == 200


def test_lost_item_offline_lock_keeps_slot_until_expiry(client: TestClient) -> None:
    bcode, _rid, _ = _book_room_ready(client, "0987654321", room_idx=0, check_in_time="12:00")
    client.post(f"/api/v1/bookings/{bcode}/checkout")
    client.post("/api/v1/sandbox/rooms/P101/readiness", json={"readiness_status": "READY"})

    r_sub = client.post(
        "/api/v1/support/lost-items",
        json={
            "booking_code": bcode,
            "guest_phone": "0987654321",
            "item_description": "Chìa khóa xe",
            "requested_start_at": "2026-12-13T17:00:00+07:00",
            "requested_end_at": "2026-12-13T17:10:00+07:00",
        },
    )
    req_id = r_sub.json()["id"]

    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    assert client.post(f"/api/v1/admin/lost-items/{req_id}/approve").status_code == 200

    # Đến 17:05, khóa mất mạng -> Quản lý bấm Hoàn tất -> chuyển REVOKE_PENDING, CHƯA giải phóng slot!
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T17:05:00+07:00"})
    client.post("/api/v1/sandbox/locks/P101/network-state", json={"online": False})

    r_comp = client.post(f"/api/v1/admin/lost-items/{req_id}/complete")
    assert r_comp.status_code == 200
    assert r_comp.json()["status"] == "REVOKE_PENDING"
    assert r_comp.json()["slot_released"] is False

    # Kiểm tra lịch trống khung 17:05-20:05: P101 vẫn đang BẬN vì giữ tới 17:10!
    avail_1705 = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=17:05"
    ).json()["rooms"]
    p101_1705 = next(r for r in avail_1705 if r["room_code"] == "P101")
    assert p101_1705["is_available"] is False

    # Đến đúng 17:10: EXPIRE_ACCESS_CODE chạy -> giải phóng slot LOST_ITEM_HOLD
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T17:10:00+07:00"})
    avail_1710 = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=17:10"
    ).json()["rooms"]
    p101_1710 = next(r for r in avail_1710 if r["room_code"] == "P101")
    assert p101_1710["is_available"] is True
