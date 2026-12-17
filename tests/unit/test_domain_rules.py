# -*- coding: utf-8 -*-
"""T045: Kiểm thử đơn vị toàn diện cho pricing.py, schedule.py, age_policy.py và bộ lọc cấm PIN trong audit_logs."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

import pytest

from app.config import VN_TZ
from app.domain.age_policy import is_adult_on_date
from app.domain.pricing import calculate_package_price, calculate_refund_amount
from app.domain.schedule import add_calendar_months, compute_stay_window, ensure_vn_tz
from app.services.audit_service import AuditService


class TestPricingDomain:
    def test_calculate_package_price_integer_vnd(self) -> None:
        p_even = calculate_package_price(400_000)
        assert p_even.total_vnd == 400_000
        assert p_even.deposit_50_vnd == 200_000
        assert p_even.remaining_50_vnd == 200_000
        assert isinstance(p_even.deposit_50_vnd, int)
        assert isinstance(p_even.remaining_50_vnd, int)

        p_odd = calculate_package_price(400_001)
        assert p_odd.deposit_50_vnd == 200_000
        assert p_odd.remaining_50_vnd == 200_001
        assert p_odd.deposit_50_vnd + p_odd.remaining_50_vnd == p_odd.total_vnd

    @pytest.mark.parametrize("bad_amount", [0, -1, -500_000])
    def test_calculate_package_price_rejects_non_positive(self, bad_amount: int) -> None:
        with pytest.raises(ValueError, match="lớn hơn 0"):
            calculate_package_price(bad_amount)

    def test_calculate_refund_amount_boundaries(self) -> None:
        check_in = datetime(2026, 12, 14, 12, 0, 0, tzinfo=VN_TZ)
        deposit = 200_000

        # >= 24h00 -> hoàn 100% cọc
        assert calculate_refund_amount(deposit, datetime(2026, 12, 13, 12, 0, 0, tzinfo=VN_TZ), check_in) == 200_000
        assert calculate_refund_amount(deposit, datetime(2026, 12, 13, 11, 59, 0, tzinfo=VN_TZ), check_in) == 200_000

        # 12h00 <= diff < 24h00 -> hoàn 50% cọc
        assert calculate_refund_amount(deposit, datetime(2026, 12, 13, 12, 0, 1, tzinfo=VN_TZ), check_in) == 100_000
        assert calculate_refund_amount(deposit, datetime(2026, 12, 14, 0, 0, 0, tzinfo=VN_TZ), check_in) == 100_000

        # < 12h00 -> hoàn 0%
        assert calculate_refund_amount(deposit, datetime(2026, 12, 14, 0, 0, 1, tzinfo=VN_TZ), check_in) == 0
        assert calculate_refund_amount(deposit, datetime(2026, 12, 14, 13, 0, 0, tzinfo=VN_TZ), check_in) == 0

    def test_calculate_refund_no_show_owner_fault_and_utc_input(self) -> None:
        check_in = datetime(2026, 12, 14, 12, 0, 0, tzinfo=VN_TZ)
        # NO_SHOW -> 0
        assert (
            calculate_refund_amount(
                200_000,
                datetime(2026, 12, 10, 12, 0, 0, tzinfo=VN_TZ),
                check_in,
                is_no_show=True,
            )
            == 0
        )
        # Chủ homestay hủy do sự cố -> hoàn 100% toàn bộ tiền đã trả
        assert (
            calculate_refund_amount(
                200_000,
                datetime(2026, 12, 14, 12, 5, 0, tzinfo=VN_TZ),
                check_in,
                is_owner_fault=True,
                total_paid_vnd=400_000,
            )
            == 400_000
        )
        # Quy đổi UTC -> VN_TZ: 2026-12-13 05:00Z == 2026-12-13 12:00+07:00 (đúng 24h)
        assert (
            calculate_refund_amount(
                200_000,
                datetime(2026, 12, 13, 5, 0, 0, tzinfo=UTC),
                check_in,
            )
            == 200_000
        )


class TestScheduleDomain:
    def test_compute_stay_window_hourly_and_overnight(self) -> None:
        w3 = compute_stay_window("HOURLY_3H", date(2026, 12, 13), time(12, 0))
        assert w3.check_in_at == datetime(2026, 12, 13, 12, 0, tzinfo=VN_TZ)
        assert w3.check_out_at == datetime(2026, 12, 13, 15, 0, tzinfo=VN_TZ)
        assert w3.buffer_end_at == datetime(2026, 12, 13, 15, 15, tzinfo=VN_TZ)
        assert w3.code_deliver_at == datetime(2026, 12, 13, 11, 45, tzinfo=VN_TZ)

        # Vắt qua ngày: 18:00 + 6h -> 00:00 hôm sau + 15p đệm
        w6 = compute_stay_window("HOURLY_6H", date(2026, 12, 13), time(18, 0))
        assert w6.check_out_at == datetime(2026, 12, 14, 0, 0, tzinfo=VN_TZ)
        assert w6.buffer_end_at == datetime(2026, 12, 14, 0, 15, tzinfo=VN_TZ)

        # 12h qua ngày
        w12 = compute_stay_window("HOURLY_12H", date(2026, 12, 13), time(20, 0))
        assert w12.check_out_at == datetime(2026, 12, 14, 8, 0, tzinfo=VN_TZ)
        assert w12.buffer_end_at == datetime(2026, 12, 14, 8, 15, tzinfo=VN_TZ)

        # Qua đêm cố định 22:00 -> 11:00 hôm sau
        won = compute_stay_window("OVERNIGHT", date(2026, 12, 13), None)
        assert won.check_in_at == datetime(2026, 12, 13, 22, 0, tzinfo=VN_TZ)
        assert won.check_out_at == datetime(2026, 12, 14, 11, 0, tzinfo=VN_TZ)
        assert won.buffer_end_at == datetime(2026, 12, 14, 11, 15, tzinfo=VN_TZ)
        assert won.code_deliver_at == datetime(2026, 12, 13, 21, 45, tzinfo=VN_TZ)

    def test_compute_stay_window_validation(self) -> None:
        with pytest.raises(ValueError, match="không hợp lệ"):
            compute_stay_window("WEEKLY", date(2026, 12, 13), time(12, 0))
        with pytest.raises(ValueError, match="giờ nhận phòng"):
            compute_stay_window("HOURLY_3H", date(2026, 12, 13), None)

    def test_ensure_vn_tz_and_add_calendar_months(self) -> None:
        naive = datetime(2026, 12, 13, 10, 0)
        assert ensure_vn_tz(naive).tzinfo == VN_TZ

        utc_dt = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
        assert ensure_vn_tz(utc_dt) == datetime(2026, 12, 13, 10, 0, tzinfo=VN_TZ)

        leap = datetime(2024, 2, 29, 15, 0, tzinfo=VN_TZ)
        assert add_calendar_months(leap, 12) == datetime(2025, 2, 28, 15, 0, tzinfo=VN_TZ)
        assert add_calendar_months(leap, 48) == datetime(2028, 2, 29, 15, 0, tzinfo=VN_TZ)


class TestAgePolicyDomain:
    def test_is_adult_on_date_exact_and_underage(self) -> None:
        ref = datetime(2026, 12, 14, 10, 0, tzinfo=VN_TZ)
        assert is_adult_on_date(date(2008, 12, 14), ref) is True
        assert is_adult_on_date(date(2008, 12, 15), ref) is False
        assert is_adult_on_date(date(1995, 5, 20), ref) is True

    def test_is_adult_leap_year_and_utc_boundary(self) -> None:
        # Sinh 29/02/2008 -> chuẩn VN qua 28/02 mới tròn 18 tuổi (01/03/2026)
        dob_leap = date(2008, 2, 29)
        assert is_adult_on_date(dob_leap, datetime(2026, 2, 28, 23, 59, tzinfo=VN_TZ)) is False
        assert is_adult_on_date(dob_leap, datetime(2026, 3, 1, 0, 0, tzinfo=VN_TZ)) is True

        # 2026-12-13 18:00Z == 2026-12-14 01:00+07:00 (đã sang ngày 14/12 theo giờ VN)
        utc_evening = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
        assert is_adult_on_date(date(2008, 12, 14), utc_evening) is True


class TestAuditLogPinFilter:
    def test_assert_no_pin_digits_allows_safe_text_and_booking_code(self) -> None:
        AuditService.assert_no_pin_digits(None)
        AuditService.assert_no_pin_digits("")
        AuditService.assert_no_pin_digits("Khách xác nhận nhận phòng thủ công")
        AuditService.assert_no_pin_digits("Cấp mã cho lượt SH-261213-AB12C")

    @pytest.mark.parametrize(
        "unsafe_text",
        [
            "482915",
            "Mã cửa là 482915",
            "Xem mã PIN 001122 cho phòng P101",
        ],
    )
    def test_assert_no_pin_digits_blocks_six_digit_pin(self, unsafe_text: str) -> None:
        with pytest.raises(ValueError, match="Vi phạm bảo mật"):
            AuditService.assert_no_pin_digits(unsafe_text)

    def test_log_action_blocks_pin_before_touching_session(self) -> None:
        class _DummySession:
            def __init__(self) -> None:
                self.added = False

            def add(self, _obj: object) -> None:
                self.added = True

            def flush(self) -> None:
                pass

        sess = _DummySession()
        with pytest.raises(ValueError, match="Vi phạm bảo mật"):
            AuditService().log_action(
                sess,  # type: ignore[arg-type]
                actor_user_id=uuid.uuid4(),
                actor_role="MANAGER",
                action="TEMP_CODE_VIEWED",
                reference_type="LOST_ITEM_REQUEST",
                reference_code="LR-018",
                reason="PIN 482915",
                created_at=datetime(2026, 12, 14, 10, 0, tzinfo=VN_TZ),
            )
        assert sess.added is False
