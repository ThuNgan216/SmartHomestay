# -*- coding: utf-8 -*-
"""API Công khai & Đặt phòng của Khách hàng (xác thực duy nhất bằng phiên GUEST qua Cookie)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.email_smtp import is_smtp_configured, send_otp_email
from app.adapters.registry import get_adapters
from app.adapters.sepay_payment import SePayPaymentAdapter
from app.api.deps import require_role
from app.config import get_settings
from app.db.models import (
    Booking,
    BookingPassRecipient,
    BookingRuleSnapshot,
    Homestay,
    HouseRuleVersion,
    PaymentIntent,
    Room,
    User,
)
from app.db.session import get_db, run_in_immediate_tx
from app.domain.permissions import ROLE_GUEST
from app.domain.schedule import ensure_vn_tz
from app.services.access_code_service import AccessCodeService
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService, RoomConflictError
from app.services.cccd_ram_reader import (
    CccdImageQualityError,
    CccdRamReaderService,
    InvalidImageFormatError,
    PayloadTooLargeError,
)
from app.services.housekeeping_service import HousekeepingService
from app.services.lost_item_service import LostItemService
from app.services.otp_service import OtpService, validate_email, validate_vn_phone
from app.services.payment_service import PaymentService
from app.services.privacy_retention_service import PrivacyRetentionService

router = APIRouter(prefix="/api/v1", tags=["Khách hàng & Đặt phòng"])


class DraftCreateIn(BaseModel):
    room_id: str
    package_code: str
    check_in_date: date
    check_in_time: time | None = None
    check_out_date: date | None = None
    guest_full_name: str = Field(min_length=2, max_length=120)
    guest_phone: str = Field(min_length=8, max_length=20)
    rules_accepted: bool


class LateCleaningChoiceIn(BaseModel):
    choice: str  # COMPENSATE_TIME | SWITCH_ROOM | CANCEL_FULL_REFUND


class PassOtpSendIn(BaseModel):
    channel: str  # EMAIL | SMS | ZALO
    recipient: str = Field(min_length=4, max_length=120)


class PassOtpVerifyIn(BaseModel):
    channel: str  # EMAIL | SMS | ZALO
    recipient: str = Field(min_length=4, max_length=120)
    otp_code: str = Field(min_length=6, max_length=6)


def _get_owned_booking(db: Session, booking_code: str, guest: User) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.booking_code == booking_code))
    if booking is None:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "BOOKING_NOT_FOUND", "message_vi": "Không tìm thấy lượt đặt phòng.", "details": {}},
        )
    if booking.guest_user_id != guest.id:
        raise HTTPException(
            status_code=403,
            detail={"error_code": "FORBIDDEN_BOOKING", "message_vi": "Bạn không có quyền truy cập lượt đặt này.", "details": {}},
        )
    return booking


@router.get("/public/homestay")
def get_public_homestay(db: Session = Depends(get_db)) -> dict:
    hs = db.scalar(select(Homestay).limit(1))
    if hs is None:
        return {"name": "Smart Homestay", "support_phone": "0901234567", "rules_text_vi": "", "policy_text_vi": ""}
    rule = db.get(HouseRuleVersion, hs.current_general_rule_version_id) if hs.current_general_rule_version_id else None
    return {
        "id": str(hs.id),
        "name": hs.name,
        "support_phone": hs.support_phone,
        "rules_version": rule.version_number if rule else 1,
        "rules_text_vi": rule.content_vi if rule else "",
        "policy_text_vi": hs.policy_text_vi,
    }


@router.get("/public/rooms/availability")
def get_availability(
    package_code: str = Query(default="HOURLY_3H"),
    check_in_date: date = Query(...),
    check_in_time: time | None = Query(default=time(12, 0)),
    check_out_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    svc = AvailabilityService()
    try:
        items = svc.get_rooms_availability(
            db,
            package_code=package_code,
            check_in_date=check_in_date,
            check_in_time=check_in_time,
            check_out_date=check_out_date,
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_SCHEDULE", "message_vi": str(exc), "details": {}},
        )
    return {"rooms": [vars(x) for x in items]}


@router.get("/public/rooms/checkin-slots")
def get_checkin_slots(
    check_in_date: date = Query(...),
    package_code: str = Query(...),
    db: Session = Depends(get_db),
) -> dict:
    svc = AvailabilityService()
    try:
        slots = svc.get_checkin_time_options(db, package_code=package_code, check_in_date=check_in_date)
        db.commit()
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_SCHEDULE", "message_vi": str(exc), "details": {}},
        )
    return {
        "check_in_date": check_in_date.isoformat(),
        "package_code": package_code,
        "slots": slots,
    }


@router.get("/public/rooms/{room_id}")
def get_room_detail(
    room_id: str,
    package_code: str = Query(default="HOURLY_3H"),
    check_in_date: date | None = Query(default=None),
    check_in_time: time | None = Query(default=time(12, 0)),
    check_out_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    try:
        rid = uuid.UUID(room_id)
    except ValueError:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Phòng không tồn tại.", "details": {}})

    d = check_in_date or get_adapters().clock.now().date()
    quote = AvailabilityService().get_room_quote(
        db,
        room_id=rid,
        package_code=package_code,
        check_in_date=d,
        check_in_time=check_in_time,
        check_out_date=check_out_date,
    )
    db.commit()
    if quote is None:
        raise HTTPException(status_code=404, detail={"error_code": "ROOM_NOT_FOUND", "message_vi": "Phòng không tồn tại.", "details": {}})
    return vars(quote)


@router.post("/bookings/drafts", status_code=status.HTTP_201_CREATED)
def create_draft(
    body: DraftCreateIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    svc = BookingService()
    now = get_adapters().clock.now()
    try:
        rid = uuid.UUID(body.room_id)
        booking = svc.create_draft(
            db,
            guest=guest,
            room_id=rid,
            package_code=body.package_code,
            check_in_date=body.check_in_date,
            check_in_time=body.check_in_time,
            check_out_date=body.check_out_date,
            guest_full_name=body.guest_full_name,
            guest_phone=body.guest_phone,
            rules_accepted=body.rules_accepted,
            now=now,
        )
        db.commit()
    except PermissionError:
        db.rollback()
        raise HTTPException(
            status_code=403,
            detail={"error_code": "DEBT_BLOCKED", "message_vi": "Tài khoản còn khoản nợ quá hạn chưa tất toán.", "details": {}},
        )
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        msg = "Vui lòng xác nhận đã đọc nội quy trước khi tiếp tục." if code == "RULES_NOT_ACCEPTED" else code
        raise HTTPException(status_code=400, detail={"error_code": code, "message_vi": msg, "details": {}})

    return {
        "booking_code": booking.booking_code,
        "lifecycle_status": booking.lifecycle_status,
        "quoted_total_vnd": booking.quoted_total_vnd,
        "deposit_required_vnd": booking.deposit_required_vnd,
    }


@router.post("/bookings/{booking_code}/verify-age")
async def verify_age_stream(
    booking_code: str,
    request: Request,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    scenario_hint = request.headers.get("X-Sandbox-Cccd-Scenario")
    sandbox_scenarios = {"adult", "exact_18", "blurry", "underage"}
    is_sandbox_simulation = (
        get_settings().is_sandbox_enabled
        and (scenario_hint or "").strip().lower() in sandbox_scenarios
    )
    consent_version = request.headers.get("X-CCCD-Consent-Version", "").strip()
    expected_consent_version = get_settings().cccd_processing_consent_version
    if not is_sandbox_simulation and consent_version != expected_consent_version:
        raise HTTPException(
            status_code=400,
            detail={
                "error_code": "PRIVACY_CONSENT_REQUIRED",
                "message_vi": "Vui lòng đọc thông tin và đồng ý xử lý ảnh CCCD trước khi gửi.",
                "details": {},
            },
        )

    reader = CccdRamReaderService()
    try:
        buf = await reader.read_stream_into_ram(request)
    except PayloadTooLargeError as exc:
        raise HTTPException(
            status_code=413,
            detail={"error_code": "PAYLOAD_TOO_LARGE", "message_vi": str(exc), "details": {}},
        )

    try:
        out = reader.verify_adult_from_ram_buffer(
            db,
            booking=booking,
            image_buf=buf,
            scenario_hint=scenario_hint,
            consent_user_id=guest.id if not is_sandbox_simulation else None,
            consent_version=consent_version if not is_sandbox_simulation else None,
        )
        db.commit()
    except InvalidImageFormatError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"error_code": "INVALID_IMAGE", "message_vi": str(exc), "details": {}})
    except CccdImageQualityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={"error_code": exc.error_code, "message_vi": exc.message_vi, "details": {}},
        )

    if out.status == "UNVERIFIED":
        raise HTTPException(
            status_code=422,
            detail={
                "error_code": "CCCD_UNREADABLE",
                "message_vi": out.message_vi,
                "details": {"age_check_status": out.status, "can_proceed_to_payment": False},
            },
        )
    if out.status == "REJECTED_UNDERAGE":
        raise HTTPException(
            status_code=403,
            detail={
                "error_code": "GUEST_UNDERAGE",
                "message_vi": out.message_vi,
                "details": {"age_check_status": out.status, "can_proceed_to_payment": False},
            },
        )
    return {
        "age_check_status": out.status,
        "can_proceed_to_payment": out.can_proceed_to_payment,
        "message_vi": out.message_vi,
        "extracted_info": out.extracted_info,
    }


def _validate_pass_recipient(channel: str, recipient: str) -> tuple[str, str]:
    ch = channel.strip().upper()
    if ch not in ("EMAIL", "SMS", "ZALO"):
        raise ValueError("Kênh nhận mã cửa phải là Email, SMS hoặc Zalo.")
    if ch == "EMAIL":
        return ch, validate_email(recipient)
    return ch, validate_vn_phone(recipient)


@router.post("/bookings/{booking_code}/pass-recipient/otp/send")
def send_pass_recipient_otp(
    booking_code: str,
    body: PassOtpSendIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    try:
        ch, normalized = _validate_pass_recipient(body.channel, body.recipient)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_PASS_RECIPIENT", "message_vi": str(exc), "details": {}},
        )
    now = get_adapters().clock.now()
    res = OtpService.send_otp(scope=f"booking_pass:{booking.booking_code}:{ch}", target=normalized, now=now)
    if ch == "EMAIL" and is_smtp_configured():
        otp_val = str(res.get("demo_otp", ""))
        try:
            send_otp_email(to_email=normalized, otp_code=otp_val, booking_code=booking.booking_code)
            res.pop("demo_otp", None)
            res["message_vi"] = f"Đã gửi mã OTP 6 số tới email {normalized}. Vui lòng kiểm tra hộp thư."
        except Exception:
            raise HTTPException(
                status_code=502,
                detail={
                    "error_code": "EMAIL_SEND_FAILED",
                    "message_vi": "Không gửi được email OTP. Vui lòng kiểm tra lại cấu hình SMTP hoặc địa chỉ email.",
                    "details": {},
                },
            )
    res["channel"] = ch
    res["recipient"] = normalized
    return res


@router.post("/bookings/{booking_code}/pass-recipient/otp/verify")
def verify_pass_recipient_otp(
    booking_code: str,
    body: PassOtpVerifyIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = ensure_vn_tz(get_adapters().clock.now())
    try:
        ch, normalized = _validate_pass_recipient(body.channel, body.recipient)
        scope = f"booking_pass:{booking.booking_code}:{ch}"
        OtpService.verify_otp(scope=scope, target=normalized, otp_code=body.otp_code, now=now)
        OtpService.consume_verified(scope=scope, target=normalized, now=now)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_OTP", "message_vi": str(exc), "details": {}},
        )

    existing = db.scalar(select(BookingPassRecipient).where(BookingPassRecipient.booking_id == booking.id))
    if existing is None:
        db.add(
            BookingPassRecipient(
                booking_id=booking.id,
                delivery_channel=ch,
                recipient_contact=normalized,
                otp_verified_at=now,
                created_at=now,
            )
        )
    else:
        existing.delivery_channel = ch
        existing.recipient_contact = normalized
        existing.otp_verified_at = now
    db.commit()
    return {
        "verified": True,
        "channel": ch,
        "recipient": normalized,
        "message_vi": f"Đã xác thực nhận mã cửa qua {ch}: {normalized} (chỉ áp dụng cho lượt đặt này).",
    }


@router.post("/bookings/{booking_code}/deposit-intents")
def create_deposit_intent(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    svc = BookingService()
    now = get_adapters().clock.now()

    try:
        intent, checkout_url = run_in_immediate_tx(
            db, lambda s: svc.start_deposit_hold(s, booking=booking, now=now)
        )
    except RoomConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"error_code": "ROOM_TIME_CONFLICT", "message_vi": str(exc), "details": {}},
        )
    except PermissionError:
        raise HTTPException(
            status_code=403,
            detail={"error_code": "AGE_NOT_VERIFIED", "message_vi": "Khách chưa xác minh đủ 18 tuổi.", "details": {}},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})

    adapters = get_adapters()
    out = {
        "intent_code": intent.intent_code,
        "expected_purpose": intent.expected_purpose,
        "expected_amount_vnd": intent.expected_amount_vnd,
        "hold_expires_at": booking.hold_expires_at.isoformat() if booking.hold_expires_at else None,
        "checkout_url": checkout_url,
    }
    if isinstance(adapters.payment, SePayPaymentAdapter):
        out.update(adapters.payment.checkout_metadata(intent.intent_code, intent.expected_amount_vnd))
    return out


@router.get("/bookings/{booking_code}")
def get_booking_detail(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    room = db.get(Room, booking.room_id)
    hs = db.get(Homestay, room.homestay_id) if room else None
    snap = db.scalar(select(BookingRuleSnapshot).where(BookingRuleSnapshot.booking_id == booking.id))
    now = get_adapters().clock.now()
    pin = AccessCodeService().get_visible_pin_for_guest(db, booking, now)

    rem_status_vi = {
        "NOT_REQUESTED": "Chưa phát sinh (thu sau khi mở cửa)",
        "AWAITING_PAYMENT": "Chờ thanh toán",
        "PAID": "Đã thanh toán đủ",
        "OVERDUE_DEBT": "Quá hạn thanh toán",
    }.get(booking.remaining_payment_status, booking.remaining_payment_status)

    show_pay_remaining = bool(booking.checked_in_at is not None and booking.remaining_payment_status == "AWAITING_PAYMENT")
    room_not_ready_at_checkin = bool(
        booking.lifecycle_status == "CONFIRMED"
        and ensure_vn_tz(now) >= ensure_vn_tz(booking.check_in_at)
        and room is not None
        and room.readiness_status != "READY"
    )

    return {
        "booking_code": booking.booking_code,
        "room_code": room.code if room else "",
        "room_name": room.name if room else "",
        "room_readiness_status": room.readiness_status if room else "READY",
        "package_code": booking.package_code,
        "check_in_at": booking.check_in_at.isoformat(),
        "check_out_at": booking.check_out_at.isoformat(),
        "buffer_end_at": booking.buffer_end_at.isoformat(),
        "quoted_total_vnd": booking.quoted_total_vnd,
        "deposit_required_vnd": booking.deposit_required_vnd,
        "paid_amount_vnd": booking.paid_amount_vnd,
        "remaining_amount_vnd": max(0, booking.quoted_total_vnd - booking.paid_amount_vnd),
        "lifecycle_status": booking.lifecycle_status,
        "age_check_status": booking.age_check_status,
        "deposit_status": booking.deposit_status,
        "remaining_payment_status": booking.remaining_payment_status,
        "remaining_payment_status_vi": rem_status_vi,
        "show_pay_remaining_button": show_pay_remaining,
        "lock_sync_status": booking.lock_sync_status,
        "code_delivery_status": booking.code_delivery_status,
        "checked_in_at": booking.checked_in_at.isoformat() if booking.checked_in_at else None,
        "checkin_pin": pin,
        "room_not_ready_at_checkin": room_not_ready_at_checkin,
        "support_phone": hs.support_phone if hs else "0901234567",
        "rules_snapshot_vi": snap.combined_rules_text_vi if snap else "",
        "cancellation_policy_vi": snap.cancellation_policy_text_vi if snap else "",
    }


@router.post("/bookings/{booking_code}/remaining-payment-intents")
def create_remaining_payment_intent(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    if booking.checked_in_at is None or booking.remaining_payment_status != "AWAITING_PAYMENT":
        raise HTTPException(
            status_code=409,
            detail={
                "error_code": "CHECKIN_NOT_RECORDED",
                "message_vi": "Chỉ phát sinh thanh toán 50% còn lại sau khi đã ghi nhận check-in thành công.",
                "details": {},
            },
        )
    intent = db.scalar(
        select(PaymentIntent).where(
            PaymentIntent.booking_id == booking.id,
            PaymentIntent.expected_purpose == "REMAINING_50",
        )
    )
    if intent is None:
        intent = PaymentService().create_unique_remaining_request(db, booking=booking, now=get_adapters().clock.now())
        db.commit()
    adapters = get_adapters()
    url = adapters.payment.create_checkout_url(intent.intent_code, intent.expected_amount_vnd, "REMAINING_50")
    out = {
        "intent_code": intent.intent_code,
        "expected_purpose": intent.expected_purpose,
        "expected_amount_vnd": intent.expected_amount_vnd,
        "checkout_url": url,
    }
    if isinstance(adapters.payment, SePayPaymentAdapter):
        out.update(adapters.payment.checkout_metadata(intent.intent_code, intent.expected_amount_vnd))
    return out


@router.post("/bookings/{booking_code}/report-lock-issue")
def report_lock_issue(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    room = db.get(Room, booking.room_id)
    hs = db.get(Homestay, room.homestay_id) if room else None
    support_phone = hs.support_phone if hs else "0901234567"
    get_adapters().notif.alert_manager(
        support_phone,
        "GUEST_UNLOCK_FAILED",
        f"Khách báo không mở được cửa phòng {room.code if room else ''}, lượt {booking.booking_code}, khóa {booking.lock_sync_status}.",
    )
    return {
        "message_vi": "Đã gửi cảnh báo khẩn cho quản lý. Vui lòng bấm Gọi quản lý để được hỗ trợ ngay.",
        "support_phone": support_phone,
    }


@router.post("/bookings/{booking_code}/late-cleaning-resolution")
def resolve_late_cleaning(
    booking_code: str,
    body: LateCleaningChoiceIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    if body.choice not in ("COMPENSATE_TIME", "SWITCH_ROOM", "CANCEL_FULL_REFUND"):
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_CHOICE", "message_vi": "Lựa chọn xử lý không hợp lệ.", "details": {}},
        )
    room = db.get(Room, booking.room_id)
    hs = db.get(Homestay, room.homestay_id) if room else None
    support_phone = hs.support_phone if hs else "0901234567"
    get_adapters().notif.alert_manager(
        support_phone,
        "LATE_CLEANING_CHOICE",
        f"Khách lượt {booking.booking_code} chọn phương án khi phòng chưa sẵn sàng: {body.choice}.",
    )
    return {
        "choice": body.choice,
        "message_vi": f"Đã ghi nhận phương án '{body.choice}' và thông báo cho quản lý hỗ trợ ngay.",
    }


class ExtensionIn(BaseModel):
    extra_hours: int = Field(ge=1, le=12)


@router.post("/bookings/{booking_code}/checkout")
def guest_checkout_early(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = get_adapters().clock.now()
    try:
        res = HousekeepingService().guest_early_checkout(db, booking=booking, actor_user=guest, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"error_code": str(exc), "message_vi": "Lượt đặt không ở trạng thái có thể trả phòng.", "details": {}},
        )
    except RuntimeError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail={"error_code": str(exc), "message_vi": "Khóa phòng đang mất kết nối, chưa thể thu hồi mã ngay.", "details": {}},
        )
    return res


@router.post("/bookings/{booking_code}/extensions/quote")
def quote_booking_extension(
    booking_code: str,
    body: ExtensionIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = get_adapters().clock.now()
    try:
        q = BookingService().quote_extension(db, booking=booking, extra_hours=body.extra_hours, now=now)
        db.commit()
    except RoomConflictError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"error_code": "EXTENSION_CONFLICT", "message_vi": str(exc), "details": {}},
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail={"error_code": str(exc), "message_vi": "Không thể gia hạn cho lượt đặt này.", "details": {}},
        )
    return {
        "booking_code": q["booking_code"],
        "extra_hours": q["extra_hours"],
        "old_check_out_at": str(q["old_check_out_at"].isoformat()),  # type: ignore[attr-defined]
        "new_check_out_at": str(q["new_check_out_at"].isoformat()),  # type: ignore[attr-defined]
        "new_buffer_end_at": str(q["new_buffer_end_at"].isoformat()),  # type: ignore[attr-defined]
        "fee_vnd": q["fee_vnd"],
    }


@router.post("/bookings/{booking_code}/extensions/payment-intents")
def create_extension_payment_intent(
    booking_code: str,
    body: ExtensionIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = get_adapters().clock.now()
    try:
        ext, intent, url = BookingService().create_extension_payment_intent(
            db, booking=booking, extra_hours=body.extra_hours, now=now
        )
        db.commit()
    except RoomConflictError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"error_code": "EXTENSION_CONFLICT", "message_vi": str(exc), "details": {}},
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail={"error_code": str(exc), "message_vi": "Không thể tạo lệnh thanh toán gia hạn.", "details": {}},
        )
    result: dict[str, str | int] = {
        "extension_id": str(ext.id),
        "intent_code": intent.intent_code,
        "expected_purpose": intent.expected_purpose,
        "expected_amount_vnd": intent.expected_amount_vnd,
        "checkout_url": url,
        "expected_check_out_at": ext.new_check_out_at.isoformat(),
    }
    adapters = get_adapters()
    if isinstance(adapters.payment, SePayPaymentAdapter):
        result.update(adapters.payment.checkout_metadata(intent.intent_code, intent.expected_amount_vnd))
    return result


class LostItemSubmitIn(BaseModel):
    booking_code: str
    guest_phone: str = ""
    item_description: str = Field(min_length=2)
    requested_start_at: datetime
    requested_end_at: datetime


@router.post("/support/lost-items", status_code=status.HTTP_201_CREATED)
def submit_lost_item(
    body: LostItemSubmitIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    now = get_adapters().clock.now()
    try:
        req = LostItemService().submit_request(
            db,
            guest=guest,
            booking_code=body.booking_code,
            guest_phone=body.guest_phone,
            item_description=body.item_description,
            requested_start_at=body.requested_start_at,
            requested_end_at=body.requested_end_at,
            now=now,
        )
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(
            status_code=403,
            detail={"error_code": str(exc), "message_vi": "Bạn không phải khách đứng tên lượt đặt này.", "details": {}},
        )
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        sc = 404 if code == "BOOKING_NOT_FOUND" else 400
        raise HTTPException(status_code=sc, detail={"error_code": code, "message_vi": code, "details": {}})
    return {
        "id": str(req.id),
        "request_code": req.request_code,
        "status": req.status,
    }


@router.post("/bookings/{booking_code}/debt-settlement-intent")
def create_debt_settlement_intent(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = get_adapters().clock.now()
    try:
        intent, url = PaymentService.create_debt_settlement_intent(db, booking=booking, now=now)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail={"error_code": str(exc), "message_vi": "Lượt đặt không có khoản nợ quá hạn cần tất toán.", "details": {}},
        )
    result: dict[str, str | int] = {
        "intent_code": intent.intent_code,
        "expected_purpose": intent.expected_purpose,
        "expected_amount_vnd": intent.expected_amount_vnd,
        "checkout_url": url,
    }
    adapters = get_adapters()
    if isinstance(adapters.payment, SePayPaymentAdapter):
        result.update(adapters.payment.checkout_metadata(intent.intent_code, intent.expected_amount_vnd))
    return result


class StayGuestIn(BaseModel):
    is_primary_guest: bool = False
    full_name: str
    gender: str
    date_of_birth: date
    nationality_code: str = "VN"
    document_type: str
    document_number: str
    consent_accepted: bool = False


@router.get("/bookings/{booking_code}/stay-guests")
def list_stay_guests(
    booking_code: str,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    room = db.get(Room, booking.room_id)
    return {
        "booking_code": booking.booking_code,
        "max_guests": room.max_guests if room else 1,
        "stay_guests": PrivacyRetentionService.list_stay_guests(db, booking=booking),
    }


@router.post("/bookings/{booking_code}/stay-guests", status_code=status.HTTP_201_CREATED)
def add_stay_guest(
    booking_code: str,
    body: StayGuestIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    booking = _get_owned_booking(db, booking_code, guest)
    now = get_adapters().clock.now()
    try:
        sg = PrivacyRetentionService().add_stay_guest(
            db,
            booking=booking,
            actor_guest=guest,
            is_primary_guest=body.is_primary_guest,
            full_name=body.full_name,
            gender=body.gender,
            date_of_birth=body.date_of_birth,
            nationality_code=body.nationality_code,
            document_type=body.document_type,
            document_number=body.document_number,
            consent_accepted=body.consent_accepted,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        code = str(exc)
        raise HTTPException(status_code=400, detail={"error_code": code, "message_vi": code, "details": {}})
    return {"id": str(sg.id), "full_name": sg.full_name, "document_type": sg.document_type}


class PrivacyRequestIn(BaseModel):
    request_type: str
    new_full_name: str | None = None
    new_phone: str | None = None
    reason: str = ""


@router.post("/guests/me/privacy-requests")
def submit_privacy_request(
    body: PrivacyRequestIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    now = get_adapters().clock.now()
    try:
        res = PrivacyRetentionService().submit_privacy_request(
            db,
            guest=guest,
            request_type=body.request_type,
            new_full_name=body.new_full_name,
            new_phone=body.new_phone,
            reason=body.reason,
            now=now,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"error_code": str(exc), "message_vi": str(exc), "details": {}})
    return res


class ProfileUpdateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=8, max_length=20)


@router.patch("/guests/me/profile")
def update_guest_profile(
    body: ProfileUpdateIn,
    guest: User = Depends(require_role(ROLE_GUEST)),
    db: Session = Depends(get_db),
) -> dict:
    clean_name = body.full_name.strip()
    clean_phone = body.phone.strip().replace(" ", "")
    if len(clean_name) < 2:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_NAME", "message_vi": "Họ và tên phải có ít nhất 2 ký tự.", "details": {}},
        )
    if not clean_phone.isdigit() or not (9 <= len(clean_phone) <= 12):
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_PHONE", "message_vi": "Số điện thoại phải gồm 9–12 chữ số.", "details": {}},
        )
    guest.full_name = clean_name
    guest.phone = clean_phone
    db.commit()
    db.refresh(guest)
    return {"full_name": guest.full_name, "phone": guest.phone}
