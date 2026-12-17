# -*- coding: utf-8 -*-
"""Adapter giả lập đọc ngày sinh trên thẻ CCCD từ bộ đệm RAM."""

from __future__ import annotations

from datetime import date, timedelta

from app.ports.cccd_age_reader import DobReadResult


class MockCccdAgeReaderAdapter:
    """
    Hỗ trợ 4 kịch bản kiểm thử qua scenario_hint hoặc nội dung ảnh:
    - 'adult' (mặc định): đủ 18+ tuổi (sinh 1998-05-15)
    - 'exact_18': vừa tròn 18 tuổi đúng ngày hôm nay (2008-12-13)
    - 'blurry': ảnh mờ, không đọc được ngày sinh -> giữ trạng thái Chưa xác minh
    - 'underage': chưa đủ 18 tuổi (sinh 2010-01-01) -> dừng lượt đặt
    """

    def read_dob_from_ram(self, image_bytes: bytearray, scenario_hint: str | None = None) -> DobReadResult:
        hint = (scenario_hint or "").strip().lower()
        if not hint:
            # Cho phép nhúng marker nhẹ trong test bytes nếu không truyền header
            sample = bytes(image_bytes[:64]).decode("utf-8", errors="ignore").lower()
            if "blurry" in sample:
                hint = "blurry"
            elif "underage" in sample:
                hint = "underage"
            elif "exact_18" in sample:
                hint = "exact_18"
            else:
                hint = "adult"

        if hint == "blurry":
            return DobReadResult(readable=False, dob=None, reason="Ảnh CCCD bị mờ hoặc lóa sáng, không đọc được ngày sinh.")
        if hint == "underage":
            return DobReadResult(readable=True, dob=date(2010, 1, 1))
        if hint == "exact_18":
            today = date.today()
            try:
                # Số CCCD 000... chỉ là dữ liệu giả cho development/test.
                return DobReadResult(
                    readable=True, dob=today.replace(year=today.year - 18), document_number="000000000000"
                )
            except ValueError:
                return DobReadResult(
                    readable=True, dob=today - timedelta(days=365 * 18), document_number="000000000000"
                )
        return DobReadResult(readable=True, dob=date(1998, 5, 15), document_number="000000000000")
