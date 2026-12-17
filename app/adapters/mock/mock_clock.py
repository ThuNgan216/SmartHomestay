# -*- coding: utf-8 -*-
"""Đồng hồ hệ thống (Production) và Đồng hồ tua nhanh SimulatedClock (Dev/Test)."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.config import VN_TZ


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=VN_TZ)


class SimulatedClock:
    """Đồng hồ giả lập dùng trong /sandbox và kiểm thử tự động."""

    def __init__(self, initial_time: datetime | None = None) -> None:
        self._current = initial_time.astimezone(VN_TZ) if initial_time else datetime.now(tz=VN_TZ)

    def now(self) -> datetime:
        return self._current

    def set_time(self, dt: datetime) -> datetime:
        self._current = dt.astimezone(VN_TZ) if dt.tzinfo else dt.replace(tzinfo=VN_TZ)
        return self._current

    def advance(self, minutes: int = 0, hours: int = 0, seconds: int = 0) -> datetime:
        self._current = self._current + timedelta(hours=hours, minutes=minutes, seconds=seconds)
        return self._current
