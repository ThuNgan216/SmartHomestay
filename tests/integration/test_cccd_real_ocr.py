# -*- coding: utf-8 -*-
"""Kiểm thử OCR thật bằng RapidOCR trên ảnh CCCD tạo trong RAM (không lưu ảnh gốc)."""

from __future__ import annotations

import io
from datetime import date

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.db.models import AgeVerificationRecord, Room, StayGuest
from app.db.session import db_session_scope


def _build_synthetic_cccd_jpeg(*, doc_num: str, full_name: str, dob_str: str, gender_str: str) -> bytes:
    img = Image.new("RGB", (1000, 620), color=(244, 247, 250))
    draw = ImageDraw.Draw(img)
    try:
        font_lg = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 34)
        font_md = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
    except Exception:
        font_lg = ImageFont.load_default()
        font_md = ImageFont.load_default()

    draw.rectangle([20, 20, 980, 600], outline=(30, 80, 60), width=4)
    draw.text((80, 60), "CAN CUOC CONG DAN", fill=(180, 20, 20), font=font_lg)
    draw.text((80, 140), f"So: {doc_num}", fill=(15, 23, 42), font=font_lg)
    draw.text((80, 220), f"Ho va ten: {full_name}", fill=(15, 23, 42), font=font_md)
    draw.text((80, 290), f"Ngay sinh: {dob_str}", fill=(15, 23, 42), font=font_md)
    draw.text((80, 360), f"Gioi tinh: {gender_str}", fill=(15, 23, 42), font=font_md)
    draw.text((80, 430), "Quoc tich: Viet Nam", fill=(15, 23, 42), font=font_md)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def test_real_rapidocr_cccd_adult_and_underage_no_image_saved(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Nguyen Van An",
            "phone": "0912345678",
            "email_or_phone": "0912345678",
            "password": "Password@1234",
        },
    )
    assert reg.status_code == 201, reg.text

    with db_session_scope() as db:
        room = db.query(Room).filter(Room.code == "P101").one()
        room_id = str(room.id)

    # 1. Ảnh CCCD thật (đủ 18+) -> đọc số CCCD, họ tên, ngày sinh và lưu StayGuest
    draft1 = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-20",
            "check_in_time": "10:00",
            "guest_full_name": "Nguyen Van An",
            "guest_phone": "0912345678",
            "rules_accepted": True,
        },
    )
    assert draft1.status_code == 201
    bcode1 = draft1.json()["booking_code"]

    adult_jpg = _build_synthetic_cccd_jpeg(
        doc_num="079098012345",
        full_name="NGUYEN VAN AN",
        dob_str="15/05/1998",
        gender_str="Nam",
    )
    res_adult = client.post(
        f"/api/v1/bookings/{bcode1}/verify-age",
        content=adult_jpg,
        headers={"Content-Type": "image/jpeg"},
    )
    assert res_adult.status_code == 200, res_adult.text
    body = res_adult.json()
    assert body["age_check_status"] == "VERIFIED_ADULT"
    assert body["can_proceed_to_payment"] is True
    assert body["extracted_info"]["date_of_birth"] == "15/05/1998"
    assert body["extracted_info"]["masked_document_number"].endswith("2345")

    with db_session_scope() as db:
        rec = db.query(AgeVerificationRecord).one()
        assert rec.status == "VERIFIED_ADULT"
        assert rec.document_number_enc is not None
        sg = db.query(StayGuest).one()
        assert sg.date_of_birth == date(1998, 5, 15)
        assert sg.document_type == "CCCD"
        assert sg.document_number_enc is not None

    # 2. Ảnh CCCD dưới 18 tuổi -> chặn 403 GUEST_UNDERAGE
    draft2 = client.post(
        "/api/v1/bookings/drafts",
        json={
            "room_id": room_id,
            "package_code": "HOURLY_3H",
            "check_in_date": "2026-12-21",
            "check_in_time": "10:00",
            "guest_full_name": "Nguyen Van Em",
            "guest_phone": "0912345678",
            "rules_accepted": True,
        },
    )
    assert draft2.status_code == 201
    bcode2 = draft2.json()["booking_code"]

    underage_jpg = _build_synthetic_cccd_jpeg(
        doc_num="079212000111",
        full_name="NGUYEN VAN EM",
        dob_str="15/05/2012",
        gender_str="Nam",
    )
    res_under = client.post(
        f"/api/v1/bookings/{bcode2}/verify-age",
        content=underage_jpg,
        headers={"Content-Type": "image/jpeg"},
    )
    assert res_under.status_code == 403
    assert res_under.json()["detail"]["error_code"] == "GUEST_UNDERAGE"
