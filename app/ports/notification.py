# -*- coding: utf-8 -*-
"""Port gửi thông báo cho khách hàng và cảnh báo quản lý."""

from __future__ import annotations

from typing import Protocol


class NotificationPort(Protocol):
    def send_checkin_code(
        self, phone: str, booking_code: str, pin: str, *, idempotency_key: str | None = None
    ) -> None: ...
    def send_remaining_payment_prompt(
        self, phone: str, booking_code: str, amount_vnd: int, *, idempotency_key: str | None = None
    ) -> None: ...
    def notify_guest(
        self, phone: str, booking_code: str, message: str, *, idempotency_key: str | None = None
    ) -> None: ...
    def alert_manager(
        self, phone: str, issue_type: str, message: str, *, idempotency_key: str | None = None
    ) -> None: ...
