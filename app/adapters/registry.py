# -*- coding: utf-8 -*-
"""Kho khởi tạo tập trung các Adapter (chỉ nạp Mock khi APP_ENV là development/test)."""

from __future__ import annotations

from dataclasses import dataclass

from app.adapters.mock.mock_cccd import MockCccdAgeReaderAdapter
from app.adapters.mock.mock_clock import SimulatedClock, SystemClock
from app.adapters.mock.mock_lock import MockSmartLockAdapter
from app.adapters.mock.mock_notification import MockNotificationAdapter
from app.adapters.mock.mock_payment import MockPaymentGatewayAdapter
from app.config import get_settings


@dataclass
class AdapterContainer:
    clock: SimulatedClock | SystemClock
    cccd: MockCccdAgeReaderAdapter
    payment: MockPaymentGatewayAdapter
    lock: MockSmartLockAdapter
    notif: MockNotificationAdapter


_container: AdapterContainer | None = None


def get_adapters() -> AdapterContainer:
    global _container
    if _container is not None:
        return _container
    settings = get_settings()
    settings.validate_startup_security()
    if not settings.is_sandbox_enabled:
        raise RuntimeError(
            "Chưa cấu hình Adapter tích hợp thật cho môi trường production (tạm khóa để bảo vệ)."
        )
    _container = AdapterContainer(
        clock=SimulatedClock(),
        cccd=MockCccdAgeReaderAdapter(),
        payment=MockPaymentGatewayAdapter(),
        lock=MockSmartLockAdapter(),
        notif=MockNotificationAdapter(),
    )
    return _container


def reset_adapters() -> AdapterContainer:
    global _container
    _container = None
    return get_adapters()
