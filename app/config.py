# -*- coding: utf-8 -*-
"""Cấu hình ứng dụng Smart Homestay và kiểm tra khóa cứng môi trường Production."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    test_postgres_dsn: str
    app_secret_key: str
    pin_encryption_key_hex: str
    payment_webhook_secret: str
    lock_webhook_secret: str
    cccd_provider: str
    payment_provider: str
    smartlock_provider: str
    notification_provider: str
    max_cccd_bytes: int
    worker_poll_interval_seconds: float = 5.0

    @property
    def is_sandbox_enabled(self) -> bool:
        """Chỉ bật /sandbox và adapter giả lập ở môi trường development hoặc test."""
        return self.app_env in ("development", "test")

    def validate_startup_security(self) -> None:
        """Khóa cứng chặn mọi cấu hình giả lập khi chạy ở môi trường production."""
        if self.app_env == "production":
            for name, val in [
                ("CCCD_PROVIDER", self.cccd_provider),
                ("PAYMENT_PROVIDER", self.payment_provider),
                ("SMARTLOCK_PROVIDER", self.smartlock_provider),
                ("NOTIFICATION_PROVIDER", self.notification_provider),
            ]:
                if val.lower() == "mock":
                    raise RuntimeError(
                        f"Lỗi bảo mật khởi động: Không được phép bật {name}=mock trong môi trường production."
                    )
            if "sqlite" in self.database_url.lower():
                raise RuntimeError(
                    "Lỗi bảo mật khởi động: Môi trường production bắt buộc sử dụng PostgreSQL."
                )


def _load_dotenv_if_present() -> None:
    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    _load_dotenv_if_present()
    s = Settings(
        app_env=os.getenv("APP_ENV", "development").strip().lower(),
        database_url=os.getenv("DATABASE_URL", "sqlite+pysqlite:///./smarthomestay_demo.db"),
        test_postgres_dsn=os.getenv("TEST_POSTGRES_DSN", ""),
        app_secret_key=os.getenv("APP_SECRET_KEY", "dev-only-secret-key-change-in-production-32bytes"),
        pin_encryption_key_hex=os.getenv(
            "PIN_ENCRYPTION_KEY_HEX",
            "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff",
        ),
        payment_webhook_secret=os.getenv("PAYMENT_WEBHOOK_SECRET", "dev-payment-webhook-hmac-secret"),
        lock_webhook_secret=os.getenv("LOCK_WEBHOOK_SECRET", "dev-lock-webhook-hmac-secret"),
        cccd_provider=os.getenv("CCCD_PROVIDER", "mock"),
        payment_provider=os.getenv("PAYMENT_PROVIDER", "mock"),
        smartlock_provider=os.getenv("SMARTLOCK_PROVIDER", "mock"),
        notification_provider=os.getenv("NOTIFICATION_PROVIDER", "mock"),
        max_cccd_bytes=int(os.getenv("MAX_CCCD_BYTES", str(4 * 1024 * 1024))),
        worker_poll_interval_seconds=float(os.getenv("WORKER_POLL_INTERVAL_SECONDS", "5.0")),
    )
    s.validate_startup_security()
    return s
