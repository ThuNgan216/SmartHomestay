# -*- coding: utf-8 -*-
"""CLI nạp dữ liệu mẫu (seed-demo) để chạy thử ngay luồng khách Hướng 2 Smart Homestay."""

from __future__ import annotations

import secrets
import sys
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import VN_TZ
from app.db.models import (
    Booking,
    BookingRuleSnapshot,
    Homestay,
    HouseRuleVersion,
    LostItemRequest,
    PaymentIntent,
    Room,
    RoomPackagePrice,
    RoomScheduleSlot,
    User,
    init_db_constraints,
)
from app.db.session import db_session_scope, get_engine
from app.domain.permissions import (
    DEFAULT_PERMISSIONS_BY_ROLE,
    ROLE_GUEST,
    ROLE_HOUSEKEEPING_STAFF,
    ROLE_MANAGER,
    ROLE_OWNER,
)
from app.services.auth_service import AuthService
from app.services.pin_crypto import hash_pin


def seed_demo_data(
    session: Session,
    *,
    include_samples: bool = True,
    include_demo_accounts: bool = True,
) -> dict[str, str]:
    if include_samples and not include_demo_accounts:
        raise ValueError("Dữ liệu mẫu đầy đủ cần có tài khoản demo.")
    now = datetime.now(tz=VN_TZ)
    existing = session.scalar(select(Homestay).limit(1))
    if existing is not None:
        return {"status": "ALREADY_SEEDED", "homestay_id": str(existing.id)}

    homestay_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    general_rule_id = uuid.uuid4()

    homestay = Homestay(
        id=homestay_id,
        name="Smart Homestay Quận 1 — Urban Crisp",
        support_phone="0901234567",
        cancellation_policy_json={
            "gte_24h_refund_pct": 100,
            "12h_to_24h_refund_pct": 50,
            "lt_12h_refund_pct": 0,
            "no_show_refund_pct": 0,
            "no_show_charge_remaining": False,
        },
        policy_text_vi=(
            "Chính sách hủy cọc (giờ Việt Nam UTC+7, tính trên tiền cọc đã thu): "
            "Từ 24 giờ trở lên hoàn 100% tiền cọc; Từ 12 giờ đến dưới 24 giờ hoàn 50% tiền cọc; "
            "Dưới 12 giờ hoặc Khách không đến (NO_SHOW) không hoàn tiền cọc."
        ),
        current_general_rule_version_id=general_rule_id,
        updated_at=now,
    )
    session.add(homestay)
    session.flush()

    user_map: dict[str, User] = {}
    if include_demo_accounts:
        # Chỉ bật các tài khoản mật khẩu mẫu trong môi trường demo cục bộ.
        demo_users = [
            ("owner@smarthomestay.vn", "Lê Chủ Cơ Sở", "0901234567", "Owner@Demo2026!", ROLE_OWNER, homestay_id, False),
            ("manager@smarthomestay.vn", "Trần Quản Lý", "0902345678", "Manager@Demo2026!", ROLE_MANAGER, homestay_id, False),
            ("staff@smarthomestay.vn", "Nguyễn Dọn Phòng", "0903456789", "Staff@Demo2026!", ROLE_HOUSEKEEPING_STAFF, homestay_id, False),
            ("0987654321", "Nguyễn Văn Minh", "0987654321", "Guest@Demo2026!", ROLE_GUEST, None, False),
            ("0977112233", "Lê Công Nợ", "0977112233", "Guest@Demo2026!", ROLE_GUEST, None, True),
        ]
        for idx, (login_id, full_name, phone, pwd, role, hs_id, is_debt_blocked) in enumerate(demo_users):
            user = User(
                id=owner_id if idx == 0 else uuid.uuid4(),
                homestay_id=hs_id,
                email_or_phone=login_id,
                full_name=full_name,
                phone=phone,
                password_hash=AuthService.hash_password(pwd),
                role=role,
                permissions_json=list(DEFAULT_PERMISSIONS_BY_ROLE[role]),
                debt_blocked=is_debt_blocked,
                is_active=True,
                created_at=now,
            )
            session.add(user)
            user_map[login_id] = user
    else:
        # Tài khoản bị vô hiệu hóa chỉ giữ khóa ngoại created_by_user_id cho nội quy.
        # Không cấp tài khoản quản trị với mật khẩu mẫu khi khởi tạo dịch vụ công khai.
        system_actor = User(
            id=owner_id,
            homestay_id=homestay_id,
            email_or_phone=f"system-{uuid.uuid4().hex}@invalid.local",
            full_name="Tài khoản hệ thống",
            phone="0000000000",
            password_hash=AuthService.hash_password(secrets.token_urlsafe(32)),
            role=ROLE_OWNER,
            permissions_json=[],
            is_active=False,
            created_at=now,
        )
        session.add(system_actor)
    session.flush()

    general_rule = HouseRuleVersion(
        id=general_rule_id,
        homestay_id=homestay_id,
        room_id=None,
        version_number=1,
        content_vi=(
            "1. Giữ yên tĩnh sau 22:00.\n"
            "2. Không hút thuốc lá, không chất kích thích trong phòng.\n"
            "3. Không mang thú cưng nếu chưa có thỏa thuận.\n"
            "4. Bồi thường theo giá trị thực tế nếu làm hư hỏng thiết bị khóa hoặc nội thất.\n"
            "5. Bỏ quên đồ vui lòng bấm Gọi quản lý (0901234567) hoặc gửi yêu cầu trên trang lượt đặt."
        ),
        created_by_user_id=owner_id,
        created_at=now,
    )
    session.add(general_rule)

    # 3 phòng mẫu P101, P102, P201 kèm 4 gói giá
    rooms_spec = [
        ("P101", "Phòng P101 — Studio Ban Công Rộng", "Phòng sáng thoáng, giường Queen, khóa thông minh 6 số.", 2, "LOCK-P101", 400000, 650000, 950000, 800000),
        ("P102", "Phòng P102 — Minimalist Cozy", "Phòng ấm cúng, phù hợp nghỉ ngắn 3–6 giờ hoặc qua đêm.", 2, "LOCK-P102", 360000, 580000, 850000, 720000),
        ("P201", "Phòng P201 — Deluxe Smart Suite", "Phòng rộng cho tối đa 3 khách, có sofa và bàn làm việc.", 3, "LOCK-P201", 480000, 780000, 1150000, 960000),
    ]
    room_map: dict[str, Room] = {}
    for code, name, desc, max_g, lock_id, p3, p6, p12, p_on in rooms_spec:
        room = Room(
            homestay_id=homestay_id,
            code=code,
            name=name,
            description=desc,
            max_guests=max_g,
            smart_lock_device_id=lock_id,
            lock_capabilities_json={"supports_remote_suspend_resume": True, "has_onboard_rtc_expiry": True},
            readiness_status="READY",
            extension_hourly_price_vnd=120000,
            staff_cleaning_pin_hash=hash_pin("998877"),
            is_published=True,
        )
        session.add(room)
        session.flush()
        room_map[code] = room

        for pkg_code, dur, price in [
            ("HOURLY_3H", 3, p3),
            ("HOURLY_6H", 6, p6),
            ("HOURLY_12H", 12, p12),
            ("OVERNIGHT", None, p_on),
        ]:
            session.add(
                RoomPackagePrice(
                    room_id=room.id,
                    package_code=pkg_code,
                    duration_hours=dur,
                    price_vnd=price,
                    updated_at=now,
                )
            )
    session.flush()

    if not include_samples:
        return {"status": "SEEDED", "homestay_id": str(homestay_id)}

    # Dữ liệu mẫu Phase 5-8 (không chiếm slot tương lai để không cản trở kiểm thử/demo đặt phòng mới):
    # 1. Lượt đã trả phòng + yêu cầu bỏ quên đồ #LR-018 (Phase 7)
    guest_ok = user_map["0987654321"]
    room_p201 = room_map["P201"]
    past_in = datetime(2026, 12, 10, 12, 0, tzinfo=VN_TZ)
    past_out = past_in + timedelta(hours=3)
    past_booking = Booking(
        booking_code="SH-261210-DEMO1",
        guest_user_id=guest_ok.id,
        room_id=room_p201.id,
        guest_full_name=guest_ok.full_name,
        guest_phone=guest_ok.phone,
        package_code="HOURLY_3H",
        check_in_at=past_in,
        check_out_at=past_out,
        buffer_end_at=past_out + timedelta(minutes=15),
        quoted_total_vnd=480000,
        deposit_required_vnd=240000,
        paid_amount_vnd=480000,
        lifecycle_status="CHECKED_OUT",
        age_check_status="VERIFIED_ADULT",
        deposit_status="PAID",
        remaining_payment_status="PAID",
        lock_sync_status="SYNCED",
        code_delivery_status="DELIVERED",
        cleaning_status="CLEANED",
        checked_in_at=past_in + timedelta(minutes=2),
        created_at=past_in - timedelta(hours=2),
    )
    session.add(past_booking)
    session.flush()
    session.add(
        BookingRuleSnapshot(
            booking_id=past_booking.id,
            general_rule_version_id=general_rule_id,
            combined_rules_text_vi=general_rule.content_vi,
            cancellation_policy_text_vi=homestay.policy_text_vi,
            cancellation_policy_snapshot_json=homestay.cancellation_policy_json,
            accepted_at=past_in - timedelta(hours=2),
        )
    )
    session.add(
        LostItemRequest(
            request_code="LR-018",
            booking_id=past_booking.id,
            room_id=room_p201.id,
            item_description="Sạc laptop MacBook và tai nghe để quên trên bàn làm việc",
            status="PENDING",
        )
    )

    # 2. Lượt công nợ OVERDUE_DEBT + tài khoản bị khóa debt_blocked=True (Phase 8)
    guest_debt = user_map["0977112233"]
    room_p102 = room_map["P102"]
    debt_in = datetime(2026, 12, 11, 12, 0, tzinfo=VN_TZ)
    debt_out = debt_in + timedelta(hours=3)
    debt_booking = Booking(
        booking_code="SH-261211-DEBT1",
        guest_user_id=guest_debt.id,
        room_id=room_p102.id,
        guest_full_name=guest_debt.full_name,
        guest_phone=guest_debt.phone,
        package_code="HOURLY_3H",
        check_in_at=debt_in,
        check_out_at=debt_out,
        buffer_end_at=debt_out + timedelta(minutes=15),
        quoted_total_vnd=360000,
        deposit_required_vnd=180000,
        paid_amount_vnd=180000,
        lifecycle_status="CHECKED_OUT",
        age_check_status="VERIFIED_ADULT",
        deposit_status="PAID",
        remaining_payment_status="OVERDUE_DEBT",
        lock_sync_status="SYNCED",
        code_delivery_status="DELIVERED",
        cleaning_status="CLEANED",
        checked_in_at=debt_in + timedelta(minutes=3),
        created_at=debt_in - timedelta(hours=1),
    )
    session.add(debt_booking)
    session.flush()
    session.add(
        BookingRuleSnapshot(
            booking_id=debt_booking.id,
            general_rule_version_id=general_rule_id,
            combined_rules_text_vi=general_rule.content_vi,
            cancellation_policy_text_vi=homestay.policy_text_vi,
            cancellation_policy_snapshot_json=homestay.cancellation_policy_json,
            accepted_at=debt_in - timedelta(hours=1),
        )
    )
    session.add(
        PaymentIntent(
            intent_code="PI-DEMO-DEBT-01",
            booking_id=debt_booking.id,
            expected_purpose="REMAINING_50",
            expected_amount_vnd=180000,
            status="PENDING",
            created_at=debt_in + timedelta(minutes=3),
        )
    )

    # 3. Lượt đang lưu trú (CHECKED_IN) hôm nay trên P102 để đồng bộ lịch Desktop, trạng thái phòng và danh sách lượt đặt
    live_in = datetime.combine(now.date(), datetime.min.time(), tzinfo=VN_TZ) + timedelta(hours=12)
    live_out = live_in + timedelta(hours=3)
    live_booking = Booking(
        booking_code="SH-DEMO-LIVE1",
        guest_user_id=guest_ok.id,
        room_id=room_p102.id,
        guest_full_name=guest_ok.full_name,
        guest_phone=guest_ok.phone,
        package_code="HOURLY_3H",
        check_in_at=live_in,
        check_out_at=live_out,
        buffer_end_at=live_out + timedelta(minutes=15),
        quoted_total_vnd=360000,
        deposit_required_vnd=180000,
        paid_amount_vnd=180000,
        lifecycle_status="CHECKED_IN",
        age_check_status="VERIFIED_ADULT",
        deposit_status="PAID",
        remaining_payment_status="AWAITING_PAYMENT",
        lock_sync_status="ACTIVATED",
        code_delivery_status="DELIVERED",
        cleaning_status="NOT_STARTED",
        checked_in_at=live_in + timedelta(minutes=2),
        created_at=live_in - timedelta(hours=1),
    )
    room_p102.readiness_status = "OCCUPIED"
    session.add(live_booking)
    session.flush()
    session.add(
        RoomScheduleSlot(
            room_id=room_p102.id,
            slot_type="BOOKING_CONFIRMED",
            booking_id=live_booking.id,
            occupied_start_at=live_in,
            occupied_end_at=live_out + timedelta(minutes=15),
            is_active=True,
        )
    )
    session.flush()
    return {"status": "SEEDED", "homestay_id": str(homestay_id)}


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "seed-demo":
        engine = get_engine()
        init_db_constraints(engine)
        with db_session_scope() as session:
            res = seed_demo_data(session)
            print("SEED DEMO RESULT:", res)
    else:
        print("Su dung: python -m app.cli seed-demo")


if __name__ == "__main__":
    main()
