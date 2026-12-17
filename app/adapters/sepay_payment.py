# -*- coding: utf-8 -*-
"""Adapter cổng thanh toán SePay (VietQR & Webhook API Key)."""

from __future__ import annotations

import hmac
import json
import re
from collections.abc import Mapping
from datetime import datetime
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import VN_TZ, get_settings
from app.db.models import Booking, PaymentIntent
from app.ports.payment_gateway import VerifiedPaymentWebhook

_INTENT_HYPHEN_RE = re.compile(r"INT-(?:DEP|REM)-[A-Z0-9-]+", re.IGNORECASE)


def build_sepay_vietqr_url(*, intent_code: str, amount_vnd: int) -> str | None:
    s = get_settings()
    if not s.is_sepay_configured:
        return None
    params = urlencode(
        {
            "acc": s.sepay_account_number,
            "bank": s.sepay_bank_code,
            "amount": int(amount_vnd),
            "des": intent_code,
        }
    )
    return f"https://qr.sepay.vn/img?{params}"


class SePayPaymentAdapter:
    """Xác thực Webhook SePay (Authorization: Apikey <KEY>) và đối chiếu PaymentIntent."""

    @staticmethod
    def verify_api_key(headers: Mapping[str, str]) -> None:
        expected = get_settings().sepay_webhook_api_key.strip()
        if not expected:
            raise ValueError("SEPAY_NOT_CONFIGURED")
        auth_hdr = headers.get("authorization") or headers.get("Authorization") or ""
        token = ""
        if auth_hdr.lower().startswith("apikey "):
            token = auth_hdr[7:].strip()
        elif auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()
        if not token or not hmac.compare_digest(token, expected):
            raise ValueError("INVALID_WEBHOOK_SIGNATURE")

    @staticmethod
    def _parse_transaction_date(raw_dt: str | None) -> datetime:
        if not raw_dt:
            return datetime.now(tz=VN_TZ)
        cleaned = raw_dt.strip().replace(" ", "T")
        try:
            dt = datetime.fromisoformat(cleaned)
        except ValueError:
            return datetime.now(tz=VN_TZ)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=VN_TZ)
        return dt.astimezone(VN_TZ)

    @staticmethod
    def _find_matching_intent(db: Session, *, code_field: str, content_field: str) -> PaymentIntent | None:
        raw_text = f"{code_field} {content_field}".upper()
        m = _INTENT_HYPHEN_RE.search(raw_text)
        if m:
            candidate = m.group(0).upper()
            intent = db.scalar(select(PaymentIntent).where(PaymentIntent.intent_code == candidate))
            if intent is not None:
                return intent

        # Dự phòng: nhiều ngân hàng xóa dấu '-' khi chuyển khoản -> so sánh chuỗi chữ-số
        compact_text = re.sub(r"[^A-Z0-9]", "", raw_text)
        open_intents = db.scalars(
            select(PaymentIntent).order_by(PaymentIntent.created_at.desc())
        ).all()
        for intent in open_intents:
            compact_code = re.sub(r"[^A-Z0-9]", "", intent.intent_code.upper())
            if compact_code and compact_code in compact_text:
                return intent
        return None

    def parse_and_verify_webhook(
        self, db: Session, headers: Mapping[str, str], raw_body: bytes
    ) -> VerifiedPaymentWebhook | None:
        self.verify_api_key(headers)
        data = json.loads(raw_body.decode("utf-8"))

        # Chỉ xử lý giao dịch tiền vào
        if str(data.get("transferType", "")).lower() != "in":
            return None

        txn_id = str(data.get("id") or data.get("referenceCode") or "").strip()
        if not txn_id:
            raise ValueError("MISSING_SEPAY_TXN_ID")

        amount_vnd = int(data.get("transferAmount", 0))
        if amount_vnd <= 0:
            return None

        code_field = str(data.get("code") or "")
        content_field = str(data.get("content") or data.get("description") or "")
        intent = self._find_matching_intent(db, code_field=code_field, content_field=content_field)
        if intent is None:
            return None

        booking = db.get(Booking, intent.booking_id)
        if booking is None:
            return None

        paid_at = self._parse_transaction_date(data.get("transactionDate"))
        return VerifiedPaymentWebhook(
            provider_name="sepay",
            provider_txn_id=f"SEPAY-{txn_id}",
            intent_code=intent.intent_code,
            booking_code=booking.booking_code,
            reported_purpose=intent.expected_purpose,
            amount_vnd=amount_vnd,
            provider_paid_at=paid_at,
            status="SUCCEEDED",
        )
