# -*- coding: utf-8 -*-
"""Kiểm thử tính giờ đặt sớm nhất (checkout + 15p đệm vs dọn trễ) và các route giao diện mới."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.adapters.registry import get_adapters
from app.config import VN_TZ
from app.db.models import Booking, Room, RoomScheduleSlot, User
from app.db.session import db_session_scope
from app.services.availability_service import AvailabilityService


def test_availability_earliest_time_buffer_and_cleaning_delay(client: TestClient) -> None:
    with db_session_scope() as db:
        adapters = get_adapters()
        adapters.clock.set_time(datetime(2026, 12, 14, 12, 0, tzinfo=VN_TZ))

        p102 = db.query(Room).filter(Room.code == "P102").one()
        p201 = db.query(Room).filter(Room.code == "P201").one()
        guest = db.query(User).filter(User.role == "GUEST").first()
        assert guest is not None

        # P102 có khách đến 15:00 + 15p đệm = 15:15
        bk = Booking(
            booking_code="SH-TEST-102",
            room_id=p102.id,
            guest_user_id=guest.id,
            guest_full_name=guest.full_name,
            guest_phone=guest.phone or "0987654321",
            package_code="HOURLY_3H",
            check_in_at=datetime(2026, 12, 14, 12, 0, tzinfo=VN_TZ),
            check_out_at=datetime(2026, 12, 14, 15, 0, tzinfo=VN_TZ),
            buffer_end_at=datetime(2026, 12, 14, 15, 15, tzinfo=VN_TZ),
            quoted_total_vnd=360000,
            deposit_required_vnd=180000,
            paid_amount_vnd=180000,
            age_check_status="VERIFIED_ADULT",
            deposit_status="PAID",
            remaining_payment_status="AWAITING_PAYMENT",
            lifecycle_status="CHECKED_IN",
            lock_sync_status="ACTIVATED",
            created_at=datetime(2026, 12, 14, 11, 30, tzinfo=VN_TZ),
        )
        db.add(bk)
        db.flush()
        db.add(
            RoomScheduleSlot(
                room_id=p102.id,
                slot_type="BOOKING_CONFIRMED",
                booking_id=bk.id,
                occupied_start_at=bk.check_in_at,
                occupied_end_at=bk.buffer_end_at,
                is_active=True,
            )
        )

        # P201 đang dọn đến 12:25 (now + 25p)
        p201.readiness_status = "CLEANING_PENDING"
        db.flush()

        svc = AvailabilityService()
        quotes_1200 = {
            q.room_code: q
            for q in svc.get_rooms_availability(
                db,
                package_code="HOURLY_3H",
                check_in_date=datetime(2026, 12, 14, 12, 0, tzinfo=VN_TZ).date(),
                check_in_time=datetime(2026, 12, 14, 12, 0, tzinfo=VN_TZ).time(),
            )
        }
        assert quotes_1200["P101"].is_available is True
        assert quotes_1200["P101"].availability_label_vi == "Sẵn sàng"

        assert quotes_1200["P102"].is_available is False
        assert quotes_1200["P102"].earliest_available_at == datetime(2026, 12, 14, 15, 15, tzinfo=VN_TZ)
        assert "15:00" in quotes_1200["P102"].availability_label_vi
        assert "15:15" in quotes_1200["P102"].availability_label_vi

        assert quotes_1200["P201"].is_available is False
        assert quotes_1200["P201"].earliest_available_at == datetime(2026, 12, 14, 12, 25, tzinfo=VN_TZ)
        assert "Đang dọn đến 12:25" in quotes_1200["P201"].availability_label_vi

        # Đổi giờ sang 15:15 -> P102 mở khóa
        quotes_1515 = {
            q.room_code: q
            for q in svc.get_rooms_availability(
                db,
                package_code="HOURLY_3H",
                check_in_date=datetime(2026, 12, 14, 15, 15, tzinfo=VN_TZ).date(),
                check_in_time=(datetime(2026, 12, 14, 15, 15, tzinfo=VN_TZ) + timedelta(0)).time(),
            )
        }
        assert quotes_1515["P102"].is_available is True
        assert quotes_1515["P201"].is_available is True


def test_web_routes_sync_and_no_fake_status_bar(client: TestClient) -> None:
    # 1. Mở lần đầu chưa chọn lịch: chưa có Sẵn sàng, hiện lời nhắc, thứ tự 1 -> 2 -> 3 và nút bị khóa
    init_resp = client.get("/")
    assert init_resp.status_code == 200
    assert "Vui lòng chọn lịch để xem phòng trống" in init_resp.text
    assert "Chưa chọn lịch" in init_resp.text
    assert "Chờ chọn lịch" in init_resp.text
    assert "Chọn P101 →" not in init_resp.text
    assert "5G • 100%" not in init_resp.text
    p1 = init_resp.text.index("1. Ngày nhận phòng")
    p2 = init_resp.text.index("2. Gói lưu trú")
    p3 = init_resp.text.index("3. Giờ nhận phòng")
    assert p1 < p2 < p3

    # 2. Tải danh sách giờ nhận phòng khả dụng theo ngày & gói (đủ khung giờ tròn ban ngày và tối)
    slots_resp = client.get("/api/v1/public/rooms/checkin-slots?check_in_date=2026-12-16&package_code=HOURLY_6H")
    assert slots_resp.status_code == 200
    slots_data = slots_resp.json()
    assert any(s["time"] == "16:00" for s in slots_data["slots"])

    next_day_slots = client.get("/api/v1/public/rooms/checkin-slots?check_in_date=2026-12-17&package_code=HOURLY_6H")
    assert next_day_slots.status_code == 200
    next_times = {s["time"] for s in next_day_slots.json()["slots"]}
    assert {"06:00", "08:00", "12:00", "17:00"}.issubset(next_times)

    # 2b. Gói Nhiều ngày (MULTI_DAY) tính tổng tiền theo số đêm (17/12 -> 19/12 = 2 đêm)
    multi_resp = client.get("/?package_code=MULTI_DAY&check_in_date=2026-12-17&check_out_date=2026-12-19")
    assert multi_resp.status_code == 200
    assert "1.600.000đ" in multi_resp.text
    assert "3. Ngày trả phòng" in multi_resp.text

    # 3. Sau khi chọn đủ ngày, gói và giờ mới hiện trạng thái phòng và giá
    resp = client.get("/?package_code=HOURLY_3H&check_in_date=2026-12-14&check_in_time=12:00")
    assert resp.status_code == 200
    assert "480.000đ" in resp.text
    assert "Chọn P101 →" in resp.text
    assert "5G • 100%" not in resp.text
    assert "NO_SHOW" not in resp.text

    # 4. Kiểm tra trang chi tiết phòng dùng tiếng Việt tự nhiên, không lộ NO_SHOW / Nội quy v1 / UTC+7
    with db_session_scope() as db:
        p101 = db.query(Room).filter(Room.code == "P101").one()
        p101_id = str(p101.id)
    detail_resp = client.get(f"/rooms/{p101_id}?package_code=HOURLY_3H&check_in_date=2026-12-14&check_in_time=12:00")
    assert detail_resp.status_code == 200
    assert "Nội quy và chính sách hủy phòng" in detail_resp.text
    assert "Tôi đã đọc và đồng ý với nội quy homestay và chính sách hủy phòng" in detail_resp.text
    assert "Hủy trước giờ nhận phòng từ 24 giờ trở lên: hoàn 100% tiền cọc." in detail_resp.text
    assert "Hủy trước giờ nhận phòng từ 12 đến dưới 24 giờ: hoàn 50% tiền cọc." in detail_resp.text
    assert "Hủy trước giờ nhận phòng dưới 12 giờ hoặc không đến nhận phòng: không hoàn tiền cọc." in detail_resp.text
    assert "NO_SHOW" not in detail_resp.text
    assert "Nội quy v1" not in detail_resp.text
    assert "UTC+7" not in detail_resp.text

    # Đăng nhập khách rồi truy cập /account và /my-bookings
    login = client.post(
        "/api/v1/auth/login",
        json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!", "return_booking_context": None},
    )
    assert login.status_code == 200

    acc = client.get("/account")
    assert acc.status_code == 200
    assert "Thông tin tài khoản" in acc.text

    my_bks = client.get("/my-bookings")
    assert my_bks.status_code == 200
    assert "Đặt phòng của tôi" in my_bks.text
