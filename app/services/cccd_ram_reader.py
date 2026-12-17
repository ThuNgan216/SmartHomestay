# -*- coding: utf-8 -*-
"""Đọc luồng ảnh CCCD thuần trên bộ nhớ RAM (<= 4 MB, không UploadFile, không tệp tạm, không log)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.config import get_settings
from app.db.models import AgeVerificationRecord, Booking, StayGuest
from app.domain.age_policy import is_adult_on_date
from app.services.cccd_image_quality import ImageQualityError, assess_cccd_image
from app.services.document_crypto import encrypt_document_number


class PayloadTooLargeError(Exception):
    pass


class InvalidImageFormatError(Exception):
    pass


class CccdImageQualityError(Exception):
    def __init__(self, error_code: str, message_vi: str) -> None:
        super().__init__(message_vi)
        self.error_code = error_code
        self.message_vi = message_vi


@dataclass(frozen=True)
class AgeCheckOutput:
    status: str  # VERIFIED_ADULT | UNVERIFIED | REJECTED_UNDERAGE
    can_proceed_to_payment: bool
    message_vi: str
    extracted_info: dict[str, str] | None = None


def _normalize_document_number(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = re.sub(r"[\s-]", "", value.strip())
    return normalized if re.fullmatch(r"(?:[0-9]{9}|[0-9]{12})", normalized) else None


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
        consent_user_id: uuid.UUID | None = None,
        consent_version: str | None = None,
    ) -> AgeCheckOutput:
        adapters = get_adapters()
        now = adapters.clock.now()
        try:
            if not _has_valid_image_magic(image_buf):
                raise InvalidImageFormatError("Định dạng ảnh không hợp lệ (chỉ hỗ trợ JPEG, PNG hoặc WEBP).")

            # Chỉ cho phép scenario_hint giả lập khi APP_ENV là development/test
            hint = scenario_hint if get_settings().is_sandbox_enabled else None
            sandbox_scenarios = {"adult", "exact_18", "blurry", "underage"}
            is_sandbox_scenario = (hint or "").strip().lower() in sandbox_scenarios
            if not is_sandbox_scenario:
                try:
                    assess_cccd_image(image_buf)
                except ImageQualityError as exc:
                    if exc.error_code == "INVALID_IMAGE":
                        raise InvalidImageFormatError(exc.message_vi) from None
                    raise CccdImageQualityError(exc.error_code, exc.message_vi) from None
            dob_res = adapters.cccd.read_dob_from_ram(image_buf, scenario_hint=hint)
            document_number = _normalize_document_number(dob_res.document_number)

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
            rec.document_number_enc = None
            if consent_user_id is not None and consent_version is not None:
                rec.image_consent_at = now
                rec.image_consent_by_user_id = consent_user_id
                rec.image_consent_version = consent_version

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

            if document_number is None and not is_sandbox_scenario:
                rec.status = "UNVERIFIED"
                rec.is_adult = None
                booking.age_check_status = "UNVERIFIED"
                session.flush()
                return AgeCheckOutput(
                    status="UNVERIFIED",
                    can_proceed_to_payment=False,
                    message_vi="Không đọc được số CCCD. Vui lòng chụp lại rõ mặt trước thẻ.",
                )

            rec.status = "VERIFIED_ADULT"
            rec.is_adult = True
            enc_doc = None
            if document_number is not None:
                enc_doc = encrypt_document_number(document_number, booking_id=booking.id)
                if consent_user_id is not None and consent_version is not None:
                    rec.document_number_enc = enc_doc

            # Lưu thông tin cá nhân đã trích xuất từ CCCD vào hồ sơ người ở (không lưu ảnh)
            if document_number is not None and enc_doc is not None and not is_sandbox_scenario:
                primary_guest = session.scalar(
                    select(StayGuest).where(
                        StayGuest.booking_id == booking.id,
                        StayGuest.is_primary_guest == True,  # noqa: E712
                    )
                )
                guest_name = (dob_res.full_name or booking.guest_full_name).strip()
                guest_gender = dob_res.gender or "OTHER"
                guest_nat = dob_res.nationality_code or "VN"
                if primary_guest is None:
                    session.add(
                        StayGuest(
                            booking_id=booking.id,
                            is_primary_guest=True,
                            full_name=guest_name,
                            gender=guest_gender,
                            date_of_birth=dob_res.dob,
                            nationality_code=guest_nat,
                            document_type="CCCD",
                            document_number_enc=enc_doc,
                        )
                    )
                else:
                    primary_guest.full_name = guest_name
                    primary_guest.gender = guest_gender
                    primary_guest.date_of_birth = dob_res.dob
                    primary_guest.nationality_code = guest_nat
                    primary_guest.document_number_enc = enc_doc

            booking.age_check_status = "VERIFIED_ADULT"
            session.flush()

            gender_vi_map = {"MALE": "Nam", "FEMALE": "Nữ", "OTHER": "Khác"}
            masked_doc = (
                ("*" * max(0, len(document_number) - 4) + document_number[-4:])
                if document_number
                else "Đã ẩn"
            )
            extracted = {
                "full_name": (dob_res.full_name or booking.guest_full_name).strip(),
                "date_of_birth": dob_res.dob.strftime("%d/%m/%Y"),
                "gender_vi": gender_vi_map.get(dob_res.gender or "OTHER", "Khác"),
                "nationality_code": dob_res.nationality_code or "VN",
                "masked_document_number": masked_doc,
            }
            return AgeCheckOutput(
                status="VERIFIED_ADULT",
                can_proceed_to_payment=True,
                message_vi="Xác minh đủ 18 tuổi thành công. Bạn có thể tiếp tục thanh toán cọc 50%.",
                extracted_info=extracted,
            )
        finally:
            # Xóa trắng bộ nhớ đệm ảnh CCCD ngay lập tức, không bao giờ ghi ra đĩa hay log
            image_buf.clear()
