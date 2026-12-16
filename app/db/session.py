# -*- coding: utf-8 -*-
"""Quản lý kết nối cơ sở dữ liệu PostgreSQL 16 & SQLite WAL (có retry SQLITE_BUSY cho bản demo)."""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, TypeVar

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

T = TypeVar("T")


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    is_sqlite = url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False, "timeout": 5.0} if is_sqlite else {}
    engine = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    return engine


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = build_engine()
    return _engine


def reset_engine_for_tests(database_url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = build_engine(database_url)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False
        )
    return _SessionLocal


@contextmanager
def db_session_scope() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def run_in_immediate_tx(session: Session, fn: Callable[[Session], T], max_retries: int = 4) -> T:
    """Thực thi giao dịch nguyên tử; tự động retry ngắn khi SQLite demo gặp SQLITE_BUSY."""
    is_sqlite = session.bind is not None and session.bind.dialect.name == "sqlite"
    attempt = 0
    while True:
        try:
            if is_sqlite:
                session.execute(text("BEGIN IMMEDIATE"))
            result = fn(session)
            session.commit()
            return result
        except OperationalError as exc:
            session.rollback()
            msg = str(exc).lower()
            if is_sqlite and ("locked" in msg or "busy" in msg) and attempt < max_retries:
                attempt += 1
                time.sleep(0.05 + random.uniform(0.02, 0.1))
                continue
            raise
        except Exception:
            session.rollback()
            raise
