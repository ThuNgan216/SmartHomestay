# -*- coding: utf-8 -*-
"""Port đồng hồ hệ thống (SystemClock vs SimulatedClock chỉ bật ở dev/test)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class ClockPort(Protocol):
    def now(self) -> datetime: ...
