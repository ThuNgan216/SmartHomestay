# -*- coding: utf-8 -*-
"""Adapter cổng thanh toán giả lập có ký HMAC-SHA256 và xác thực Webhook."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import datetime

from app.config import VN_TZ, get_settings
from app.ports.payment_gateway import VerifiedPaymentWebhook


class MockPaymentGatewayAdapter:
    def create_checkout_url(self, intent_code: str, amount_vnd: int, purpose: str) -> str:
        return f"/sandbox/checkout/{intent_code}?amount={amount_vnd}&purpose={purpose}"

    @staticmethod
    def sign_payload(raw_body: bytes) -> str:
        secret = get_settings().payment_webhook_secret.encode("utf-8")
        return hmac.new(secret, raw_body, hashlib.sha256).hexdigest()

    def verify_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedPaymentWebhook:
        sig = headers.get("x-mock-signature") or headers.get("X-Mock-Signature") or ""
        expected = self.sign_payload(raw_body)
        if not hmac.compare_digest(sig, expected):
            raise ValueError("INVALID_WEBHOOK_SIGNATURE")

        data = json.loads(raw_body.decode("utf-8"))
        paid_at_str = data["provider_paid_at"]
        paid_at = datetime.fromisoformat(paid_at_str)
        if paid_at.tzinfo is None:
            paid_at = paid_at.replace(tzinfo=VN_TZ)

        return VerifiedPaymentWebhook(
            provider_name="mock",
            provider_txn_id=str(data["provider_txn_id"]),
            intent_code=str(data["intent_code"]),
            booking_code=str(data["booking_code"]),
            reported_purpose=str(data["reported_purpose"]),
            amount_vnd=int(data["amount_vnd"]),
            provider_paid_at=paid_at,
            status=str(data.get("status", "SUCCEEDED")),
        )
