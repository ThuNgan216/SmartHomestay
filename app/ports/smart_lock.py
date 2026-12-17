# -*- coding: utf-8 -*-
"""Port điều khiển khóa thông minh (SYNCED / ACTIVATED / REVOKED & RTC)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class LockCapabilities:
    supports_remote_suspend_resume: bool
    has_onboard_rtc_expiry: bool


@dataclass(frozen=True)
class LockSyncResult:
    ok: bool
    provider_code_ref: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class VerifiedUnlockEvent:
    provider_event_id: str
    device_id: str
    pin: str
    occurred_at: datetime


class SmartLockPort(Protocol):
    capabilities: LockCapabilities

    def sync_code(
        self, device_id: str, pin: str, valid_from: datetime, valid_until: datetime
    ) -> LockSyncResult: ...

    def activate_code(self, device_id: str, provider_code_ref: str) -> bool: ...

    def revoke_code(self, device_id: str, provider_code_ref: str) -> bool: ...

    def verify_unlock_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedUnlockEvent: ...
