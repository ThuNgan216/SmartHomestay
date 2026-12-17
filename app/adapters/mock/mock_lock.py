# -*- coding: utf-8 -*-
"""Adapter khóa cửa thông minh giả lập (hỗ trợ SYNCED/ACTIVATED/REVOKED, RTC hết hạn & mất mạng)."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from app.config import VN_TZ, get_settings
from app.ports.smart_lock import LockCapabilities, LockSyncResult, VerifiedUnlockEvent


@dataclass
class MockLockSlot:
    ref: str
    device_id: str
    pin: str
    valid_from: datetime
    valid_until: datetime
    activated: bool = False
    revoked: bool = False


class MockSmartLockAdapter:
    capabilities = LockCapabilities(supports_remote_suspend_resume=True, has_onboard_rtc_expiry=True)

    def __init__(self) -> None:
        self._slots_by_ref: dict[str, MockLockSlot] = {}
        self._offline_devices: set[str] = set()

    def reset_state(self) -> None:
        self._slots_by_ref.clear()
        self._offline_devices.clear()

    def set_network_online(self, device_id: str, online: bool) -> None:
        if online:
            self._offline_devices.discard(device_id)
        else:
            self._offline_devices.add(device_id)

    def is_online(self, device_id: str) -> bool:
        return device_id not in self._offline_devices

    def sync_code(
        self, device_id: str, pin: str, valid_from: datetime, valid_until: datetime
    ) -> LockSyncResult:
        if not self.is_online(device_id):
            return LockSyncResult(ok=False, error_message="LOCK_OFFLINE: Khóa mất kết nối WiFi/Gateway.")
        ref = f"mock-ref-{uuid.uuid4().hex[:10]}"
        self._slots_by_ref[ref] = MockLockSlot(
            ref=ref,
            device_id=device_id,
            pin=pin,
            valid_from=valid_from,
            valid_until=valid_until,
            activated=False,
            revoked=False,
        )
        return LockSyncResult(ok=True, provider_code_ref=ref)

    def activate_code(self, device_id: str, provider_code_ref: str) -> bool:
        if not self.is_online(device_id):
            return False
        slot = self._slots_by_ref.get(provider_code_ref)
        if slot is None or slot.revoked:
            return False
        slot.activated = True
        return True

    def revoke_code(self, device_id: str, provider_code_ref: str) -> bool:
        if not self.is_online(device_id):
            return False
        slot = self._slots_by_ref.get(provider_code_ref)
        if slot is None:
            return True
        slot.revoked = True
        return True

    def extend_code_validity(self, device_id: str, provider_code_ref: str, new_valid_until: datetime) -> bool:
        if not self.is_online(device_id):
            return False
        slot = self._slots_by_ref.get(provider_code_ref)
        if slot is None or slot.revoked:
            return False
        slot.valid_until = new_valid_until
        return True

    def try_unlock_rtc(self, device_id: str, pin: str, now: datetime) -> tuple[bool, str]:
        """
        Mô phỏng bàn phím ổ khóa vật lý kiểm tra mã PIN theo đồng hồ RTC nội bộ:
        - Chạy được kể cả khi khóa đang mất mạng WiFi.
        - Tự ngắt hiệu lực đúng valid_until (+15p sau trả phòng).
        """
        now_vn = now.astimezone(VN_TZ) if now.tzinfo else now.replace(tzinfo=VN_TZ)
        matching = [
            s for s in self._slots_by_ref.values() if s.device_id == device_id and s.pin == pin and not s.revoked
        ]
        if not matching:
            return False, "DENIED_WRONG_PIN"
        slot = matching[-1]
        if not slot.activated:
            return False, "DENIED_NOT_ACTIVATED"
        if now_vn < slot.valid_from or now_vn >= slot.valid_until:
            return False, "DENIED_EXPIRED_OR_TOO_EARLY"
        return True, "SUCCESS_BOOKING_PIN"

    @staticmethod
    def sign_unlock_payload(raw_body: bytes) -> str:
        secret = get_settings().lock_webhook_secret.encode("utf-8")
        return hmac.new(secret, raw_body, hashlib.sha256).hexdigest()

    def verify_unlock_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedUnlockEvent:
        sig = headers.get("x-lock-signature") or headers.get("X-Lock-Signature") or ""
        expected = self.sign_unlock_payload(raw_body)
        if not hmac.compare_digest(sig, expected):
            raise ValueError("INVALID_LOCK_SIGNATURE")
        data = json.loads(raw_body.decode("utf-8"))
        occ = datetime.fromisoformat(data["occurred_at"])
        if occ.tzinfo is None:
            occ = occ.replace(tzinfo=VN_TZ)
        return VerifiedUnlockEvent(
            provider_event_id=str(data["provider_event_id"]),
            device_id=str(data["device_id"]),
            pin=str(data["pin"]),
            occurred_at=occ,
        )
