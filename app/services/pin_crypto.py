# -*- coding: utf-8 -*-
"""Tiện ích mã hóa AES-256-GCM và băm SHA-256 cho mã cửa 6 chữ số (PIN)."""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings


def _get_aes_key() -> bytes:
    key_hex = get_settings().pin_encryption_key_hex.strip()
    raw = bytes.fromhex(key_hex)
    if len(raw) != 32:
        raise ValueError("PIN_ENCRYPTION_KEY_HEX phải có đúng 32 bytes (64 ký tự hex).")
    return raw


def encrypt_pin(pin: str) -> str:
    aes = AESGCM(_get_aes_key())
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, pin.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_pin(token: str) -> str:
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    aes = AESGCM(_get_aes_key())
    return aes.decrypt(nonce, ct, None).decode("utf-8")


def hash_pin(pin: str) -> str:
    secret = get_settings().app_secret_key.encode("utf-8")
    return hashlib.sha256(secret + b":" + pin.encode("utf-8")).hexdigest()
