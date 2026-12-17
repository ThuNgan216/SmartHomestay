# -*- coding: utf-8 -*-
"""Tính giá 4 gói lưu trú, cọc 50%, phần còn lại và tỷ lệ hoàn cọc (số nguyên VNĐ)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.config import VN_TZ


@dataclass(frozen=True)
class PriceBreakdown:
    total_vnd: int
    deposit_50_vnd: int
    remaining_50_vnd: int


def calculate_package_price(total_vnd: int) -> PriceBreakdown:
    """Tính cọc 50% và 50% còn lại bằng số nguyên VNĐ (cấm float)."""
    if total_vnd <= 0:
        raise ValueError("Tổng tiền gói lưu trú phải lớn hơn 0 VNĐ.")
    deposit = total_vnd // 2
    remaining = total_vnd - deposit
    return PriceBreakdown(total_vnd=total_vnd, deposit_50_vnd=deposit, remaining_50_vnd=remaining)


def calculate_refund_amount(
    deposit_paid_vnd: int,
    cancel_requested_at: datetime,
    check_in_at: datetime,
    is_no_show: bool = False,
    is_owner_fault: bool = False,
    total_paid_vnd: int | None = None,
) -> int:
    """
    Tính tiền hoàn theo chính sách đã chốt (theo giờ Việt Nam UTC+7):
    - Chủ/Homestay hủy sự cố: hoàn 100% toàn bộ tiền khách đã trả.
    - NO_SHOW hoặc hủy < 12 giờ: hoàn 0% (không tự động thu thêm 50% còn lại).
    - Từ 12 giờ đến dưới 24 giờ (bao gồm đúng 12h00): hoàn 50% tiền cọc đã thu.
    - Từ 24 giờ trở lên (bao gồm đúng 24h00): hoàn 100% tiền cọc đã thu.
    """
    if is_owner_fault:
        return total_paid_vnd if total_paid_vnd is not None else deposit_paid_vnd
    if is_no_show:
        return 0

    req_vn = cancel_requested_at.astimezone(VN_TZ)
    in_vn = check_in_at.astimezone(VN_TZ)
    diff_seconds = (in_vn - req_vn).total_seconds()
    if diff_seconds >= 24 * 3600:
        return deposit_paid_vnd
    if diff_seconds >= 12 * 3600:
        return deposit_paid_vnd // 2
    return 0
