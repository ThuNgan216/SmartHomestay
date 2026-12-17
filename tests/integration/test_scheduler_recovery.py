# -*- coding: utf-8 -*-
"""T023: Kiểm thử khôi phục tác vụ hẹn giờ scheduled_jobs sau khi khởi động lại ứng dụng."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.adapters.registry import get_adapters, reset_adapters
from app.config import VN_TZ
from app.db.models import Booking, JobOutboxRecord, ScheduledJob
from app.db.session import db_session_scope
from app.main import create_app
from app.services.job_scheduler_service import JobSchedulerService


def test_scheduler_recovery_after_restart_delivers_once(client: TestClient) -> None:
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get("/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00").json()["rooms"]
    bcode = client.post(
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
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"})

    adapters = get_adapters()
    adapters.notif.clear()

    # Giả lập ứng dụng dừng trước 11:45 và bật lại lúc 11:47 -> Worker chạy bù đúng 1 lần
    adapters.clock.advance(minutes=107)  # 10:00 -> 11:47
    with db_session_scope() as session:
        ran1 = JobSchedulerService().run_due_jobs(session, now=adapters.clock.now())
        ran2 = JobSchedulerService().run_due_jobs(session, now=adapters.clock.now())

    assert ran1 >= 1
    assert ran2 == 0
    pin_msgs = [n for n in adapters.notif.sent if n.kind == "CHECKIN_CODE"]
    assert len(pin_msgs) == 1


def test_worker_claim_committed_before_execute_and_crash_after_side_effect_no_duplicate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Tạo booking cọc 50% (sinh job DELIVER_CHECKIN_CODE lúc 11:45)
    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00"
    ).json()["rooms"]
    bcode = client.post(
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
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"})

    adapters = get_adapters()
    adapters.notif.clear()
    adapters.clock.set_time(datetime(2026, 12, 13, 11, 46, tzinfo=VN_TZ))  # type: ignore[attr-defined]

    orig_exec = JobSchedulerService._execute_with_state_guard
    seen_running_in_separate_tx: list[bool] = []
    crashed_once = {"done": False}

    def _exec_and_crash_after_side_effect(
        self: JobSchedulerService, session: object, job: ScheduledJob, now: datetime
    ) -> str:
        if job.job_type == "DELIVER_CHECKIN_CODE" and not crashed_once["done"]:
            # 1. Xác minh từ một session độc lập khác rằng claim RUNNING + lease_until ĐÃ COMMIT trước khi chạy
            with db_session_scope() as probe_db:
                row = probe_db.get(ScheduledJob, job.id)
                seen_running_in_separate_tx.append(
                    row is not None and row.status == "RUNNING" and row.lease_until is not None
                )
            # 2. Thực hiện side effect gửi thông báo ra ngoài, rồi crash ngay trước khi commit COMPLETED!
            orig_exec(self, session, job, now)  # type: ignore[arg-type]
            crashed_once["done"] = True
            raise RuntimeError("WORKER_CRASH_AFTER_SIDE_EFFECT")
        return orig_exec(self, session, job, now)  # type: ignore[arg-type]

    monkeypatch.setattr(JobSchedulerService, "_execute_with_state_guard", _exec_and_crash_after_side_effect)
    with db_session_scope() as session:
        JobSchedulerService().run_due_jobs(session, now=adapters.clock.now())

    # Giao dịch claim đã commit RUNNING trước khi chạy; lỗi sau side effect đã rollback & trả về PENDING để retry
    assert seen_running_in_separate_tx == [True]
    assert len([n for n in adapters.notif.sent if n.kind == "CHECKIN_CODE"]) == 1

    monkeypatch.undo()
    # Chạy lại worker: job chuyển COMPLETED, ghi JobOutboxRecord, và KHÔNG gửi lặp thông báo!
    with db_session_scope() as session:
        JobSchedulerService().run_due_jobs(session, now=adapters.clock.now())

    assert len([n for n in adapters.notif.sent if n.kind == "CHECKIN_CODE"]) == 1
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None and b.code_delivery_status == "DELIVERED"
        outbox = db.scalars(select(JobOutboxRecord).where(JobOutboxRecord.effect_type == "CHECKIN_CODE")).all()
        assert len(outbox) == 1


def test_worker_heartbeat_renews_lease_during_long_running_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapters = get_adapters()
    base_now = datetime(2026, 12, 13, 12, 0, tzinfo=VN_TZ)
    adapters.clock.set_time(base_now)  # type: ignore[attr-defined]

    with db_session_scope() as db:
        b = db.scalar(select(Booking).limit(1))
        target_id = b.id if b else adapters.clock.now()
        # Tạo 1 job độc lập để test long-running heartbeat
        import uuid

        jid = uuid.uuid4()
        db.add(
            ScheduledJob(
                id=jid,
                job_type="LONG_HEARTBEAT_TEST",
                target_type="SYSTEM",
                target_id=target_id if isinstance(target_id, uuid.UUID) else uuid.uuid4(),
                dedupe_key="LONG_HB_TEST_1",
                run_at=base_now,
                status="PENDING",
                attempt_count=0,
                created_at=base_now,
            )
        )

    exec_count = {"n": 0}
    started = threading.Event()

    def _slow_exec(_self: JobSchedulerService, _session: object, job: ScheduledJob, _now: datetime) -> str:
        if job.job_type == "LONG_HEARTBEAT_TEST":
            exec_count["n"] += 1
            started.set()
            # Giả lập chạy 0.65s (> lease_seconds=0.4s); heartbeat 0.2s sẽ gia hạn lease liên tục
            time.sleep(0.65)
            return "COMPLETED"
        return "SKIPPED_UNKNOWN"

    monkeypatch.setattr(JobSchedulerService, "_execute_with_state_guard", _slow_exec)

    def _worker1() -> None:
        with db_session_scope() as s1:
            JobSchedulerService().run_due_jobs(s1, now=base_now, lease_seconds=0.4)

    t1 = threading.Thread(target=_worker1)
    t1.start()
    assert started.wait(timeout=2.0)

    # Đặt đồng hồ +0.25s trước khi chờ heartbeat (0.2s/0.4s) chạy ở ~0.20s -> gia hạn lease lên +0.65s
    adapters.clock.set_time(base_now + timedelta(seconds=0.25))  # type: ignore[attr-defined]
    time.sleep(0.25)
    # Tại thời điểm +0.45s (đã quá lease ban đầu +0.4s nhưng < +0.65s đã gia hạn), worker 2 thử chạy
    adapters.clock.set_time(base_now + timedelta(seconds=0.45))  # type: ignore[attr-defined]
    time.sleep(0.20)
    with db_session_scope() as s2:
        ran2 = JobSchedulerService().run_due_jobs(s2, now=base_now + timedelta(seconds=0.45), lease_seconds=0.4)

    t1.join(timeout=2.0)
    assert ran2 == 0
    assert exec_count["n"] == 1


def test_crash_after_side_effect_across_adapter_reset_no_duplicate(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mô phỏng crash sau side effect và reset adapter trong cùng tiến trình: không gửi lặp và không lưu nhạy cảm ra đĩa."""
    store_file = tmp_path / "provider_idempotency.json"
    monkeypatch.setenv("MOCK_NOTIF_STORE_PATH", str(store_file))
    reset_adapters()
    get_adapters().clock.set_time(datetime(2026, 12, 13, 10, 0, tzinfo=VN_TZ))  # type: ignore[attr-defined]

    client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
    rooms = client.get(
        "/api/v1/public/rooms/availability?package_code=HOURLY_3H&check_in_date=2026-12-13&check_in_time=12:00"
    ).json()["rooms"]
    bcode = client.post(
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
    ).json()["booking_code"]
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + b"\x00" * 64
    client.post(f"/api/v1/bookings/{bcode}/verify-age", content=jpeg, headers={"Content-Type": "image/jpeg", "X-Sandbox-Cccd-Scenario": "adult"})
    intent = client.post(f"/api/v1/bookings/{bcode}/deposit-intents").json()["intent_code"]
    client.post(f"/api/v1/sandbox/payments/{intent}/simulate-webhook", json={"status": "SUCCEEDED"})

    adapters = get_adapters()
    adapters.notif.clear()
    adapters.clock.set_time(datetime(2026, 12, 13, 11, 46, tzinfo=VN_TZ))  # type: ignore[attr-defined]

    orig_exec = JobSchedulerService._execute_with_state_guard
    crashed = {"done": False}

    def _crash_after_send(
        self: JobSchedulerService, session: object, job: ScheduledJob, now: datetime
    ) -> str:
        if job.job_type == "DELIVER_CHECKIN_CODE" and not crashed["done"]:
            orig_exec(self, session, job, now)  # type: ignore[arg-type]
            crashed["done"] = True
            raise RuntimeError("PROCESS_CRASH_BEFORE_COMMIT")
        return orig_exec(self, session, job, now)  # type: ignore[arg-type]

    monkeypatch.setattr(JobSchedulerService, "_execute_with_state_guard", _crash_after_send)
    with db_session_scope() as session:
        JobSchedulerService().run_due_jobs(session, now=adapters.clock.now())
    monkeypatch.undo()

    # Trước khi reset adapter: RAM giữ 1 thông báo có PIN để kiểm thử; tệp đĩa không chứa PIN/SĐT/tin nhắn
    pin_msgs_before = [n for n in adapters.notif.sent if n.kind == "CHECKIN_CODE"]
    assert len(pin_msgs_before) == 1
    sent_pin = pin_msgs_before[0].message.rsplit(": ", 1)[-1]
    assert len(sent_pin) == 6 and sent_pin.isdigit()
    store_raw_before = store_file.read_text(encoding="utf-8")
    assert sent_pin not in store_raw_before
    assert "0987654321" not in store_raw_before
    assert pin_msgs_before[0].message not in store_raw_before

    # Mô phỏng reset adapter trong cùng tiến trình (xóa RAM adapter), adapter mới đọc lại kho idempotency trên đĩa
    saved_time = adapters.clock.now()
    monkeypatch.setenv("MOCK_NOTIF_STORE_PATH", str(store_file))
    reset_adapters()
    get_adapters().clock.set_time(saved_time)  # type: ignore[attr-defined]

    with TestClient(create_app()):
        pass

    # Adapter mới không nạp nội dung tin nhắn từ đĩa và không gửi lặp thông báo lần 2
    assert get_adapters().notif.sent == []
    checkin_records = [
        meta
        for meta in get_adapters().notif.idempotency_records.values()
        if meta["kind"] == "CHECKIN_CODE" and meta["booking_code"] == bcode
    ]
    assert len(checkin_records) == 1
    with db_session_scope() as db:
        b = db.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert b is not None and b.code_delivery_status == "DELIVERED"


def test_heartbeat_failure_and_lost_lease_logged_and_whitelisted_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import uuid

    adapters = get_adapters()
    base_now = datetime(2026, 12, 13, 12, 0, tzinfo=VN_TZ)
    adapters.clock.set_time(base_now)  # type: ignore[attr-defined]

    with db_session_scope() as db:
        jid = uuid.uuid4()
        db.add(
            ScheduledJob(
                id=jid,
                job_type="WHITELIST_ERR_TEST",
                target_type="SYSTEM",
                target_id=uuid.uuid4(),
                dedupe_key="WL_ERR_1",
                run_at=base_now,
                status="PENDING",
                attempt_count=0,
                created_at=base_now,
            )
        )

    def _sensitive_err(_self: JobSchedulerService, _session: object, job: ScheduledJob, _now: datetime) -> str:
        if job.job_type == "WHITELIST_ERR_TEST":
            time.sleep(0.15)
            raise RuntimeError("Khach Nguyen Van A SDT 0987654321 PIN 482915 CCCD 079095001234")
        return "SKIPPED_UNKNOWN"

    # Giả lập renew_job_lease trả False (mất lease) -> phải ghi log cảnh báo, không im lặng
    monkeypatch.setattr(JobSchedulerService, "_execute_with_state_guard", _sensitive_err)
    monkeypatch.setattr(JobSchedulerService, "renew_job_lease", staticmethod(lambda *_a, **_kw: False))

    with caplog.at_level(logging.WARNING, logger="smarthomestay.worker"):
        with db_session_scope() as db:
            JobSchedulerService().run_due_jobs(db, now=base_now, lease_seconds=0.06)

    assert any("Heartbeat mất lease" in rec.message for rec in caplog.records)
    with db_session_scope() as db:
        job = db.get(ScheduledJob, jid)
        assert job is not None
        assert job.last_error == "RuntimeError"
        assert "0987654321" not in (job.last_error or "")
        assert "482915" not in (job.last_error or "")
        assert "079095001234" not in (job.last_error or "")


def test_mock_notif_persistent_store_excludes_sensitive_data(tmp_path: Path) -> None:
    """Xác nhận tệp MOCK_NOTIF_STORE_PATH không lưu PIN, SĐT, CCCD, hộ chiếu hay nội dung tin nhắn."""
    import json

    from app.adapters.mock.mock_notification import MockNotificationAdapter

    store_file = tmp_path / "notif_idempotency.json"
    adapter = MockNotificationAdapter(store_path=str(store_file))

    sensitive_phone = "0912345678"
    sensitive_pin = "739204"
    sensitive_cccd = "079095009999"
    sensitive_passport = "C88776655"

    adapter.send_checkin_code(sensitive_phone, "SH-TEST-01", sensitive_pin, idempotency_key="K_PIN")
    adapter.send_remaining_payment_prompt(sensitive_phone, "SH-TEST-01", 350000, idempotency_key="K_REM")
    adapter.alert_manager(
        "0909999888",
        "LOCK_SYNC_FAILED",
        f"Loi khoa cua voi SDT {sensitive_phone} CCCD {sensitive_cccd}",
        idempotency_key="K_ALERT",
    )
    adapter.notify_guest(
        sensitive_phone,
        "SH-TEST-01",
        f"Thong bao ho chieu {sensitive_passport} va PIN {sensitive_pin}",
        idempotency_key="K_GUEST",
    )

    # Trong RAM vẫn giữ đủ 4 tin nhắn phục vụ kiểm thử
    assert len(adapter.sent) == 4
    assert any(sensitive_pin in n.message for n in adapter.sent)

    # Tệp lưu bền vững tuyệt đối không chứa dữ liệu nhạy cảm hay nội dung tin nhắn
    raw_text = store_file.read_text(encoding="utf-8")
    for forbidden in (
        sensitive_phone,
        "0909999888",
        sensitive_pin,
        sensitive_cccd,
        sensitive_passport,
        "Ma check-in Smart Homestay",
        "Vui long thanh toan",
        "Loi khoa cua",
        "Thong bao ho chieu",
        '"sent"',
        '"recipient"',
        '"message"',
    ):
        assert forbidden not in raw_text

    parsed = json.loads(raw_text)
    assert set(parsed.keys()) == {"records"}
    assert set(parsed["records"].keys()) == {"K_PIN", "K_REM", "K_ALERT", "K_GUEST"}
    for meta in parsed["records"].values():
        assert set(meta.keys()) == {"kind", "booking_code", "recorded_at"}

    # Adapter mới đọc từ tệp không nạp lại nội dung nhạy cảm vào RAM nhưng vẫn chống gửi trùng
    reloaded = MockNotificationAdapter(store_path=str(store_file))
    assert reloaded.sent == []
    reloaded.send_checkin_code(sensitive_phone, "SH-TEST-01", sensitive_pin, idempotency_key="K_PIN")
    reloaded.send_remaining_payment_prompt(sensitive_phone, "SH-TEST-01", 350000, idempotency_key="K_REM")
    reloaded.alert_manager("0909999888", "LOCK_SYNC_FAILED", "retry", idempotency_key="K_ALERT")
    reloaded.notify_guest(sensitive_phone, "SH-TEST-01", "retry", idempotency_key="K_GUEST")
    assert reloaded.sent == []
