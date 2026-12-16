# -*- coding: utf-8 -*-
"""Tính lịch nhận/trả phòng qua ngày và 15 phút đệm theo giờ Việt Nam (Asia/Ho_Chi_Minh, UTC+7)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.config import VN_TZ

PACKAGE_DURATIONS_HOURS: dict[str, int | None] = {
    "HOURLY_3H": 3,
    "HOURLY_6H": 6,
    "HOURLY_12H": 12,
    "OVERNIGHT": None,  # Cố định 22:00 -> 11:00 hôm sau
}

BUFFER_MINUTES = 15
HOLD_MINUTES = 10
CODE_DELIVERY_LEAD_MINUTES = 15


@dataclass(frozen=True)
class StayWindow:
    check_in_at: datetime
    check_out_at: datetime
    buffer_end_at: datetime
    code_deliver_at: datetime


def ensure_vn_tz(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ)


def add_calendar_months(dt: datetime, months: int = 12) -> datetime:
    """Cộng chính xác số tháng theo lịch (xử lý năm nhuận, vd: 29/02 + 12 tháng -> 28/02)."""
    dt_vn = ensure_vn_tz(dt)
    total_months = (dt_vn.year * 12 + (dt_vn.month - 1)) + months
    target_year, zero_month = divmod(total_months, 12)
    target_month = zero_month + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    target_day = min(dt_vn.day, last_day)
    return dt_vn.replace(year=target_year, month=target_month, day=target_day)


def compute_stay_window(
    package_code: str,
    check_in_date: date,
    check_in_time: time | None = None,
    check_out_date: date | None = None,
) -> StayWindow:
    """Tính giờ nhận phòng, giờ trả phòng (kể cả qua ngày / nhiều ngày), đệm 15 phút và mốc gửi mã T-15 phút."""
    if package_code != "MULTI_DAY" and package_code not in PACKAGE_DURATIONS_HOURS:
        raise ValueError(f"Mã gói lưu trú không hợp lệ: {package_code}")

    if package_code == "MULTI_DAY":
        effective_out_date = check_out_date if (check_out_date is not None and check_out_date > check_in_date) else (check_in_date + timedelta(days=1))
        in_time = check_in_time or time(14, 0)
        check_in_at = datetime.combine(check_in_date, in_time, tzinfo=VN_TZ)
        check_out_at = datetime.combine(effective_out_date, time(12, 0), tzinfo=VN_TZ)
    elif package_code == "OVERNIGHT":
        check_in_at = datetime.combine(check_in_date, time(22, 0), tzinfo=VN_TZ)
        check_out_at = datetime.combine(check_in_date + timedelta(days=1), time(11, 0), tzinfo=VN_TZ)
    else:
        if check_in_time is None:
            raise ValueError("Gói theo giờ bắt buộc chọn giờ nhận phòng.")
        hours = PACKAGE_DURATIONS_HOURS[package_code]
        assert hours is not None
        check_in_at = datetime.combine(check_in_date, check_in_time, tzinfo=VN_TZ)
        check_out_at = check_in_at + timedelta(hours=hours)

    buffer_end_at = check_out_at + timedelta(minutes=BUFFER_MINUTES)
    code_deliver_at = check_in_at - timedelta(minutes=CODE_DELIVERY_LEAD_MINUTES)
    return StayWindow(
        check_in_at=check_in_at,
        check_out_at=check_out_at,
        buffer_end_at=buffer_end_at,
        code_deliver_at=code_deliver_at,
    )
