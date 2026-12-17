# -*- coding: utf-8 -*-
"""Kho khởi tạo tập trung các Adapter (chỉ nạp Mock khi APP_ENV là development/test)."""

from __future__ import annotations

from dataclasses import dataclass

from app.adapters.mock.mock_clock import SimulatedClock, SystemClock
from app.adapters.mock.mock_lock import MockSmartLockAdapter
from app.adapters.mock.mock_notification import MockNotificationAdapter
from app.adapters.mock.mock_payment import MockPaymentGatewayAdapter
from app.adapters.ocr.rapidocr_cccd import RapidOcrCccdReaderAdapter
from app.config import get_settings


@dataclass
class AdapterContainer:
    clock: SimulatedClock | SystemClock
    cccd: RapidOcrCccdReaderAdapter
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
    clock = SimulatedClock() if settings.is_sandbox_enabled else SystemClock()
    _container = AdapterContainer(
        clock=clock,
        cccd=RapidOcrCccdReaderAdapter(),
        payment=MockPaymentGatewayAdapter(),
        lock=MockSmartLockAdapter(),
        notif=MockNotificationAdapter(),
    )
    return _container


def reset_adapters() -> AdapterContainer:
    global _container
    _container = None
    return get_adapters()
