# -*- coding: utf-8 -*-
"""Mã hóa riêng số CCCD bằng AES-256-GCM trước khi lưu vào cơ sở dữ liệu."""

from __future__ import annotations

import base64
import os
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

TOKEN_PREFIX = "cccd:v1:"


def _get_cccd_key() -> bytes:
    key_hex = get_settings().cccd_encryption_key_hex.strip()
    try:
        key = bytes.fromhex(key_hex)
    except ValueError as exc:
        raise ValueError("CCCD_ENCRYPTION_KEY_HEX phải là chuỗi hex hợp lệ.") from exc
    if len(key) != 32:
        raise ValueError("CCCD_ENCRYPTION_KEY_HEX phải có đúng 32 bytes (64 ký tự hex).")
    return key


def encrypt_document_number(document_number: str, *, booking_id: uuid.UUID) -> str:
    """Mã hóa số CCCD, ràng buộc ciphertext với lượt đặt bằng AAD."""
    value = document_number.strip()
    if not value:
        raise ValueError("Số CCCD không được để trống.")
    nonce = os.urandom(12)
    aad = b"smart-homestay:cccd:v1:" + booking_id.bytes
    ciphertext = AESGCM(_get_cccd_key()).encrypt(nonce, value.encode("ascii"), aad)
    payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return TOKEN_PREFIX + payload


def decrypt_document_number(token: str, *, booking_id: uuid.UUID) -> str:
    """Giải mã nội bộ khi cần, với khóa riêng CCCD và đúng lượt đặt."""
    if not token.startswith(TOKEN_PREFIX):
        raise ValueError("Ciphertext CCCD không đúng phiên bản.")
    raw = base64.urlsafe_b64decode(token.removeprefix(TOKEN_PREFIX).encode("ascii"))
    if len(raw) < 12 + 16:
        raise ValueError("Ciphertext CCCD không hợp lệ.")
    nonce, ciphertext = raw[:12], raw[12:]
    aad = b"smart-homestay:cccd:v1:" + booking_id.bytes
    return AESGCM(_get_cccd_key()).decrypt(nonce, ciphertext, aad).decode("ascii")
