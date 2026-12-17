# -*- coding: utf-8 -*-
"""T014: Kiểm thử luồng đọc ngày sinh CCCD thuần trên RAM (1-4 MB zero-disk, > 4 MB -> 413)."""

from __future__ import annotations

import tempfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy import select

from app.config import get_settings
from app.db.models import AgeVerificationRecord, Booking
from app.db.session import db_session_scope
from app.services.document_crypto import decrypt_document_number


def _make_cccd_photo(*, brightness: int = 245, blur_radius: float = 0) -> bytes:
    from PIL import ImageFont

    image = Image.new("RGB", (1200, 760), (brightness, brightness, brightness))
    draw = ImageDraw.Draw(image)
    for y in range(80, 680, 90):
        draw.rectangle((70, y, 1130, y + 4), fill=(20, 20, 20))
    for x in range(70, 1130, 180):
        draw.rectangle((x, 100, x + 3, 640), fill=(40, 40, 40))
    if blur_radius == 0 and brightness > 100:
        try:
            fnt = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
        except Exception:
            fnt = ImageFont.load_default()
        draw.rectangle((220, 200, 900, 430), fill=(250, 250, 250))
        draw.text((250, 230), "So: 000000000000", fill=(10, 10, 10), font=fnt)
        draw.text((250, 310), "Ho va ten: NGUYEN VAN MINH", fill=(10, 10, 10), font=fnt)
        draw.text((250, 380), "Ngay sinh: 15/05/1998", fill=(10, 10, 10), font=fnt)
    if blur_radius:
        image = image.filter(ImageFilter.GaussianBlur(blur_radius))
    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    return output.getvalue()


def _login_and_draft(client: TestClient) -> str:
    r = client.post("/api/v1/auth/login", json={"email_or_phone": "0987654321", "password": "Guest@Demo2026!"})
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
    with db_session_scope() as session:
        booking = session.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert booking is not None
        record = session.scalar(
            select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
        )
        assert record is not None and record.document_number_enc is None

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


def test_cccd_photo_requires_consent_and_records_minimal_evidence(client: TestClient) -> None:
    bcode = _login_and_draft(client)
    page = client.get(f"/bookings/{bcode}/verify-and-deposit")
    assert page.status_code == 200
    assert 'capture="environment"' in page.text
    assert 'id="cccdConsent"' in page.text
    assert "chỉ dùng để đối chiếu thông tin và không được lưu lại" in page.text

    jpeg = _make_cccd_photo()
    endpoint = f"/api/v1/bookings/{bcode}/verify-age"
    denied = client.post(
        endpoint,
        content=jpeg,
        headers={"Content-Type": "image/jpeg", "X-CCCD-Consent-Version": ""},
    )
    assert denied.status_code == 400
    assert denied.json()["detail"]["error_code"] == "PRIVACY_CONSENT_REQUIRED"

    with db_session_scope() as session:
        booking = session.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert booking is not None
        assert session.scalar(
            select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
        ) is None
        guest_id = booking.guest_user_id

    consent_version = get_settings().cccd_processing_consent_version
    accepted = client.post(
        endpoint,
        content=jpeg,
        headers={
            "Content-Type": "image/jpeg",
            "X-CCCD-Consent-Version": consent_version,
        },
    )
    assert accepted.status_code == 200

    with db_session_scope() as session:
        booking = session.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert booking is not None
        evidence = session.scalar(
            select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
        )
        assert evidence is not None
        assert evidence.image_consent_at is not None
        assert evidence.image_consent_by_user_id == guest_id
        assert evidence.image_consent_version == consent_version
        assert evidence.status == "VERIFIED_ADULT"
        assert evidence.document_number_enc is not None
        assert "000000000000" not in evidence.document_number_enc
        assert decrypt_document_number(evidence.document_number_enc, booking_id=booking.id) == "000000000000"
    assert {"age_check_status", "can_proceed_to_payment", "message_vi"}.issubset(set(accepted.json()))


@pytest.mark.parametrize(
    ("quality_case", "expected_error"),
    [("dark", "CCCD_IMAGE_TOO_DARK"), ("blurry", "CCCD_IMAGE_BLURRY")],
)
def test_bad_quality_image_is_rejected_and_buffer_cleared(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    quality_case: str,
    expected_error: str,
) -> None:
    bcode = _login_and_draft(client)
    import app.services.cccd_ram_reader as reader_module

    image_buffers: list[bytearray] = []
    original_assess = reader_module.assess_cccd_image

    def capture_image_buffer(image_bytes: bytearray):
        image_buffers.append(image_bytes)
        return original_assess(image_bytes)

    monkeypatch.setattr(reader_module, "assess_cccd_image", capture_image_buffer)
    photo = _make_cccd_photo(brightness=30) if quality_case == "dark" else _make_cccd_photo(blur_radius=5)
    response = client.post(
        f"/api/v1/bookings/{bcode}/verify-age",
        content=photo,
        headers={
            "Content-Type": "image/jpeg",
            "X-CCCD-Consent-Version": get_settings().cccd_processing_consent_version,
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["error_code"] == expected_error
    assert len(image_buffers) == 1
    assert image_buffers[0] == bytearray()

    with db_session_scope() as session:
        booking = session.scalar(select(Booking).where(Booking.booking_code == bcode))
        assert booking is not None
        record = session.scalar(
            select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
        )
        assert record is None
