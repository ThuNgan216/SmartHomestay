# -*- coding: utf-8 -*-
"""T032: Kiểm thử phân quyền phía máy chủ (RBAC) cho 4 vai trò và đủ 4 quyền mã tạm."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.domain.permissions import (
    PERM_BOOKING_CONFIRM_CHECKIN,
    PERM_BOOKING_RECONCILE,
    PERM_SETTINGS_MANAGE,
    PERM_TEMP_CODE_APPROVE,
    PERM_TEMP_CODE_RESET,
    PERM_TEMP_CODE_REVOKE,
    PERM_TEMP_CODE_VIEW,
)


def test_rbac_role_boundaries_and_granular_manager_permissions(client: TestClient) -> None:
    # 1. GUEST A tạo 1 lượt đặt; GUEST B không xem/thao tác được và bị 403 với mọi staff/admin API
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00"
    ).json()["rooms"]
    rid = rooms[0]["room_id"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rid,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-13",
            "check_in_time": "12:00",
            "guest_full_name": "Khách A",
            "guest_phone": "0987654321",
            "rules_accepted": True,
        },
    ).json()["booking_code"]

    # GUEST B đăng ký và không xem được lượt đặt của GUEST A
    client.post(
        "/api/v1/auth/register",
        json={"full_name": "Khách B", "phone": "0986666666", "email_or_phone": "0986666666", "password": "Guest@Demo2026!"},
    )
    assert client.get(f"/api/v1/bookings/{bcode}").status_code in (403, 404)
    assert client.get("/api/v1/staff/cleaning-tasks").status_code == 403
    assert client.get("/api/v1/admin/bookings").status_code == 403
    assert client.get("/api/v1/admin/users").status_code == 403

    # 2. HOUSEKEEPING_STAFF bị 403 với mọi /api/v1/admin/* và /admin
    client.post("/api/v1/auth/login", json={"email_or_phone": "staff@smarthomestay.vn", "password": "Staff@Demo2026!"})
    assert client.get("/api/v1/admin/bookings").status_code == 403
    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.get("/admin").status_code == 403

    # 3. MANAGER bị 403 với /api/v1/admin/users* (độc quyền OWNER) và /admin/users
    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin").status_code == 200

    # 4. OWNER tạo tài khoản MANAGER mới có đủ quyền rồi thu hồi từng quyền để kiểm chứng 403
    client.post("/api/v1/auth/login", json={"email_or_phone": "owner@smarthomestay.vn", "password": "Owner@Demo2026!"})
    assert client.get("/admin/users").status_code == 200
    r_create = client.post(
        "/api/v1/admin/users",
        json={
            "email_or_phone": "mgr2@smarthomestay.vn",
            "full_name": "Quản Lý 2",
            "phone": "0905555555",
            "password": "Manager@Demo2026!",
            "role": "MANAGER",
        },
    )
    assert r_create.status_code == 201
    mgr2_id = r_create.json()["id"]

    # Thu hồi toàn bộ 7 quyền nhạy cảm -> kiểm tra từng endpoint đều bị chặn 403
    r_patch = client.patch(
        f"/api/v1/admin/users/{mgr2_id}/permissions",
        json={"permissions": ["audit:view"]},
    )
    assert r_patch.status_code == 200

    client.post("/api/v1/auth/login", json={"email_or_phone": "mgr2@smarthomestay.vn", "password": "Manager@Demo2026!"})
    fake_id = "00000000-0000-0000-0000-000000000001"

    # Đủ 4 quyền mã tạm
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/approve").status_code == 403
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/reveal-code").status_code == 403
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/reset-code").status_code == 403
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/complete").status_code == 403

    # 3 quyền vận hành/cấu hình quản lý
    assert client.post(f"/api/v1/admin/bookings/{fake_id}/confirm-checkin").status_code == 403
    assert client.get("/api/v1/admin/reconciliations").status_code == 403
    assert client.put(f"/api/v1/admin/rooms/{rid}", json={"name": "Test"}).status_code == 403

    # Cấp lại đúng 4 quyền mã tạm -> không còn bị 403 (vượt qua RBAC tới 404 không tìm thấy req_id giả)
    client.post("/api/v1/auth/login", json={"email_or_phone": "owner@smarthomestay.vn", "password": "Owner@Demo2026!"})
    client.patch(
        f"/api/v1/admin/users/{mgr2_id}/permissions",
        json={
            "permissions": [
                PERM_TEMP_CODE_APPROVE,
                PERM_TEMP_CODE_VIEW,
                PERM_TEMP_CODE_RESET,
                PERM_TEMP_CODE_REVOKE,
                PERM_BOOKING_CONFIRM_CHECKIN,
                PERM_BOOKING_RECONCILE,
                PERM_SETTINGS_MANAGE,
            ]
        },
    )
    client.post("/api/v1/auth/login", json={"email_or_phone": "mgr2@smarthomestay.vn", "password": "Manager@Demo2026!"})
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/approve").status_code == 404
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/reveal-code").status_code == 404
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/reset-code").status_code == 404
    assert client.post(f"/api/v1/admin/lost-items/{fake_id}/complete").status_code == 404
