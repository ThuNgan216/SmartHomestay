# -*- coding: utf-8 -*-
"""Cấu hình ứng dụng Smart Homestay và kiểm tra khóa cứng môi trường Production."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    test_postgres_dsn: str
    app_secret_key: str
    pin_encryption_key_hex: str
    cccd_encryption_key_hex: str
    payment_webhook_secret: str
    lock_webhook_secret: str
    cccd_provider: str
    payment_provider: str
    smartlock_provider: str
    notification_provider: str
    max_cccd_bytes: int
    cccd_processing_consent_version: str = "VNPT-EKYC-IMAGE-ID-12M-V2"
    worker_poll_interval_seconds: float = 5.0
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_from_name: str = "Smart Homestay"
    smtp_use_tls: bool = True
    sepay_bank_code: str = ""
    sepay_account_number: str = ""
    sepay_account_name: str = ""
    sepay_webhook_auth_mode: str = "hmac_sha256"
    sepay_webhook_hmac_secret: str = ""
    sepay_webhook_api_key: str = ""

    @property
    def is_smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_username and self.smtp_password)

    @property
    def is_sepay_configured(self) -> bool:
        if not (self.sepay_bank_code and self.sepay_account_number):
            return False
        if self.sepay_webhook_auth_mode == "hmac_sha256":
            return bool(self.sepay_webhook_hmac_secret)
        if self.sepay_webhook_auth_mode == "api_key":
            return bool(self.sepay_webhook_api_key)
        return False

    @property
    def is_sandbox_enabled(self) -> bool:
        """Chỉ bật sandbox khi thanh toán giả lập ở môi trường không production."""
        return self.app_env in ("development", "test", "staging") and self.payment_provider == "mock"

    def validate_startup_security(self) -> None:
        """Khóa cứng chặn mọi cấu hình giả lập khi chạy ở môi trường production."""
        if self.payment_provider not in {"mock", "sepay"}:
            raise RuntimeError("Lỗi cấu hình: PAYMENT_PROVIDER chỉ nhận 'mock' hoặc 'sepay'.")
        if self.payment_provider == "sepay":
            if self.sepay_webhook_auth_mode not in {"hmac_sha256", "api_key"}:
                raise RuntimeError(
                    "Lỗi cấu hình: SEPAY_WEBHOOK_AUTH_MODE chỉ nhận 'hmac_sha256' hoặc 'api_key'."
                )
            if not self.is_sepay_configured:
                raise RuntimeError(
                    "Lỗi cấu hình SePay: cần SEPAY_BANK_CODE, SEPAY_ACCOUNT_NUMBER và bí mật webhook theo phương thức đã chọn."
                )
        if self.app_env == "staging":
            if len(self.app_secret_key) < 32 or self.app_secret_key == "dev-only-secret-key-change-in-production-32bytes":
                raise RuntimeError("Lỗi cấu hình staging: APP_SECRET_KEY phải là khóa riêng dài tối thiểu 32 ký tự.")
            try:
                pin_key = bytes.fromhex(self.pin_encryption_key_hex)
            except ValueError as exc:
                raise RuntimeError("Lỗi cấu hình staging: PIN_ENCRYPTION_KEY_HEX phải là 64 ký tự hex.") from exc
            if len(pin_key) != 32 or self.pin_encryption_key_hex == "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff":
                raise RuntimeError("Lỗi cấu hình staging: PIN_ENCRYPTION_KEY_HEX phải là khóa riêng 32 byte.")
            try:
                cccd_key = bytes.fromhex(self.cccd_encryption_key_hex)
            except ValueError as exc:
                raise RuntimeError("Lỗi cấu hình staging: CCCD_ENCRYPTION_KEY_HEX phải là 64 ký tự hex.") from exc
            if len(cccd_key) != 32 or self.cccd_encryption_key_hex == DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX:
                raise RuntimeError("Lỗi cấu hình staging: CCCD_ENCRYPTION_KEY_HEX phải là khóa riêng 32 byte.")
            for name, value in (
                ("PAYMENT_WEBHOOK_SECRET", self.payment_webhook_secret),
                ("LOCK_WEBHOOK_SECRET", self.lock_webhook_secret),
            ):
                if len(value) < 32 or value.startswith("dev-"):
                    raise RuntimeError(f"Lỗi cấu hình staging: {name} phải là bí mật riêng dài tối thiểu 32 ký tự.")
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
            if self.payment_provider != "sepay":
                raise RuntimeError(
                    "Lỗi bảo mật khởi động: Production bắt buộc dùng PAYMENT_PROVIDER=sepay."
                )
            if self.sepay_webhook_auth_mode != "hmac_sha256":
                raise RuntimeError(
                    "Lỗi bảo mật khởi động: Production bắt buộc xác thực webhook SePay bằng HMAC-SHA256."
                )
            try:
                cccd_key = bytes.fromhex(self.cccd_encryption_key_hex)
            except ValueError as exc:
                raise RuntimeError(
                    "Lỗi cấu hình production: CCCD_ENCRYPTION_KEY_HEX phải là 64 ký tự hex."
                ) from exc
            if len(cccd_key) != 32 or self.cccd_encryption_key_hex == DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX:
                raise RuntimeError(
                    "Lỗi cấu hình production: CCCD_ENCRYPTION_KEY_HEX phải là khóa AES 32 byte riêng."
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
        cccd_encryption_key_hex=os.getenv(
            "CCCD_ENCRYPTION_KEY_HEX", DEFAULT_DEV_CCCD_ENCRYPTION_KEY_HEX
        ),
        payment_webhook_secret=os.getenv("PAYMENT_WEBHOOK_SECRET", "dev-payment-webhook-hmac-secret"),
        lock_webhook_secret=os.getenv("LOCK_WEBHOOK_SECRET", "dev-lock-webhook-hmac-secret"),
        cccd_provider=os.getenv("CCCD_PROVIDER", "mock"),
        payment_provider=os.getenv("PAYMENT_PROVIDER", "mock"),
        smartlock_provider=os.getenv("SMARTLOCK_PROVIDER", "mock"),
        notification_provider=os.getenv("NOTIFICATION_PROVIDER", "mock"),
        max_cccd_bytes=int(os.getenv("MAX_CCCD_BYTES", str(4 * 1024 * 1024))),
        cccd_processing_consent_version=os.getenv(
            "CCCD_PROCESSING_CONSENT_VERSION", "VNPT-EKYC-IMAGE-ID-12M-V2"
        ).strip(),
        worker_poll_interval_seconds=float(os.getenv("WORKER_POLL_INTERVAL_SECONDS", "5.0")),
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        smtp_from_email=os.getenv("SMTP_FROM_EMAIL", "").strip(),
        smtp_from_name=os.getenv("SMTP_FROM_NAME", "Smart Homestay").strip() or "Smart Homestay",
        smtp_use_tls=os.getenv("SMTP_USE_TLS", "true").strip().lower() in ("1", "true", "yes"),
        sepay_bank_code=os.getenv("SEPAY_BANK_CODE", "").strip(),
        sepay_account_number=os.getenv("SEPAY_ACCOUNT_NUMBER", "").strip(),
        sepay_account_name=os.getenv("SEPAY_ACCOUNT_NAME", "").strip(),
        sepay_webhook_auth_mode=os.getenv("SEPAY_WEBHOOK_AUTH_MODE", "hmac_sha256").strip().lower(),
        sepay_webhook_hmac_secret=os.getenv("SEPAY_WEBHOOK_HMAC_SECRET", "").strip(),
        sepay_webhook_api_key=os.getenv("SEPAY_WEBHOOK_API_KEY", "").strip(),
    )
    s.validate_startup_security()
    return s
