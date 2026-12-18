# -*- coding: utf-8 -*-
"""API Đăng ký tài khoản Khách, Đăng nhập (khôi phục ngữ cảnh đặt phòng) và Đăng xuất."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.api.deps import require_authenticated
from app.config import get_settings
from app.db.models import User
from app.db.session import get_db
from app.services.auth_service import SESSION_COOKIE_NAME, AuthService, ReturnBookingContext
from app.services.otp_service import OtpService, detect_identifier, validate_vn_phone

router = APIRouter(prefix="/api/v1/auth", tags=["Xác thực & Tài khoản"])


class ReturnContextIn(BaseModel):
    room_id: str | None = None
    package_code: str | None = None
    check_in_date: str | None = None
    check_in_time: str | None = None


class RegisterGuestIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(default="", max_length=20)
    email_or_phone: str = Field(min_length=4, max_length=100)
    password: str = Field(min_length=12, max_length=100, pattern=r"^\S+$")
    require_phone_otp: bool = False
    return_booking_context: ReturnContextIn | None = None


class AuthOtpSendIn(BaseModel):
    target: str = Field(min_length=4, max_length=100)


class AuthOtpVerifyIn(BaseModel):
    target: str = Field(min_length=4, max_length=100)
    otp_code: str = Field(min_length=6, max_length=6)


class LoginIn(BaseModel):
    email_or_phone: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=1, max_length=100)
    return_booking_context: ReturnContextIn | None = None


def _set_session_cookie(response: Response, user: User) -> None:
    token = AuthService.create_session_token(user.id)
    is_prod = get_settings().app_env not in ("development", "test")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=86400,
    )


def _to_ctx(ctx_in: ReturnContextIn | None) -> ReturnBookingContext | None:
    if ctx_in is None:
        return None
    return ReturnBookingContext(
        room_id=ctx_in.room_id,
        package_code=ctx_in.package_code,
        check_in_date=ctx_in.check_in_date,
        check_in_time=ctx_in.check_in_time,
    )


@router.get("/check-availability")
def check_identifier_availability(
    identifier: str = Query(..., min_length=1, max_length=100),
    db: Session = Depends(get_db),
) -> dict:
    try:
        kind, normalized = detect_identifier(identifier)
    except ValueError as exc:
        return {"valid": False, "kind": None, "exists": False, "message_vi": str(exc)}

    existing = db.scalar(select(User).where(User.email_or_phone == normalized))
    if existing is None and kind == "phone":
        existing = db.scalar(select(User).where(User.phone == normalized, User.email_or_phone == normalized))

    exists = existing is not None
    if exists:
        msg = (
            "Email này đã được đăng ký. Vui lòng chuyển sang Đăng nhập."
            if kind == "email"
            else "Số điện thoại này đã được đăng ký. Vui lòng chuyển sang Đăng nhập."
        )
    else:
        msg = (
            "Email hợp lệ và có thể sử dụng."
            if kind == "email"
            else "Số điện thoại hợp lệ. Vui lòng xác thực mã OTP để hoàn tất đăng ký."
        )
    return {"valid": True, "kind": kind, "normalized": normalized, "exists": exists, "message_vi": msg}


@router.post("/otp/send")
def send_register_otp(body: AuthOtpSendIn, db: Session = Depends(get_db)) -> dict:
    try:
        phone_norm = validate_vn_phone(body.target)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": "INVALID_PHONE", "message_vi": str(exc), "details": {}},
        )
    existing = db.scalar(select(User).where(User.email_or_phone == phone_norm))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "EMAIL_OR_PHONE_EXISTS",
                "message_vi": "Số điện thoại này đã có tài khoản. Vui lòng chuyển sang Đăng nhập.",
                "details": {},
            },
        )
    now = get_adapters().clock.now()
    return OtpService.send_otp(scope="auth_register", target=phone_norm, now=now)


@router.post("/otp/verify")
def verify_register_otp(body: AuthOtpVerifyIn) -> dict:
    try:
        phone_norm = validate_vn_phone(body.target)
        now = get_adapters().clock.now()
        OtpService.verify_otp(scope="auth_register", target=phone_norm, otp_code=body.otp_code, now=now)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": "INVALID_OTP", "message_vi": str(exc), "details": {}},
        )
    return {"verified": True, "target": phone_norm, "message_vi": "Đã xác thực số điện thoại thành công."}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_guest(body: RegisterGuestIn, response: Response, db: Session = Depends(get_db)) -> dict:
    svc = AuthService()
    now = get_adapters().clock.now()
    try:
        user = svc.register_guest_account(
            db,
            full_name=body.full_name,
            phone=body.phone,
            email_or_phone=body.email_or_phone,
            password=body.password,
            require_phone_otp=body.require_phone_otp,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        if code == "EMAIL_OR_PHONE_EXISTS":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "EMAIL_OR_PHONE_EXISTS",
                    "message_vi": "Số điện thoại hoặc email này đã có tài khoản. Vui lòng chuyển sang Đăng nhập.",
                    "details": {},
                },
            )
        if code == "OTP_REQUIRED":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error_code": "OTP_REQUIRED",
                    "message_vi": "Vui lòng xác thực mã OTP gửi về số điện thoại trước khi đăng ký.",
                    "details": {},
                },
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": "INVALID_INPUT", "message_vi": code, "details": {}},
        )

    _set_session_cookie(response, user)
    redirect_to = AuthService.build_safe_return_redirect(_to_ctx(body.return_booking_context))
    return {
        "user": {
            "id": str(user.id),
            "full_name": user.full_name,
            "phone": user.phone,
            "role": user.role,
        },
        "redirect_to": redirect_to,
    }


@router.post("/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)) -> dict:
    svc = AuthService()
    try:
        user = svc.authenticate(db, email_or_phone=body.email_or_phone, password=body.password)
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "INVALID_CREDENTIALS",
                "message_vi": "Thông tin đăng nhập hoặc mật khẩu không đúng.",
                "details": {},
            },
        )

    _set_session_cookie(response, user)
    redirect_to = "/"
    if user.role == "GUEST":
        redirect_to = AuthService.build_safe_return_redirect(_to_ctx(body.return_booking_context))
    elif user.role == "HOUSEKEEPING_STAFF":
        redirect_to = "/staff/cleaning"
    elif user.role in ("OWNER", "MANAGER"):
        redirect_to = "/admin"
    return {
        "user": {
            "id": str(user.id),
            "full_name": user.full_name,
            "phone": user.phone,
            "role": user.role,
            "permissions": user.permissions_json,
        },
        "redirect_to": redirect_to,
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return {"message_vi": "Đã đăng xuất an toàn."}


@router.get("/me")
def get_me(user: User = Depends(require_authenticated)) -> dict:
    return {
        "id": str(user.id),
        "email_or_phone": user.email_or_phone,
        "full_name": user.full_name,
        "phone": user.phone,
        "role": user.role,
        "permissions": user.permissions_json,
        "debt_blocked": user.debt_blocked,
    }
