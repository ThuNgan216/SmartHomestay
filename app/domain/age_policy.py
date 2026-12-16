# -*- coding: utf-8 -*-
"""Quy tắc kiểm tra đủ 18 tuổi theo ngày sinh trên CCCD tại thời điểm đặt phòng (UTC+7)."""

from __future__ import annotations

from datetime import date, datetime

from app.config import VN_TZ


def is_adult_on_date(dob: date, reference_at: datetime) -> bool:
    """
    Trả về True nếu khách đủ từ 18 tuổi trở lên tính đến ngày đặt phòng (UTC+7).
    Xử lý chuẩn cả trường hợp sinh ngày 29/02 năm nhuận.
    """
    ref_date = reference_at.astimezone(VN_TZ).date()
    try:
        eighteenth_birthday = dob.replace(year=dob.year + 18)
    except ValueError:
        # Sinh 29/02 -> sinh nhật lần thứ 18 rơi vào 28/02 hoặc 01/03 (chuẩn hành chính VN: qua 28/02 -> 01/03)
        eighteenth_birthday = date(dob.year + 18, 3, 1)
    return ref_date >= eighteenth_birthday
