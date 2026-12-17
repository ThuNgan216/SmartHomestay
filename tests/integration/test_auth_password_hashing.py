# -*- coding: utf-8 -*-
"""Kiểm thử băm Argon2id, quy tắc độ dài và nâng cấp hash bcrypt cũ."""

from __future__ import annotations

import bcrypt
from fastapi.testclient import TestClient

from app.db.models import User
from app.db.session import db_session_scope
from app.services.auth_service import AuthService


def test_new_passwords_use_argon2id_with_unique_salts() -> None:
    password = "Correct-Horse-2026"

    first_hash = AuthService.hash_password(password)
    second_hash = AuthService.hash_password(password)

    assert first_hash.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert second_hash.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert first_hash != second_hash
    assert AuthService.verify_password(password, first_hash)
    assert not AuthService.verify_password("Wrong-Horse-2026", first_hash)


def test_new_password_policy_requires_twelve_characters() -> None:
    try:
        AuthService.hash_password("Short7")
    except ValueError as exc:
        assert "12" in str(exc)
    else:
        raise AssertionError("Mật khẩu mới ngắn hơn 12 ký tự phải bị từ chối.")


def test_registration_api_rejects_password_shorter_than_twelve(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Khách Kiểm thử",
            "phone": "",
            "email_or_phone": "short-password@example.com",
            "password": "Short7",
        },
    )

    assert response.status_code == 422


def test_successful_login_upgrades_legacy_bcrypt_hash(client: TestClient) -> None:
    legacy_password = "Old@123"
    with db_session_scope() as db:
        user = db.query(User).filter(User.email_or_phone == "0987654321").one()
        user.password_hash = bcrypt.hashpw(legacy_password.encode(), bcrypt.gensalt(rounds=12)).decode()

    response = client.post(
        "/api/v1/auth/login",
        json={"email_or_phone": "0987654321", "password": legacy_password},
    )

    assert response.status_code == 200
    with db_session_scope() as db:
        user = db.query(User).filter(User.email_or_phone == "0987654321").one()
        assert user.password_hash.startswith("$argon2id$")
        assert AuthService.verify_password(legacy_password, user.password_hash)
