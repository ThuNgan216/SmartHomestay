# -*- coding: utf-8 -*-
"""Port đọc ngày sinh trên thẻ CCCD từ bộ đệm RAM."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class DobReadResult:
    readable: bool
    dob: date | None
    reason: str = ""


class CccdAgeReaderPort(Protocol):
    def read_dob_from_ram(self, image_bytes: bytearray, scenario_hint: str | None = None) -> DobReadResult: ...
