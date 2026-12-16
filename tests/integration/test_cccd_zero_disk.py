# -*- coding: utf-8 -*-
"""T014: Kiểm thử luồng đọc ngày sinh CCCD thuần trên RAM (1-4 MB zero-disk, > 4 MB -> 413)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient


def _login_and_draft(client: TestClient) -> str:
    r = client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@123"})
    assert r.status_code == 200
    rooms = client.get("/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00").json()["rooms"]
    d = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rooms[0]["room_id"],
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "12:00",
            "guest_full_name": "Nguyễn Văn Minh",
            "guest_phone": "0987654321",
            "rules_accepted": True,
        },
    )
    assert d.status_code == 201
    return d.json()["booking_code"]


def test_cccd_ram_zero_disk_and_4mb_limit(client: TestClient) -> None:
    bcode = _login_and_draft(client)
    tmp_dir = Path(tempfile.gettempdir())
    before_files = set(tmp_dir.iterdir())

    # 1. Ảnh hợp lệ 2.5 MB (> 1 MB ngưỡng SpooledTemporaryFile, <= 4 MB giới hạn hệ thống)
    img_2_5mb = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + (b"\xaa" * (2_500_000))
    resp = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=img_2_5mb,
        headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"},
    )
    assert resp.status_code == 200
    assert resp.json()["age_check_status"] == "VERIFIED_ADULT"

    after_files = set(tmp_dir.iterdir())
    assert before_files == after_files, "Phát hiện tệp tạm bị ghi xuống đĩa!"

    # 2. Ảnh vượt quá 4 MB -> trả 413 PAYLOAD_TOO_LARGE
    img_over_4mb = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + (b"\xbb" * (4 * 1024 * 1024 + 100))
    resp_413 = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=img_over_4mb,
        headers={"Content-Type": "image/jpeg"},
    )
    assert resp_413.status_code == 413
    assert resp_413.json()["detail"]["error_code"] == "PAYLOAD_TOO_LARGE"


def test_cccd_blurry_and_underage(client: TestClient) -> None:
    bcode = _login_and_draft(client)
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64

    r_blur = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=jpeg,
        headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "blurry"},
    )
    assert r_blur.status_code == 422
    assert r_blur.json()["detail"]["error_code"] == "CCCD_UNREADABLE"

    r_under = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=jpeg,
        headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "underage"},
    )
    assert r_under.status_code == 403
    assert r_under.json()["detail"]["error_code"] == "GUEST_UNDERAGE"
