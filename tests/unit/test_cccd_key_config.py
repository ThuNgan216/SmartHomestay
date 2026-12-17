# -*- coding: utf-8 -*-
"""Kiểm tra khóa mã hóa số CCCD khi khởi chạy production."""

from __future__ import annotations

import pytest

from app.config import DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX, get_settings


def _configure_production(monkeypatch: pytest.MonkeyPatch, cccd_key: str) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/db")
    monkeypatch.setenv("CCCD_PROVIDER", "vnpt_ekyc")
    monkeypatch.setenv("PAYMENT_PROVIDER", "sepay")
    monkeypatch.setenv("SMARTLOCK_PROVIDER", "manual")
    monkeypatch.setenv("NOTIFICATION_PROVIDER", "zalo_zbs_vnpt_sms")
    monkeypatch.setenv("CCCD_ENCRYPTION_KEY_HEX", cccd_key)
    get_settings.cache_clear()


def test_production_rejects_development_cccd_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_production(monkeypatch, DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX)
    with pytest.raises(RuntimeError, match="CCCD_ENCRYPTION_KEY_HEX"):
        get_settings()


def test_production_accepts_private_32_byte_cccd_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_production(monkeypatch, "0123456789abcdef" * 4)
    assert len(bytes.fromhex(get_settings().cccd_encryption_key_hex)) == 32
