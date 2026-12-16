# -*- coding: utf-8 -*-
"""Dịch vụ ghi nhật ký thao tác (AuditLog) — tuyệt đối không lưu bất kỳ chữ số nào của mã cửa."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import AuditLog

_PIN_SIX_DIGITS_RE = re.compile(r"\b\d{6}\b")


class AuditService:
    @staticmethod
    def assert_no_pin_digits(text_val: str | None) -> None:
        """Ngăn chặn tuyệt đối việc ghi 6 chữ số mã cửa vào nhật ký thao tác."""
        if not text_val:
            return
        # Bỏ qua mã đặt phòng chuẩn SH-YYMMDD-XXXXX (có 6 chữ số ngày tháng) trước khi quét mã PIN 6 số
        sanitized = re.sub(r"\bSH-\d{6}-[A-Z0-9]+\b", "", text_val)
        if _PIN_SIX_DIGITS_RE.search(sanitized):
            raise ValueError("Vi phạm bảo mật: Không được phép ghi mã PIN 6 chữ số vào nhật ký thao tác.")

    def log_action(
        self,
        session: Session,
        *,
        actor_user_id: uuid.UUID | None,
        actor_role: str,
        action: str,
        reference_type: str,
        reference_code: str,
        created_at: datetime,
        access_code_id: uuid.UUID | None = None,
        reason: str | None = None,
    ) -> AuditLog:
        self.assert_no_pin_digits(reason)
        self.assert_no_pin_digits(reference_code)
        entry = AuditLog(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=action,
            reference_type=reference_type,
            reference_code=reference_code,
            access_code_id=access_code_id,
            reason=reason,
            created_at=created_at,
        )
        session.add(entry)
        session.flush()
        return entry
