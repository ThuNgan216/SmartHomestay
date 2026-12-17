# -*- coding: utf-8 -*-
"""Dịch vụ Xác thực, Băm Argon2id, Nâng cấp bcrypt cũ, Phiên Cookie và Ngữ cảnh Đặt phòng."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode

import bcrypt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import VN_TZ, get_settings
from app.db.models import User
from app.domain.permissions import DEFAULT_PERMISSIONS_BY_ROLE, ROLE_GUEST
from app.services.audit_service import AuditService
from app.services.otp_service import (
    REGEX_PASSWORD,
    OtpService,
    detect_identifier,
    validate_full_name,
    validate_vn_phone,
)

SESSION_COOKIE_NAME = "smarthomestay_session"
PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19_456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
LEGACY_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")


@dataclass(frozen=True)
class ReturnBookingContext:
    room_id: str | None = None
    package_code: str | None = None
    check_in_date: str | None = None
    check_in_time: str | None = None


class AuthService:
    def __init__(self, audit: AuditService | None = None) -> None:
        self.audit = audit or AuditService()

    @staticmethod
    def hash_password(raw_password: str) -> str:
        if not REGEX_PASSWORD.fullmatch(raw_password):
            raise ValueError("Mật khẩu phải từ 12 đến 100 ký tự và không chứa khoảng trắng.")
        return PASSWORD_HASHER.hash(raw_password)

    @staticmethod
    def verify_password(raw_password: str, password_hash: str) -> bool:
        if password_hash.startswith("$argon2id$"):
            try:
                return PASSWORD_HASHER.verify(password_hash, raw_password)
            except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
                return False
        if password_hash.startswith(LEGACY_BCRYPT_PREFIXES):
            try:
                return bcrypt.checkpw(raw_password.encode("utf-8"), password_hash.encode("utf-8"))
            except (ValueError, TypeError):
                return False
        return False

    @staticmethod
    def password_hash_needs_upgrade(password_hash: str) -> bool:
        if password_hash.startswith("$argon2id$"):
            try:
                return PASSWORD_HASHER.check_needs_rehash(password_hash)
            except (VerificationError, InvalidHashError, ValueError):
                return False
        return password_hash.startswith(LEGACY_BCRYPT_PREFIXES)

    @staticmethod
    def create_session_token(user_id: uuid.UUID, ttl_seconds: int = 86400) -> str:
        payload = {"uid": str(user_id), "exp": int(time.time()) + ttl_seconds}
        raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
        secret = get_settings().app_secret_key.encode("utf-8")
        sig = hmac.new(secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{raw}.{sig}"

    @staticmethod
    def verify_session_token(token: str | None) -> uuid.UUID | None:
        if not token or "." not in token:
            return None
        try:
            raw, sig = token.split(".", 1)
            secret = get_settings().app_secret_key.encode("utf-8")
            expected = hmac.new(secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            return uuid.UUID(payload["uid"])
        except Exception:
            return None

    @staticmethod
    def build_safe_return_redirect(ctx: ReturnBookingContext | None) -> str:
        """Tạo đường dẫn nội bộ an toàn đưa khách quay lại đúng phòng, gói và khung giờ đã chọn."""
        if not ctx or not ctx.room_id:
            return "/"
        try:
            room_uuid = str(uuid.UUID(ctx.room_id))
        except ValueError:
            return "/"
        params: dict[str, str] = {}
        if ctx.package_code:
            params["package_code"] = ctx.package_code
        if ctx.check_in_date:
            params["check_in_date"] = ctx.check_in_date
        if ctx.check_in_time:
            params["check_in_time"] = ctx.check_in_time
        query = f"?{urlencode(params)}" if params else ""
        return f"/rooms/{room_uuid}{query}"

    def register_guest_account(
        self,
        session: Session,
        *,
        full_name: str,
        phone: str = "",
        email_or_phone: str,
        password: str,
        require_phone_otp: bool = False,
        now: datetime | None = None,
    ) -> User:
        clean_name = validate_full_name(full_name)
        id_kind, normalized_login = detect_identifier(email_or_phone)

        clean_phone = ""
        if phone and phone.strip():
            clean_phone = validate_vn_phone(phone)
        elif id_kind == "phone":
            clean_phone = normalized_login

        if not REGEX_PASSWORD.fullmatch(password):
            raise ValueError("Mật khẩu phải từ 12 đến 100 ký tự và không chứa khoảng trắng.")

        existing = session.scalar(select(User).where(User.email_or_phone == normalized_login))
        if existing is not None:
            raise ValueError("EMAIL_OR_PHONE_EXISTS")
        if clean_phone:
            existing_phone = session.scalar(select(User).where(User.phone == clean_phone, User.email_or_phone == clean_phone))
            if existing_phone is not None:
                raise ValueError("EMAIL_OR_PHONE_EXISTS")

        if require_phone_otp and id_kind == "phone":
            if not OtpService.consume_verified(scope="auth_register", target=normalized_login, now=now):
                raise ValueError("OTP_REQUIRED")

        ts = now or datetime.now(tz=VN_TZ)
        user = User(
            homestay_id=None,
            email_or_phone=normalized_login,
            full_name=clean_name,
            phone=clean_phone,
            password_hash=self.hash_password(password),
            role=ROLE_GUEST,
            permissions_json=list(DEFAULT_PERMISSIONS_BY_ROLE[ROLE_GUEST]),
            debt_blocked=False,
            is_active=True,
            created_at=ts,
        )
        session.add(user)
        session.flush()
        self.audit.log_action(
            session,
            actor_user_id=user.id,
            actor_role=ROLE_GUEST,
            action="GUEST_REGISTERED",
            reference_type="USER",
            reference_code=(user.phone or user.email_or_phone)[:40],
            created_at=ts,
        )
        return user

    def authenticate(self, session: Session, *, email_or_phone: str, password: str) -> User:
        normalized = email_or_phone.strip().lower()
        user = session.scalar(select(User).where(User.email_or_phone == normalized))
        if user is None or not user.is_active or not self.verify_password(password, user.password_hash):
            raise PermissionError("INVALID_CREDENTIALS")
        if self.password_hash_needs_upgrade(user.password_hash):
            # Mật khẩu cũ có thể ngắn hơn chính sách mới. Vẫn cho đăng nhập và nâng cấp hash
            # mà không buộc đổi mật khẩu hoặc làm mất quyền truy cập tài khoản hiện có.
            user.password_hash = PASSWORD_HASHER.hash(password)
            session.commit()
        return user
