# -*- coding: utf-8 -*-
"""Điểm khởi chạy FastAPI cho Smart Homestay (chặn cứng /sandbox ở môi trường production)."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.adapters.registry import get_adapters
from app.api.admin_routes import router as admin_router
from app.api.auth_routes import router as auth_router
from app.api.public_routes import router as public_router
from app.api.staff_routes import router as staff_router
from app.api.webhook_routes import router as webhook_router
from app.config import get_settings
from app.db.models import init_db_constraints
from app.db.session import db_session_scope, get_engine
from app.services.job_scheduler_service import JobSchedulerService
from app.web.routes import router as web_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.validate_startup_security()
    init_db_constraints(get_engine())
    with db_session_scope() as db:
        JobSchedulerService().run_due_jobs(db, now=get_adapters().clock.now())

    async def _worker_loop() -> None:
        worker_logger = logging.getLogger("smarthomestay.worker")
        while True:
            await asyncio.sleep(settings.worker_poll_interval_seconds)
            try:
                with db_session_scope() as db:
                    JobSchedulerService().run_due_jobs(db, now=get_adapters().clock.now())
            except Exception as exc:
                worker_logger.error(
                    "Lỗi chu kỳ worker nền định kỳ: %s (đã ẩn chi tiết dữ liệu nhạy cảm).",
                    type(exc).__name__,
                )

    worker_task = asyncio.create_task(_worker_loop())
    try:
        yield
    finally:
        worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await worker_task


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_startup_security()

    app = FastAPI(
        title="Smart Homestay API & Web",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.mount("/static", StaticFiles(directory="app/web/static"), name="static")
    app.include_router(auth_router)
    app.include_router(public_router)
    app.include_router(staff_router)
    app.include_router(admin_router)
    app.include_router(webhook_router)
    app.include_router(web_router)

    # Chỉ mở /sandbox ở development, test hoặc staging dùng thanh toán giả lập.
    if settings.is_sandbox_enabled:
        from app.api.sandbox_routes import router as sandbox_router

        app.include_router(sandbox_router)

    return app


app = create_app()
