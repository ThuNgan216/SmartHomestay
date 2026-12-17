# -*- coding: utf-8 -*-
"""Port cổng thanh toán (tạo phiên thanh toán & xác thực webhook)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class VerifiedPaymentWebhook:
    provider_name: str
    provider_txn_id: str
    intent_code: str
    booking_code: str
    reported_purpose: str
    amount_vnd: int
    provider_paid_at: datetime
    status: str  # SUCCEEDED | FAILED


class PaymentGatewayPort(Protocol):
    def create_checkout_url(self, intent_code: str, amount_vnd: int, purpose: str) -> str: ...
    def verify_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedPaymentWebhook: ...
