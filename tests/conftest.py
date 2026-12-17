# -*- coding: utf-8 -*-
"""Fixtures kiểm thử dùng chung cho Smart Homestay (SQLite WAL demo & reset môi trường)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.registry import reset_adapters
from app.cli import seed_demo_data
from app.config import VN_TZ, get_settings
from app.db.models import init_db_constraints
from app.db.session import db_session_scope, reset_engine_for_tests
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_homestay.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{db_file}")
    get_settings.cache_clear()

    engine = reset_engine_for_tests(f"sqlite+pysqlite:///{db_file}")
    init_db_constraints(engine)
    adapters = reset_adapters()
    adapters.clock.set_time(datetime(2026, 12, 13, 10, 0, tzinfo=VN_TZ))

    with db_session_scope() as session:
        seed_demo_data(session, include_samples=False)

    app = create_app()
    # Các luồng kiểm thử mặc định đại diện cho khách đã tick đồng ý xử lý ảnh.
    # Ca kiểm thử từ chối đồng ý sẽ ghi đè header thành chuỗi rỗng.
    with TestClient(
        app, headers={"X-CCCD-Consent-Version": get_settings().cccd_processing_consent_version}
    ) as c:
        yield c

    get_settings.cache_clear()
