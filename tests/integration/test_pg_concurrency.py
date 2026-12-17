# -*- coding: utf-8 -*-
"""T013: Kiểm thử tranh chấp đặt trùng đồng thời trên PostgreSQL 16 (GiST) và SQLite demo (WAL + Trigger)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from app.config import VN_TZ
from app.db.models import Homestay, Room, RoomScheduleSlot, init_db_constraints


def _prepare_adult_booking(client: TestClient, phone: str, room_id: str) -> str:
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": f"Khách {phone}",
            "phone": phone,
            "email_or_phone": phone,
            "password": "Password@123",
        },
    )
    assert r_reg.status_code in (201, 409)
    if r_reg.status_code == 409:
        client.post("/api/v1/auth/login", json={"email_or_phone": phone, "password": "Password@123"})

    r_draft = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "12:00",
            "guest_full_name": f"Khách {phone}",
            "guest_phone": phone,
            "rules_accepted": True,
        },
    )
    assert r_draft.status_code == 201
    bcode = r_draft.json()["booking_code"]

    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    r_age = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=jpeg_bytes,
        headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"},
    )
    assert r_age.status_code == 200
    return bcode


def test_concurrent_booking_sqlite_demo(client: TestClient) -> None:
    """Kiểm thử trên SQLite demo (WAL + BEGIN IMMEDIATE + Trigger): chỉ 1 lượt giữ thành công."""
    rooms = client.get("/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00").json()["rooms"]
    p101_id = rooms[0]["room_id"]

    # Dùng 2 TestClient riêng biệt cho 2 khách khác nhau
    with TestClient(client.app) as c1, TestClient(client.app) as c2:
        b1 = _prepare_adult_booking(c1, "0911000001", p101_id)
        b2 = _prepare_adult_booking(c2, "0911000002", p101_id)

        def _hold(cli: TestClient, code: str) -> int:
            return cli.post(f"/api/v1/bookings/{code}/deposit-intents").status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_hold, c1, b1)
            f2 = pool.submit(_hold, c2, b2)
            statuses = sorted([f1.result(), f2.result()])

        assert statuses == [200, 409]


def test_concurrent_booking_postgresql_gist() -> None:
    """Kiểm thử bắt buộc trên PostgreSQL 16 (EXCLUDE USING gist); bỏ qua nếu máy chưa cấu hình TEST_POSTGRES_DSN."""
    dsn = os.getenv("TEST_POSTGRES_DSN", "").strip()
    if not dsn:
        pytest.skip("Chưa cấu hình TEST_POSTGRES_DSN để chạy kiểm thử PostgreSQL 16 thật.")

    engine = create_engine(dsn, future=True)
    init_db_constraints(engine)
    # Kiểm chứng ràng buộc EXCLUDE USING gist chặn trùng khoảng thời gian
    from sqlalchemy.orm import Session

    with Session(engine) as s:
        hs = Homestay(
            name="PG Test",
            support_phone="0901234567",
            cancellation_policy_json={},
            policy_text_vi="Test",
            updated_at=datetime.now(tz=VN_TZ),
        )
        s.add(hs)
        s.flush()
        room = Room(
            homestay_id=hs.id,
            code=f"PG-{datetime.now().timestamp()}",
            name="PG Room",
            max_guests=2,
            smart_lock_device_id="PG-LOCK",
            lock_capabilities_json={},
        )
        s.add(room)
        s.flush()
        t0 = datetime(2026, 12, 13, 12, 0, tzinfo=VN_TZ)
        t1 = datetime(2026, 12, 13, 15, 15, tzinfo=VN_TZ)
        s.add(RoomScheduleSlot(room_id=room.id, slot_type="BOOKING_HOLD", occupied_start_at=t0, occupied_end_at=t1))
        s.flush()
        s.add(RoomScheduleSlot(room_id=room.id, slot_type="BOOKING_HOLD", occupied_start_at=t0, occupied_end_at=t1))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()
