# -*- coding: utf-8 -*-
"""Kiểm thử gửi Email SMTP thật (mock socket smtplib.SMTP)."""

from __future__ import annotations

import smtplib

import pytest

from app.adapters import email_smtp
from app.config import get_settings


def test_send_otp_and_checkin_pin_via_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "homestay@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-16ch")
    get_settings.cache_clear()

    sent_messages: list = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 15) -> None:
            self.host = host
            self.port = port
            self.tls = False
            self.logged_in = False

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *args) -> None:
            return None

        def starttls(self) -> None:
            self.tls = True

        def login(self, user: str, pwd: str) -> None:
            assert user == "homestay@gmail.com"
            assert pwd == "app-password-16ch"
            self.logged_in = True

        def send_message(self, msg) -> None:
            assert self.tls is True and self.logged_in is True
            sent_messages.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    email_smtp.send_otp_email(to_email="guest@example.com", otp_code="123456", booking_code="SH-TEST01")
    email_smtp.send_checkin_pin_email(
        to_email="guest@example.com",
        booking_code="SH-TEST01",
        pin="654321",
        room_code="P101",
        check_in_label="14:00 (20/12/2026)",
    )

    assert len(sent_messages) == 2
    assert "123456" in sent_messages[0].get_body(preferencelist=("plain",)).get_content()
    assert "654321" in sent_messages[1].get_body(preferencelist=("plain",)).get_content()
    assert sent_messages[0]["To"] == "guest@example.com"

    get_settings.cache_clear()
