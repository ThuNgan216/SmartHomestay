# -*- coding: utf-8 -*-
"""Kiểm tra định dạng bằng biểu thức chính quy (Regex) và dịch vụ OTP 6 số theo phiên."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar

from app.config import VN_TZ, get_settings

REGEX_FULL_NAME = re.compile(
    r"^[A-Za-z0-9ÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝàáâãèéêìíòóôõùúýĂăĐđĨĩŨũƠơƯưẠ-ỹ\s]{2,120}$"
)
REGEX_EMAIL = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
REGEX_VN_PHONE = re.compile(r"^(0|\+84)(3|5|7|8|9)[0-9]{8}$")
REGEX_PASSWORD = re.compile(r"^\S{12,100}$")
REGEX_OTP = re.compile(r"^[0-9]{6}$")


def normalize_contact(raw: str) -> str:
    return raw.strip().lower()


def normalize_vn_phone(raw: str) -> str:
    s = re.sub(r"[\s.-]+", "", raw.strip())
    if s.startswith("+84"):
        s = "0" + s[3:]
    return s


def validate_full_name(raw: str) -> str:
    cleaned = " ".join(raw.strip().split())
    if not REGEX_FULL_NAME.fullmatch(cleaned):
        raise ValueError("Họ và tên chỉ gồm chữ cái tiếng Việt và khoảng trắng (2–120 ký tự).")
    return cleaned


def validate_email(raw: str) -> str:
    cleaned = raw.strip().lower()
    if not REGEX_EMAIL.fullmatch(cleaned):
        raise ValueError("Email không đúng định dạng (ví dụ: ten@domain.com).")
    return cleaned


def validate_vn_phone(raw: str) -> str:
    cleaned = normalize_vn_phone(raw)
    if not REGEX_VN_PHONE.fullmatch(cleaned):
        raise ValueError("Số điện thoại Việt Nam không hợp lệ (gồm 10 số, bắt đầu bằng 03/05/07/08/09).")
    return cleaned


def detect_identifier(raw: str) -> tuple[str, str]:
    """Trả về ('email'|'phone', normalized_value) hoặc ném ValueError nếu không khớp regex."""
    s = raw.strip()
    if "@" in s:
        return "email", validate_email(s)
    return "phone", validate_vn_phone(s)


@dataclass
class _OtpEntry:
    code: str
    expires_at: datetime
    attempts: int = 0
    verified_until: datetime | None = None


class OtpService:
    """Kho OTP 6 số trong RAM cho luồng đăng ký SĐT và xác thực người nhận mã cửa."""

    _store: ClassVar[dict[tuple[str, str], _OtpEntry]] = {}

    @classmethod
    def send_otp(cls, *, scope: str, target: str, now: datetime | None = None) -> dict:
        now_vn = (now or datetime.now(tz=VN_TZ)).astimezone(VN_TZ)
        key = (scope, normalize_contact(target))
        code = f"{secrets.randbelow(1_000_000):06d}"
        cls._store[key] = _OtpEntry(
            code=code,
            expires_at=now_vn + timedelta(minutes=5),
            attempts=0,
            verified_until=None,
        )
        res: dict[str, str | int] = {
            "target": target,
            "expires_in_seconds": 300,
            "message_vi": f"Đã gửi mã OTP 6 số tới {target}.",
        }
        if get_settings().app_env != "production":
            res["demo_otp"] = code
        return res

    @classmethod
    def verify_otp(cls, *, scope: str, target: str, otp_code: str, now: datetime | None = None) -> bool:
        if not REGEX_OTP.fullmatch(otp_code.strip()):
            raise ValueError("Mã OTP phải gồm đúng 6 chữ số.")
        now_vn = (now or datetime.now(tz=VN_TZ)).astimezone(VN_TZ)
        key = (scope, normalize_contact(target))
        entry = cls._store.get(key)
        if entry is None or now_vn > entry.expires_at:
            raise ValueError("Mã OTP không tồn tại hoặc đã hết hạn. Vui lòng gửi lại mã mới.")
        if entry.attempts >= 5:
            raise ValueError("Bạn đã nhập sai OTP quá 5 lần. Vui lòng gửi lại mã mới.")
        if entry.code != otp_code.strip():
            entry.attempts += 1
            raise ValueError("Mã OTP không chính xác.")
        entry.verified_until = now_vn + timedelta(minutes=10)
        return True

    @classmethod
    def is_verified(cls, *, scope: str, target: str, now: datetime | None = None) -> bool:
        now_vn = (now or datetime.now(tz=VN_TZ)).astimezone(VN_TZ)
        key = (scope, normalize_contact(target))
        entry = cls._store.get(key)
        return bool(entry and entry.verified_until and now_vn <= entry.verified_until)

    @classmethod
    def consume_verified(cls, *, scope: str, target: str, now: datetime | None = None) -> bool:
        if not cls.is_verified(scope=scope, target=target, now=now):
            return False
        cls._store.pop((scope, normalize_contact(target)), None)
        return True
