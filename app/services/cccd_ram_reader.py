# -*- coding: utf-8 -*-
"""Đọc luồng ảnh CCCD thuần trên bộ nhớ RAM (<= 4 MB, không UploadFile, không tệp tạm, không log)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.config import get_settings
from app.db.models import AgeVerificationRecord, Booking
from app.domain.age_policy import is_adult_on_date


class PayloadTooLargeError(Exception):
    pass


class InvalidImageFormatError(Exception):
    pass


@dataclass(frozen=True)
class AgeCheckOutput:
    status: str  # VERIFIED_ADULT | UNVERIFIED | REJECTED_UNDERAGE
    can_proceed_to_payment: bool
    message_vi: str


def _has_valid_image_magic(buf: bytearray) -> bool:
    if len(buf) < 12:
        return False
    is_jpeg = buf[:3] == b"\xff\xd8\xff"
    is_png = buf[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = buf[:4] == b"RIFF" and buf[8:12] == b"WEBP"
    return is_jpeg or is_png or is_webp


class CccdRamReaderService:
    async def read_stream_into_ram(self, request: Request) -> bytearray:
        max_bytes = get_settings().max_cccd_bytes
        content_len_hdr = request.headers.get("content-length")
        if content_len_hdr is not None:
            try:
                if int(content_len_hdr) > max_bytes:
                    raise PayloadTooLargeError("Ảnh CCCD vượt quá giới hạn 4 MB.")
            except ValueError:
                pass

        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > max_bytes:
                buf.clear()
                raise PayloadTooLargeError("Ảnh CCCD vượt quá giới hạn 4 MB.")
            buf.extend(chunk)
        return buf

    def verify_adult_from_ram_buffer(
        self,
        session: Session,
        *,
        booking: Booking,
        image_buf: bytearray,
        scenario_hint: str | None = None,
    ) -> AgeCheckOutput:
        adapters = get_adapters()
        now = adapters.clock.now()
        try:
            if not _has_valid_image_magic(image_buf):
                raise InvalidImageFormatError("Định dạng ảnh không hợp lệ (chỉ hỗ trợ JPEG, PNG hoặc WEBP).")

            # Chỉ cho phép scenario_hint giả lập khi APP_ENV là development/test
            hint = scenario_hint if get_settings().is_sandbox_enabled else None
            dob_res = adapters.cccd.read_dob_from_ram(image_buf, scenario_hint=hint)

            rec = session.scalar(
                select(AgeVerificationRecord).where(AgeVerificationRecord.booking_id == booking.id)
            )
            if rec is None:
                rec = AgeVerificationRecord(
                    booking_id=booking.id,
                    status="UNVERIFIED",
                    is_adult=None,
                    attempt_count=0,
                    checked_at=now,
                )
                session.add(rec)

            rec.attempt_count += 1
            rec.checked_at = now

            if not dob_res.readable or dob_res.dob is None:
                rec.status = "UNVERIFIED"
                rec.is_adult = None
                booking.age_check_status = "UNVERIFIED"
                session.flush()
                return AgeCheckOutput(
                    status="UNVERIFIED",
                    can_proceed_to_payment=False,
                    message_vi=dob_res.reason or "Ảnh mờ hoặc không đọc được ngày sinh. Vui lòng quét lại CCCD.",
                )

            adult = is_adult_on_date(dob_res.dob, now)
            if not adult:
                rec.status = "REJECTED_UNDERAGE"
                rec.is_adult = False
                booking.age_check_status = "REJECTED_UNDERAGE"
                booking.lifecycle_status = "STOPPED_UNDERAGE"
                session.flush()
                return AgeCheckOutput(
                    status="REJECTED_UNDERAGE",
                    can_proceed_to_payment=False,
                    message_vi="Khách chưa đủ 18 tuổi tại thời điểm đặt phòng. Lượt đặt đã được dừng.",
                )

            rec.status = "VERIFIED_ADULT"
            rec.is_adult = True
            booking.age_check_status = "VERIFIED_ADULT"
            session.flush()
            return AgeCheckOutput(
                status="VERIFIED_ADULT",
                can_proceed_to_payment=True,
                message_vi="Đã xác minh đủ 18 tuổi hợp lệ. Bạn có thể bắt đầu thanh toán tiền cọc 50%.",
            )
        finally:
            # Xóa trắng bộ nhớ đệm ảnh CCCD ngay lập tức, không bao giờ ghi ra đĩa hay log
            image_buf.clear()
