# -*- coding: utf-8 -*-
"""Adapter thông báo giả lập (Dev/Test only).

Nội dung thông báo đầy đủ chỉ giữ trong RAM (`self.sent`) để phục vụ kiểm thử.
Khi bật `MOCK_NOTIF_STORE_PATH`, tệp bền vững chỉ lưu khóa idempotency và
metadata tối thiểu không nhạy cảm (`kind`, `booking_code`, `recorded_at`);
tuyệt đối không ghi nội dung tin nhắn, số điện thoại, PIN cửa, CCCD hay hộ chiếu.

Lưu ý: Đây chỉ là bộ giả lập. Adapter thông báo thật trên production bắt buộc
phải hỗ trợ khóa idempotency hoặc API tra cứu trạng thái gửi phía nhà cung cấp;
không tuyên bố bảo đảm an toàn gửi lặp ở production khi chưa có adapter thật.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.config import VN_TZ


@dataclass(frozen=True)
class SentNotification:
    kind: str
    recipient: str
    booking_code: str
    message: str


class MockNotificationAdapter:
    def __init__(self, store_path: str | None = None) -> None:
        env_path = os.getenv("MOCK_NOTIF_STORE_PATH", "")
        self._store_path = Path(store_path) if store_path else (Path(env_path) if env_path else None)
        # Chỉ lưu nội dung thông báo trong RAM để phục vụ kiểm thử; không ghi ra đĩa.
        self.sent: list[SentNotification] = []
        # Kho khóa idempotency và metadata tối thiểu không nhạy cảm.
        self._idempotency_records: dict[str, dict[str, str]] = {}
        self._load_store()

    @property
    def idempotency_records(self) -> dict[str, dict[str, str]]:
        """Trả về bản sao metadata idempotency không nhạy cảm đã ghi nhận."""
        return {k: dict(v) for k, v in self._idempotency_records.items()}

    def _load_store(self) -> None:
        if self._store_path is None or not self._store_path.exists():
            return
        data = json.loads(self._store_path.read_text(encoding="utf-8"))
        raw_records = data.get("records", {})
        if isinstance(raw_records, dict):
            self._idempotency_records = {
                str(key): {
                    "kind": str(meta.get("kind", "")),
                    "booking_code": str(meta.get("booking_code", "")),
                    "recorded_at": str(meta.get("recorded_at", "")),
                }
                for key, meta in raw_records.items()
                if isinstance(meta, dict)
            }

    def _save_store(self) -> None:
        if self._store_path is None:
            return
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"records": self._idempotency_records}
        self._store_path.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )

    def clear(self) -> None:
        self.sent.clear()
        self._idempotency_records.clear()
        if self._store_path is not None and self._store_path.exists():
            self._store_path.unlink()

    def _record_once(self, notif: SentNotification, idempotency_key: str | None) -> None:
        if idempotency_key is not None:
            if idempotency_key in self._idempotency_records:
                return
            self._idempotency_records[idempotency_key] = {
                "kind": notif.kind,
                "booking_code": notif.booking_code,
                "recorded_at": datetime.now(VN_TZ).isoformat(),
            }
            self._save_store()
        self.sent.append(notif)

    def send_checkin_code(
        self, phone: str, booking_code: str, pin: str, *, idempotency_key: str | None = None
    ) -> None:
        self._record_once(
            SentNotification(
                kind="CHECKIN_CODE",
                recipient=phone,
                booking_code=booking_code,
                message=f"Ma check-in Smart Homestay cho luot {booking_code} la: {pin}",
            ),
            idempotency_key,
        )

    def send_remaining_payment_prompt(
        self, phone: str, booking_code: str, amount_vnd: int, *, idempotency_key: str | None = None
    ) -> None:
        self._record_once(
            SentNotification(
                kind="REMAINING_50_PROMPT",
                recipient=phone,
                booking_code=booking_code,
                message=f"Ban da check-in luot {booking_code}. Vui long thanh toan 50% con lai: {amount_vnd}d.",
            ),
            idempotency_key,
        )

    def alert_manager(
        self, phone: str, issue_type: str, message: str, *, idempotency_key: str | None = None
    ) -> None:
        self._record_once(
            SentNotification(
                kind=f"ALERT_{issue_type}",
                recipient=phone,
                booking_code="",
                message=message,
            ),
            idempotency_key,
        )

    def notify_guest(
        self, phone: str, booking_code: str, message: str, *, idempotency_key: str | None = None
    ) -> None:
        self._record_once(
            SentNotification(
                kind="GUEST_NOTICE",
                recipient=phone,
                booking_code=booking_code,
                message=message,
            ),
            idempotency_key,
        )
