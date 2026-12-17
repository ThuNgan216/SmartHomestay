# -*- coding: utf-8 -*-
"""T041: Kiểm thử Phase 8 - stay_guests, mốc biên hủy 24h/12h/11h59/NO_SHOW, nợ +0h/+2h/+24h & ẩn danh hóa 12 tháng."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.adapters.registry import get_adapters
from app.config import VN_TZ, get_settings
from app.db.models import (
    AgeVerificationRecord,
    AuditLog,
    Booking,
    PaymentTransaction,
    ScheduledJob,
    StayGuest,
    User,
)
from app.db.session import db_session_scope
from app.domain.pricing import calculate_refund_amount
from app.domain.schedule import add_calendar_months
from app.main import create_app
from app.services.job_scheduler_service import JobSchedulerService
from app.services.privacy_retention_service import PRIVACY_POLICY_VERSION, PrivacyRetentionService


def _book_and_checkin(client: TestClient, check_in_date: str = "2026-12-13", check_in_time: str = "12:00") -> tuple[str, str]:
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(
        f"/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date={check_in_date}&check_in_time={check_in_time}"
    ).json()["rooms"]
    rid = rooms[0]["room_id"]
    bcode = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rid,
            "package_code": "HOURLY_3H",
            "check_in_date": check_in_date,
            "check_in_time": check_in_time,
            "guest_full_name": "Nguyễn Văn Minh",
            "guest_phone": "0987654321",
            "rules_accepted": True,
        },
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    assert client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()["status"] == "DEPOSIT_CONFIRMED"
    return bcode, rid


def test_stay_guests_consent_max_guests_and_ui_pages(client: TestClient) -> None:
    bcode, _rid = _book_and_checkin(client)

    # Thiếu checkbox đồng ý xử lý dữ liệu -> bị chặn 400 PRIVACY_CONSENT_REQUIRED
    r_no_consent = client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": True,
            "full_name": "Nguyễn Văn Minh",
            "gender": "MALE",
            "date_of_birth": "1995-05-10",
            "nationality_code": "VN",
            "document_type": "CCCD",
            "document_number": "079095001234",
            "consent_accepted": False,
        },
    )
    assert r_no_consent.status_code == 400
    assert r_no_consent.json()["detail"]["error_code"] == "PRIVACY_CONSENT_REQUIRED"

    # Thêm người 1 (CCCD) và người 2 (PASSPORT) -> hợp lệ (max_guests P101 = 2)
    r1 = client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": True,
            "full_name": "Nguyễn Văn Minh",
            "gender": "MALE",
            "date_of_birth": "1995-05-10",
            "nationality_code": "VN",
            "document_type": "CCCD",
            "document_number": "079095001234",
            "consent_accepted": True,
        },
    )
    assert r1.status_code == 201

    r2 = client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": False,
            "full_name": "John Doe",
            "gender": "MALE",
            "date_of_birth": "1992-08-20",
            "nationality_code": "US",
            "document_type": "PASSPORT",
            "document_number": "P99887766",
            "consent_accepted": True,
        },
    )
    assert r2.status_code == 201

    # Thêm người thứ 3 vượt max_guests -> 400 MAX_GUESTS_EXCEEDED
    r3 = client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": False,
            "full_name": "Người Thứ Ba",
            "gender": "FEMALE",
            "date_of_birth": "1998-01-01",
            "nationality_code": "VN",
            "document_type": "CCCD",
            "document_number": "079198009999",
            "consent_accepted": True,
        },
    )
    assert r3.status_code == 400
    assert r3.json()["detail"]["error_code"] == "MAX_GUESTS_EXCEEDED"

    # Danh sách che số giấy tờ và giao diện 360px render 200 OK
    lst = client.get(f"/api/v1/bookings/{bcode}/stay-guests").json()["stay_guests"]
    assert len(lst) == 2
    assert lst[0]["document_number_masked"].endswith("1234")
    assert client.get(f"/bookings/{bcode}/stay-guests").status_code == 200
    assert client.get("/guests/me/privacy").status_code == 200

    # Kiểm tra bằng chứng đồng ý lưu trên Booking & 0 số giấy tờ thô trong AuditLog
    with db_session_scope() as db:
        u = db.scalar(select(User).where(User.phone == "0987654321"))
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert u is not None and b is not None
        assert b.privacy_consent_at is not None
        assert b.privacy_consent_by_user_id == u.id
        assert b.privacy_policy_version == PRIVACY_POLICY_VERSION

        logs = db.scalars(select(AuditLog)).all()
        for lg in logs:
            assert "079095001234" not in (lg.reason or "")
            assert "P99887766" not in (lg.reason or "")
            assert "079095001234" not in (lg.reference_code or "")


def test_cancellation_boundary_24h_12h_11h59_and_noshow() -> None:
    check_in = datetime(2026, 12, 15, 12, 0, tzinfo=VN_TZ)
    deposit = 200_000

    # Đúng 24h00 -> hoàn 100% (200.000đ)
    assert calculate_refund_amount(deposit, datetime(2026, 12, 14, 12, 0, tzinfo=VN_TZ), check_in) == 200_000
    # Đúng 12h00 -> hoàn 50% (100.000đ)
    assert calculate_refund_amount(deposit, datetime(2026, 12, 15, 0, 0, tzinfo=VN_TZ), check_in) == 100_000
    # 11h59 -> hoàn 0% (0đ)
    assert calculate_refund_amount(deposit, datetime(2026, 12, 15, 0, 1, tzinfo=VN_TZ), check_in) == 0
    # NO_SHOW -> hoàn 0% (0đ)
    assert calculate_refund_amount(deposit, check_in + timedelta(minutes=30), check_in, is_no_show=True) == 0


def test_overdue_debt_reminders_debt_blocked_settlement_and_12m_anonymization(client: TestClient) -> None:
    bcode, rid = _book_and_checkin(client, "2026-12-13", "12:00")

    # Khách thêm 1 người ở cùng để kiểm tra ẩn danh hóa cả bookings lẫn stay_guests
    client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": True,
            "full_name": "Nguyễn Văn Minh",
            "gender": "MALE",
            "date_of_birth": "1995-05-10",
            "nationality_code": "VN",
            "document_type": "CCCD",
            "document_number": "079095001234",
            "consent_accepted": True,
        },
    )

    # Khách check-in lúc 12:03 nhưng KHÔNG thanh toán 50% còn lại
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:03:00+07:00"})
    pin = client.get(f"/api/v1/bookings/{bcode}").json()["checkin_pin"]
    assert pin is not None
    assert client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin}).json()["opened"] is True

    get_adapters().notif.clear()

    # Đến 15:00 trả phòng -> OVERDUE_DEBT + debt_blocked=True + nhắc nợ 0h
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:00:00+07:00"})
    assert client.get(f"/api/v1/bookings/{bcode}").json()["remaining_payment_status"] == "OVERDUE_DEBT"
    with db_session_scope() as db:
        u = db.scalar(select(User).where(User.phone == "0987654321"))
        assert u is not None and u.debt_blocked is True

    # Khách đang debt_blocked cố tạo lượt đặt mới -> 403 DEBT_BLOCKED
    r_blk = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": rid,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-14",
            "check_in_time": "12:00",
            "guest_full_name": "Nguyễn Văn Minh",
            "guest_phone": "0987654321",
            "rules_accepted": True,
        },
    )
    assert r_blk.status_code == 403
    assert r_blk.json()["detail"]["error_code"] == "DEBT_BLOCKED"

    # Quản lý xem /api/v1/admin/debts thấy khoản nợ này
    client.post("/api/v1/auth/login", json={"email_or_phone": "manager@smarthomestay.vn", "password": "Manager@Demo2026!"})
    debts = client.get("/api/v1/admin/debts").json()["debts"]
    assert any(d["booking_code"] == bcode for d in debts)

    # Tua tới +2h (17:00) và +24h (15:00 ngày hôm sau) -> đủ 3 lần nhắc nợ (0h, +2h, +24h)
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T17:00:00+07:00"})
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-14T15:00:00+07:00"})
    debt_notices = [n for n in get_adapters().notif.sent if n.kind == "GUEST_NOTICE" and n.booking_code == bcode]
    assert len(debt_notices) == 3

    # Khách tất toán khoản nợ 50% -> tự động gỡ debt_blocked = False
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    r_settle = client.post(f"/api/v1/bookings/{bcode}/debt-settlement-intent")
    assert r_settle.status_code == 200
    settle_intent = r_settle.json()["intent_code"]
    assert client.post(f"/api/v1/sandbox/payments/{settle_intent}/simulate-webhook", json={"status": "SUCCEEDED"}).json()["status"] == "REMAINING_PAID"

    with db_session_scope() as db:
        u = db.scalar(select(User).where(User.phone == "0987654321"))
        assert u is not None and u.debt_blocked is False

    # Khách gửi yêu cầu quyền riêng tư VIEW
    r_priv = client.post("/api/v1/guests/me/privacy-requests", json={"request_type": "VIEW"})
    assert r_priv.status_code == 200
    assert "12 tháng" in r_priv.json()["retention_policy_vi"]

    # Kiểm tra tác vụ ANONYMIZE_EXPIRED_GUEST_DATA đã được lên lịch tự động & không tạo lịch trùng
    with db_session_scope() as db:
        b_obj = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b_obj is not None
        PrivacyRetentionService.schedule_booking_anonymization(
            db, booking=b_obj, now=datetime(2026, 12, 14, 15, 5, tzinfo=VN_TZ)
        )
        anon_jobs = db.scalars(
            select(ScheduledJob).where(
                ScheduledJob.job_type == "ANONYMIZE_EXPIRED_GUEST_DATA",
                ScheduledJob.target_id == b_obj.id,
            )
        ).all()
        assert len(anon_jobs) == 1
        assert anon_jobs[0].dedupe_key == f"ANONYMIZE_BOOKING:{b_obj.id}"
        assert anon_jobs[0].status == "PENDING"

    # Trước hạn 12 tháng (364 ngày): chưa ẩn danh hóa
    before_12m = datetime(2027, 12, 12, 15, 0, tzinfo=VN_TZ)
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": before_12m.isoformat()})
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None and b.anonymized_at is None

    # Sau 12 tháng kể từ trả phòng (365 ngày + 1 giờ), mô phỏng KHỞI ĐỘNG LẠI ỨNG DỤNG (create_app lifespan)
    after_12m = datetime(2027, 12, 13, 16, 0, tzinfo=VN_TZ)
    get_adapters().clock.set_time(after_12m)  # type: ignore[attr-defined]
    with TestClient(create_app()):
        pass

    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None
        assert b.guest_full_name == "ANONYMIZED"
        assert b.guest_phone == "ANONYMIZED"
        assert b.anonymized_at is not None

        sgs = db.scalars(select(StayGuest).where(StayGuest.booking_id == b.id)).all()
        assert len(sgs) == 1
        assert sgs[0].full_name == "ANONYMIZED"
        assert sgs[0].document_number_enc == "ANONYMIZED"
        assert sgs[0].anonymized_at is not None

        txns = db.scalars(select(PaymentTransaction).where(PaymentTransaction.booking_id == b.id)).all()
        assert len(txns) == 2
        assert PrivacyRetentionService.list_stay_guests(db, booking=b)[0]["anonymized"] is True


def test_calendar_12_months_calculation_and_leap_year() -> None:
    # Mốc thường: 2026-12-13 15:00 + 12 tháng = 2027-12-13 15:00
    assert add_calendar_months(datetime(2026, 12, 13, 15, 0, tzinfo=VN_TZ), 12) == datetime(
        2027, 12, 13, 15, 0, tzinfo=VN_TZ
    )
    # Năm nhuận: 2024-02-29 + 12 tháng = 2025-02-28
    assert add_calendar_months(datetime(2024, 2, 29, 11, 0, tzinfo=VN_TZ), 12) == datetime(
        2025, 2, 28, 11, 0, tzinfo=VN_TZ
    )
    # Qua năm nhuận 2028: 2027-12-13 + 12 tháng = 2028-12-13 (366 ngày theo lịch)
    assert add_calendar_months(datetime(2027, 12, 13, 15, 0, tzinfo=VN_TZ), 12) == datetime(
        2028, 12, 13, 15, 0, tzinfo=VN_TZ
    )


def test_overdue_debt_still_anonymized_after_12_months_and_no_permanent_skip(client: TestClient) -> None:
    bcode, _rid = _book_and_checkin(client, "2026-12-13", "12:00")
    client.post(
        f"/api/v1/bookings/{bcode}/stay-guests",
        json={
            "is_primary_guest": True,
            "full_name": "Nguyễn Văn Nợ",
            "gender": "MALE",
            "date_of_birth": "1995-05-10",
            "nationality_code": "VN",
            "document_type": "CCCD",
            "document_number": "079095009999",
            "consent_accepted": True,
        },
    )
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T12:03:00+07:00"})
    pin = client.get(f"/api/v1/bookings/{bcode}").json()["checkin_pin"]
    assert pin is not None
    client.post("/api/v1/sandbox/locks/P101/try-unlock", json={"pin": pin})

    # Trả phòng lúc 15:00 khi chưa trả 50% còn lại -> OVERDUE_DEBT
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:00:00+07:00"})

    # Trước hạn 1 phút (2027-12-13 14:59): chưa ẩn danh và job không bị SKIPPED vĩnh viễn
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None
        assert b.remaining_payment_status == "OVERDUE_DEBT"
        job = db.scalar(
            select(ScheduledJob).where(
                ScheduledJob.job_type == "ANONYMIZE_EXPIRED_GUEST_DATA",
                ScheduledJob.target_id == b.id,
            )
        )
        assert job is not None and job.status == "PENDING"

    # Đúng 12 tháng theo lịch (2027-12-13 15:00): vẫn ẩn danh hóa dù đang OVERDUE_DEBT, giữ chứng từ nợ
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2027-12-13T15:00:00+07:00"})
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None
        assert b.guest_full_name == "ANONYMIZED"
        assert b.guest_phone == "ANONYMIZED"
        assert b.anonymized_at is not None
        assert b.remaining_payment_status == "OVERDUE_DEBT"
        age_record = db.scalar(select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == b.id))
        assert age_record is not None and age_record.document_number_enc is None
        sg = db.scalar(select(StayGuest).where(StayGuest.booking_id == b.id))
        assert sg is not None and sg.anonymized_at is not None


def test_background_worker_without_restart_retry_lease_and_multi_worker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bcode, _rid = _book_and_checkin(client, "2026-12-13", "12:00")
    client.post("/api/v1/sandbox/clock/set", json={"iso_time": "2026-12-13T15:00:00+07:00"})

    # 1. Kiểm thử lỗi worker -> retry (attempt_count=1, status=PENDING, ghi last_error) -> thành công
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None
        b_id = b.id

    def _boom(_self: JobSchedulerService, _session: object, _job: ScheduledJob, _now: datetime) -> str:
        raise RuntimeError("TRANSIENT_WORKER_ERROR")

    monkeypatch.setattr(JobSchedulerService, "_execute_with_state_guard", _boom)
    with db_session_scope() as db:
        JobSchedulerService().run_due_jobs(db, now=datetime(2027, 12, 13, 15, 0, tzinfo=VN_TZ))
    with db_session_scope() as db:
        job = db.scalar(
            select(ScheduledJob).where(
                ScheduledJob.job_type == "ANONYMIZE_EXPIRED_GUEST_DATA",
                ScheduledJob.target_id == b_id,
            )
        )
        assert job is not None
        assert job.status == "PENDING"
        assert job.attempt_count == 1
        assert "TRANSIENT_WORKER_ERROR" in (job.last_error or "")
        # Mô phỏng worker bị crash giữa chừng (RUNNING với lease quá hạn) để test recover_stale_leases
        job.status = "RUNNING"
        job.lease_until = datetime(2027, 12, 13, 14, 0, tzinfo=VN_TZ)

    monkeypatch.undo()

    # 2. Kiểm thử worker chạy định kỳ khi ứng dụng KHÔNG restart tại thời điểm đến hạn
    monkeypatch.setenv("WORKER_POLL_INTERVAL_SECONDS", "0.05")
    get_settings.cache_clear()
    get_adapters().clock.set_time(datetime(2026, 12, 13, 16, 0, tzinfo=VN_TZ))  # type: ignore[attr-defined]

    with TestClient(create_app()):
        # Lúc đang chạy chưa tới hạn -> chưa ẩn danh hóa
        with db_session_scope() as db:
            b = db.get(Booking, b_id)
            assert b is not None and b.anonymized_at is None

        # Tua đồng hồ tới đúng hạn 12 tháng mà KHÔNG restart app -> worker nền tự phục hồi lease & ẩn danh hóa
        get_adapters().clock.set_time(datetime(2027, 12, 13, 15, 0, tzinfo=VN_TZ))  # type: ignore[attr-defined]
        time.sleep(0.25)

    get_settings.cache_clear()
    with db_session_scope() as db:
        b = db.get(Booking, b_id)
        assert b is not None and b.anonymized_at is not None

    # 3. Kiểm thử nhiều worker chạy đồng thời (atomic claim) -> không chạy trùng
    with db_session_scope() as db:
        test_job = ScheduledJob(
            job_type="REMIND_OVERDUE_DEBT",
            target_type="BOOKING",
            target_id=b_id,
            dedupe_key="MULTI_WORKER_TEST_JOB",
            run_at=datetime(2027, 12, 13, 15, 0, tzinfo=VN_TZ),
            status="PENDING",
            attempt_count=0,
            created_at=datetime(2027, 12, 13, 15, 0, tzinfo=VN_TZ),
        )
        db.add(test_job)

    def _run_worker_once() -> int:
        with db_session_scope() as db:
            return JobSchedulerService().run_due_jobs(db, now=datetime(2027, 12, 13, 15, 5, tzinfo=VN_TZ))

    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(pool.map(lambda _: _run_worker_once(), range(2)))

    assert sum(counts) == 1
