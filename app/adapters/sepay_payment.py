# -*- coding: utf-8 -*-
"""Adapter thanh toán chuyển khoản VietQR và webhook SePay."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import unicodedata
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import VN_TZ, get_settings
from app.db.models import Booking, PaymentIntent
from app.ports.payment_gateway import VerifiedPaymentWebhook

_MAX_WEBHOOK_CLOCK_SKEW_SECONDS = 300
_ALLOWED_AUTH_MODES = {"hmac_sha256", "api_key"}


class SePayWebhookAuthenticationError(ValueError):
    """Lỗi xác thực hoặc chống phát lại webhook SePay."""


class SePayWebhookPayloadError(ValueError):
    """Payload webhook SePay không đủ dữ liệu để đối chiếu giao dịch."""


def _to_ascii_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(char for char in normalized if not unicodedata.combining(char))


def build_sepay_vietqr_url(*, intent_code: str, amount_vnd: int) -> str | None:
    """Tạo QR động điền sẵn số tiền và mã lệnh thu từ máy chủ."""
    settings = get_settings()
    if not settings.is_sepay_configured:
        return None
    if amount_vnd <= 0:
        raise ValueError("INVALID_PAYMENT_AMOUNT")
    params = {
        "acc": settings.sepay_account_number,
        "bank": settings.sepay_bank_code,
        "amount": str(int(amount_vnd)),
        "des": intent_code,
        "template": "compact",
    }
    if settings.sepay_account_name:
        params["showinfo"] = "true"
        params["holder"] = _to_ascii_name(settings.sepay_account_name)
    return f"https://vietqr.app/img?{urlencode(params)}"


class SePayPaymentAdapter:
    """Sinh QR chuyển khoản, xác thực HMAC rồi ánh xạ giao dịch vào PaymentIntent."""

    def create_checkout_url(self, intent_code: str, amount_vnd: int, purpose: str) -> str:
        del purpose  # QR dùng mã lệnh thu duy nhất; mục đích được đối chiếu từ cơ sở dữ liệu.
        url = build_sepay_vietqr_url(intent_code=intent_code, amount_vnd=amount_vnd)
        if url is None:
            raise ValueError("SEPAY_NOT_CONFIGURED")
        return url

    def checkout_metadata(self, intent_code: str, amount_vnd: int) -> dict[str, str | int]:
        """Thông tin hiển thị trên trang thanh toán sau khi tạo QR động."""
        settings = get_settings()
        qr_url = build_sepay_vietqr_url(intent_code=intent_code, amount_vnd=amount_vnd)
        if qr_url is None:
            raise ValueError("SEPAY_NOT_CONFIGURED")
        return {
            "vietqr_url": qr_url,
            "bank_code": settings.sepay_bank_code,
            "account_number": settings.sepay_account_number,
            "account_name": settings.sepay_account_name,
        }

    @staticmethod
    def verify_webhook_auth(
        headers: Mapping[str, str], raw_body: bytes, *, now_epoch: int | None = None
    ) -> None:
        settings = get_settings()
        if settings.sepay_webhook_auth_mode not in _ALLOWED_AUTH_MODES:
            raise SePayWebhookAuthenticationError("SEPAY_NOT_CONFIGURED")

        normalized_headers = {key.lower(): value.strip() for key, value in headers.items()}
        if settings.sepay_webhook_auth_mode == "hmac_sha256":
            secret = settings.sepay_webhook_hmac_secret
            signature = normalized_headers.get("x-sepay-signature", "")
            timestamp = normalized_headers.get("x-sepay-timestamp", "")
            try:
                timestamp_seconds = int(timestamp)
            except (TypeError, ValueError) as exc:
                raise SePayWebhookAuthenticationError("INVALID_WEBHOOK_SIGNATURE") from exc
            current_seconds = int(time.time()) if now_epoch is None else int(now_epoch)
            if abs(current_seconds - timestamp_seconds) > _MAX_WEBHOOK_CLOCK_SKEW_SECONDS:
                raise SePayWebhookAuthenticationError("STALE_WEBHOOK_TIMESTAMP")
            if not secret or not signature.startswith("sha256="):
                raise SePayWebhookAuthenticationError("INVALID_WEBHOOK_SIGNATURE")
            signed_payload = timestamp.encode("ascii") + b"." + raw_body
            digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
            expected = f"sha256={digest}"
            if not hmac.compare_digest(signature, expected):
                raise SePayWebhookAuthenticationError("INVALID_WEBHOOK_SIGNATURE")
            return

        expected_key = settings.sepay_webhook_api_key
        authorization = normalized_headers.get("authorization", "")
        prefix, _, provided_key = authorization.partition(" ")
        if not expected_key or prefix.lower() not in {"apikey", "bearer"}:
            raise SePayWebhookAuthenticationError("INVALID_WEBHOOK_SIGNATURE")
        if not provided_key or not hmac.compare_digest(provided_key.strip(), expected_key):
            raise SePayWebhookAuthenticationError("INVALID_WEBHOOK_SIGNATURE")

    @staticmethod
    def _parse_transaction_date(raw_dt: object) -> datetime:
        if not isinstance(raw_dt, str) or not raw_dt.strip():
            raise SePayWebhookPayloadError("MISSING_TRANSACTION_DATE")
        value = raw_dt.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            except ValueError as exc:
                raise SePayWebhookPayloadError("INVALID_TRANSACTION_DATE") from exc
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=VN_TZ)
        return parsed.astimezone(VN_TZ)

    @staticmethod
    def _parse_amount(raw_amount: object) -> int:
        if isinstance(raw_amount, bool) or raw_amount is None:
            raise SePayWebhookPayloadError("INVALID_TRANSFER_AMOUNT")
        try:
            amount = Decimal(str(raw_amount))
        except (InvalidOperation, ValueError) as exc:
            raise SePayWebhookPayloadError("INVALID_TRANSFER_AMOUNT") from exc
        if not amount.is_finite() or amount != amount.to_integral_value() or amount <= 0:
            raise SePayWebhookPayloadError("INVALID_TRANSFER_AMOUNT")
        return int(amount)

    @staticmethod
    def _find_matching_intent(
        db: Session, *, code_field: str, content_field: str
    ) -> PaymentIntent | None:
        raw_text = f"{code_field} {content_field}".upper()
        exact_match = re.search(r"(?:INT-(?:DEP|REM)-|EXT-)[A-Z0-9-]+", raw_text)
        if exact_match:
            candidate = exact_match.group(0).strip("-")
            intent = db.scalar(select(PaymentIntent).where(PaymentIntent.intent_code == candidate))
            if intent is not None:
                return intent

        # Một số ngân hàng bỏ dấu gạch nối khỏi nội dung chuyển khoản.
        compact_text = re.sub(r"[^A-Z0-9]", "", raw_text)
        intents = db.scalars(select(PaymentIntent)).all()
        for intent in sorted(intents, key=lambda row: len(row.intent_code), reverse=True):
            compact_code = re.sub(r"[^A-Z0-9]", "", intent.intent_code.upper())
            if compact_code and compact_code in compact_text:
                return intent
        return None

    def parse_and_verify_webhook(
        self, db: Session, headers: Mapping[str, str], raw_body: bytes
    ) -> VerifiedPaymentWebhook | None:
        self.verify_webhook_auth(headers, raw_body)
        try:
            data = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SePayWebhookPayloadError("INVALID_JSON_PAYLOAD") from exc
        if not isinstance(data, dict):
            raise SePayWebhookPayloadError("INVALID_JSON_PAYLOAD")

        # Chỉ giao dịch tiền vào mới có thể xác nhận lệnh thu.
        if str(data.get("transferType", "")).strip().lower() != "in":
            return None
        settings = get_settings()
        account_number = str(data.get("accountNumber") or "").strip()
        if account_number != settings.sepay_account_number:
            return None

        txn_id = str(data.get("id") or "").strip()
        if not txn_id:
            raise SePayWebhookPayloadError("MISSING_SEPAY_TXN_ID")
        amount_vnd = self._parse_amount(data.get("transferAmount"))
        paid_at = self._parse_transaction_date(data.get("transactionDate"))
        code_field = str(data.get("code") or "")
        content_field = str(data.get("content") or data.get("description") or "")
        intent = self._find_matching_intent(db, code_field=code_field, content_field=content_field)
        if intent is None:
            return None

        booking = db.get(Booking, intent.booking_id)
        if booking is None:
            return None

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
