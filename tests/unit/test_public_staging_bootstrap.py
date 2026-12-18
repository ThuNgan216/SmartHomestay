from __future__ import annotations

from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.api.auth_routes import _set_session_cookie
from app.cli import seed_demo_data
from app.config import get_settings
from app.db.models import HouseRuleVersion, Room, User, init_db_constraints


def test_public_bootstrap_omits_known_demo_accounts(tmp_path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'public_bootstrap.db'}")
    init_db_constraints(engine)

    with Session(engine) as session:
        seed_demo_data(session, include_samples=False, include_demo_accounts=False)

        assert session.scalar(select(User).where(User.email_or_phone == "owner@smarthomestay.vn")) is None
        assert session.scalar(select(User).where(User.email_or_phone == "manager@smarthomestay.vn")) is None
        assert session.scalar(select(User).where(User.email_or_phone == "staff@smarthomestay.vn")) is None
        assert session.scalar(select(User).where(User.email_or_phone == "0987654321")) is None

        system_actor = session.scalar(select(User))
        assert system_actor is not None
        assert system_actor.is_active is False
        assert system_actor.permissions_json == []
        assert session.scalar(select(func.count()).select_from(Room)) == 3
        rule = session.scalar(select(HouseRuleVersion))
        assert rule is not None
        assert rule.created_by_user_id == system_actor.id

    engine.dispose()


def test_staging_mock_payment_exposes_sandbox_only_for_demo(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("PAYMENT_PROVIDER", "mock")
    _set_staging_secrets(monkeypatch)
    get_settings.cache_clear()
    try:
        assert get_settings().is_sandbox_enabled is True
    finally:
        get_settings.cache_clear()


def test_staging_session_cookie_uses_secure_flag(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("PAYMENT_PROVIDER", "mock")
    _set_staging_secrets(monkeypatch)
    get_settings.cache_clear()
    try:
        response = Response()
        user = User(id=uuid4())
        _set_session_cookie(response, user)
        assert "; HttpOnly; Max-Age=86400; Path=/; SameSite=lax; Secure" in response.headers["set-cookie"]
    finally:
        get_settings.cache_clear()


def _set_staging_secrets(monkeypatch) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", "stage-session-key-not-used-in-production-123456")
    monkeypatch.setenv("PIN_ENCRYPTION_KEY_HEX", "12" * 32)
    monkeypatch.setenv("CCCD_ENCRYPTION_KEY_HEX", "34" * 32)
    monkeypatch.setenv("PAYMENT_WEBHOOK_SECRET", "stage-payment-hook-secret-1234567890")
    monkeypatch.setenv("LOCK_WEBHOOK_SECRET", "stage-lock-hook-secret-1234567890")
