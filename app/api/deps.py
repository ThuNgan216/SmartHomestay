# -*- coding: utf-8 -*-
"""RbacPermissionGuard: Kiểm tra phiên đăng nhập Cookie và phân quyền RBAC 4 vai trò."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_db
from app.services.auth_service import SESSION_COOKIE_NAME, AuthService


def get_optional_current_user(
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> User | None:
    uid = AuthService.verify_session_token(session_cookie)
    if uid is None:
        return None
    user = db.get(User, uid)
    if user is None or not user.is_active:
        return None
    return user


def require_authenticated(user: User | None = Depends(get_optional_current_user)) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "AUTH_REQUIRED_WITH_RETURN_CONTEXT",
                "message_vi": "Vui lòng đăng nhập hoặc đăng ký tài khoản để tiếp tục đặt phòng.",
                "details": {},
            },
        )
    return user


def require_role(*allowed_roles: str) -> Callable[[User], User]:
    def _dep(user: User = Depends(require_authenticated)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "FORBIDDEN_ROLE",
                    "message_vi": "Tài khoản của bạn không có quyền thực hiện thao tác này.",
                    "details": {"required_roles": list(allowed_roles)},
                },
            )
        return user

    return _dep


def require_permission(perm_code: str) -> Callable[[User], User]:
    def _dep(user: User = Depends(require_authenticated)) -> User:
        if perm_code not in (user.permissions_json or []):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error_code": "FORBIDDEN_PERMISSION",
                    "message_vi": f"Thiếu quyền chi tiết '{perm_code}' để thực hiện thao tác này.",
                    "details": {"required_permission": perm_code},
                },
            )
        return user

    return _dep
