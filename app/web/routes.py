# -*- coding: utf-8 -*-
"""Bộ định tuyến giao diện Web Mobile-first Hướng 2 cho Khách hàng."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.api.deps import get_optional_current_user
from app.config import VN_TZ, get_settings
from app.db.models import (
    Booking,
    BookingPassRecipient,
    Homestay,
    Room,
    RoomPackagePrice,
    RoomScheduleSlot,
    StayGuest,
    User,
)
from app.db.session import get_db
from app.domain.permissions import (
    DEFAULT_PERMISSIONS_BY_ROLE,
    ROLE_HOUSEKEEPING_STAFF,
    ROLE_MANAGER,
    ROLE_OWNER,
)
from app.domain.schedule import ensure_vn_tz
from app.services.access_code_service import AccessCodeService
from app.services.admin_service import AdminService
from app.services.availability_service import AvailabilityService
from app.services.document_crypto import decrypt_document_number
from app.services.housekeeping_service import HousekeepingService
from app.services.lost_item_service import LostItemService
from app.services.privacy_retention_service import PrivacyRetentionService

templates = Jinja2Templates(directory="app/web/templates")
templates.env.filters["vnd"] = lambda val: f"{int(val):,}".replace(",", ".") + "đ"
router = APIRouter(tags=["Giao diện Khách hàng"])


def _build_date_options(center_date: date, selected_date: date | None = None) -> list[dict[str, str]]:
    opts: list[dict[str, str]] = []
    seen: set[str] = set()
    dates = [center_date + timedelta(days=i) for i in range(-2, 12)]
    if selected_date and selected_date not in dates:
        dates.append(selected_date)
        dates.sort()
    for d in dates:
        iso = d.isoformat()
        if iso in seen:
            continue
        seen.add(iso)
        label = d.strftime("%d/%m/%Y")
        if d == center_date:
            label += " (Hôm nay)"
        opts.append({"value": iso, "label": label})
    return opts


def _user_initials(user: User | None) -> str:
    if user is None or not user.full_name.strip():
        return "KH"
    parts = [p for p in user.full_name.strip().split() if p]
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[-2][0] + parts[-1][0]).upper()


def _base_ctx(request: Request, user: User | None, db: Session) -> dict:
    hs = db.scalar(select(Homestay).limit(1))
    settings = get_settings()
    latest_booking_code = None
    if user is not None:
        latest_bk = db.scalar(
            select(Booking)
            .where(Booking.guest_user_id == user.id)
            .order_by(Booking.created_at.desc())
        )
        if latest_bk is not None:
            latest_booking_code = latest_bk.booking_code
    return {
        "request": request,
        "current_user": user,
        "user_initials": _user_initials(user),
        "latest_booking_code": latest_booking_code,
        "support_phone": hs.support_phone if hs else "0901234567",
        "homestay_name": hs.name if hs else "Smart Homestay",
        "is_sandbox_enabled": settings.is_sandbox_enabled,
        "cccd_processing_consent_version": settings.cccd_processing_consent_version,
        "sim_now": get_adapters().clock.now().strftime("%H:%M (%d/%m/%Y)"),
    }


@router.get("/", response_class=HTMLResponse)
def page_rooms_list(
    request: Request,
    package_code: str | None = Query(default=None),
    check_in_date: date | None = Query(default=None),
    check_in_time: str | None = Query(default=None),
    check_out_date: date | None = Query(default=None),
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    today_vn = get_adapters().clock.now().date()
    svc = AvailabilityService()

    effective_time: str | None
    if package_code == "OVERNIGHT" and check_in_date is not None:
        effective_time = "22:00"
    elif package_code == "MULTI_DAY" and check_in_date is not None:
        effective_time = "14:00"
    else:
        effective_time = check_in_time

    eff_out_date = check_out_date
    if package_code == "MULTI_DAY" and check_in_date is not None:
        if eff_out_date is None or eff_out_date <= check_in_date:
            eff_out_date = check_in_date + timedelta(days=1)

    has_full_selection = bool(
        check_in_date and package_code and effective_time and (package_code != "MULTI_DAY" or eff_out_date is not None)
    )

    checkin_slots: list[dict] = []
    if check_in_date and package_code and package_code != "MULTI_DAY":
        checkin_slots = svc.get_checkin_time_options(
            db, package_code=package_code, check_in_date=check_in_date
        )

    rooms = []
    preview_rooms = []
    if has_full_selection and check_in_date is not None and package_code is not None and effective_time is not None:
        hh, mm = (int(x) for x in effective_time.split(":"))
        rooms = svc.get_rooms_availability(
            db,
            package_code=package_code,
            check_in_date=check_in_date,
            check_in_time=time(hh, mm),
            check_out_date=eff_out_date,
        )
    else:
        preview_rooms = svc.list_public_rooms_preview(db)
    db.commit()

    nights_count = (eff_out_date - check_in_date).days if (check_in_date and eff_out_date and eff_out_date > check_in_date) else 1
    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "has_full_selection": has_full_selection,
            "rooms": rooms,
            "preview_rooms": preview_rooms,
            "checkin_slots": checkin_slots,
            "package_code": package_code or "",
            "check_in_date": check_in_date.isoformat() if check_in_date else "",
            "check_in_date_vi": check_in_date.strftime("%d/%m/%Y") if check_in_date else "",
            "check_out_date": eff_out_date.isoformat() if eff_out_date else "",
            "check_out_date_vi": eff_out_date.strftime("%d/%m/%Y") if eff_out_date else "",
            "nights_count": nights_count,
            "check_in_time": effective_time or "",
            "today_iso": today_vn.isoformat(),
        }
    )
    return templates.TemplateResponse(request, "guest/rooms_list.html", ctx)


@router.get("/rooms/{room_id}", response_class=HTMLResponse)
def page_room_detail(
    room_id: str,
    request: Request,
    package_code: str = Query(default="HOURLY_3H"),
    check_in_date: date | None = Query(default=None),
    check_in_time: str = Query(default="12:00"),
    check_out_date: date | None = Query(default=None),
    expected_total: int | None = Query(default=None),
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    try:
        rid = uuid.UUID(room_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Phòng không tồn tại.")
    d = check_in_date or get_adapters().clock.now().date()
    eff_out = check_out_date
    if package_code == "MULTI_DAY" and (eff_out is None or eff_out <= d):
        eff_out = d + timedelta(days=1)
    hh, mm = (int(x) for x in check_in_time.split(":"))
    quote = AvailabilityService().get_room_quote(
        db,
        room_id=rid,
        package_code=package_code,
        check_in_date=d,
        check_in_time=time(hh, mm),
        check_out_date=eff_out,
    )
    db.commit()
    if quote is None:
        raise HTTPException(status_code=404, detail="Phòng không tồn tại.")

    reconfirm_alert = None
    if user is not None:
        if not quote.is_available:
            reconfirm_alert = "Khung giờ bạn chọn vừa có người giữ chỗ hoặc đặt trước. Vui lòng chọn khung giờ khác."
        elif expected_total is not None and expected_total != quote.total_vnd:
            reconfirm_alert = f"Giá gói vừa được cập nhật thành {quote.total_vnd:,}đ. Vui lòng xác nhận lại trước khi đặt."

    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "quote": quote,
            "check_in_date": d.isoformat(),
            "check_out_date": eff_out.isoformat() if eff_out else "",
            "check_in_time": check_in_time,
            "reconfirm_alert": reconfirm_alert,
        }
    )
    return templates.TemplateResponse(request, "guest/room_detail.html", ctx)


@router.get("/auth", response_class=HTMLResponse)
def page_auth(
    request: Request,
    room_id: str | None = Query(default=None),
    package_code: str | None = Query(default="HOURLY_3H"),
    check_in_date: str | None = Query(default=None),
    check_in_time: str | None = Query(default="12:00"),
    tab: str = Query(default="login"),
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    ctx = _base_ctx(request, user, db)
    room_code = None
    if room_id:
        try:
            rm = db.get(Room, uuid.UUID(room_id))
            room_code = rm.code if rm else None
        except ValueError:
            room_code = None
    ctx.update(
        {
            "room_id": room_id,
            "room_code": room_code,
            "package_code": package_code,
            "check_in_date": check_in_date or get_adapters().clock.now().date().isoformat(),
            "check_in_time": check_in_time,
            "tab": tab,
        }
    )
    return templates.TemplateResponse(request, "guest/auth_return.html", ctx)


@router.get("/bookings/{booking_code}/verify-and-deposit", response_class=HTMLResponse)
def page_verify_and_deposit(
    booking_code: str,
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    booking = db.scalar(select(Booking).where(Booking.booking_code == booking_code, Booking.guest_user_id == user.id))
    if booking is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt đặt phòng.")
    room = db.get(Room, booking.room_id)
    pass_recipient = db.scalar(
        select(BookingPassRecipient).where(BookingPassRecipient.booking_id == booking.id)
    )
    existing_cccd_info = None
    if booking.age_check_status == "VERIFIED_ADULT":
        sg = db.scalar(
            select(StayGuest).where(
                StayGuest.booking_id == booking.id,
                StayGuest.is_primary_guest == True,  # noqa: E712
            )
        )
        if sg is not None:
            gender_vi_map = {"MALE": "Nam", "FEMALE": "Nữ", "OTHER": "Khác"}
            try:
                raw_doc = decrypt_document_number(sg.document_number_enc, booking_id=booking.id)
                masked_doc = "*" * max(0, len(raw_doc) - 4) + raw_doc[-4:]
            except Exception:
                masked_doc = "Đã mã hóa"
            existing_cccd_info = {
                "full_name": sg.full_name,
                "date_of_birth": sg.date_of_birth.strftime("%d/%m/%Y"),
                "gender_vi": gender_vi_map.get(sg.gender, "Khác"),
                "masked_document_number": masked_doc,
            }
    ctx = _base_ctx(request, user, db)
    ctx.update({"booking": booking, "room": room, "pass_recipient": pass_recipient, "existing_cccd_info": existing_cccd_info})
    return templates.TemplateResponse(request, "guest/verify_deposit.html", ctx)


@router.get("/bookings/{booking_code}", response_class=HTMLResponse)
def page_booking_detail(
    booking_code: str,
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    booking = db.scalar(select(Booking).where(Booking.booking_code == booking_code, Booking.guest_user_id == user.id))
    if booking is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt đặt phòng.")
    room = db.get(Room, booking.room_id)
    now = get_adapters().clock.now()
    pin = AccessCodeService().get_visible_pin_for_guest(db, booking, now)
    checkin_vn = ensure_vn_tz(booking.check_in_at)
    deliver_vn = checkin_vn - timedelta(minutes=15)
    unlocked_vn = checkin_vn + timedelta(minutes=3)
    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "booking": booking,
            "room": room,
            "pin": pin,
            "sim_t_deliver_iso": deliver_vn.isoformat(),
            "sim_t_deliver_dm": deliver_vn.strftime("%d/%m"),
            "sim_t_deliver_hm": deliver_vn.strftime("%H:%M"),
            "sim_t_checkin_iso": checkin_vn.isoformat(),
            "sim_t_checkin_dm": checkin_vn.strftime("%d/%m"),
            "sim_t_checkin_hm": checkin_vn.strftime("%H:%M"),
            "sim_t_unlocked_iso": unlocked_vn.isoformat(),
            "sim_t_unlocked_dm": unlocked_vn.strftime("%d/%m"),
            "sim_t_unlocked_hm": unlocked_vn.strftime("%H:%M"),
            "lost_date_options": _build_date_options(booking.check_out_at.date(), booking.check_out_at.date()),
            "show_pay_remaining": bool(booking.checked_in_at is not None and booking.remaining_payment_status == "AWAITING_PAYMENT"),
            "room_not_ready": bool(
                booking.lifecycle_status == "CONFIRMED"
                and ensure_vn_tz(now) >= ensure_vn_tz(booking.check_in_at)
                and room is not None
                and room.readiness_status != "READY"
            ),
        }
    )
    return templates.TemplateResponse(request, "guest/booking_detail.html", ctx)


@router.get("/staff/cleaning", response_class=HTMLResponse)
def page_staff_cleaning(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    if "cleaning:view" not in (user.permissions_json or []) and user.role != ROLE_HOUSEKEEPING_STAFF:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập trang dọn phòng.")
    ctx = _base_ctx(request, user, db)
    ctx["tasks"] = HousekeepingService.list_cleaning_tasks(db, homestay_id=user.homestay_id)
    return templates.TemplateResponse(request, "staff/cleaning.html", ctx)


@router.get("/admin", response_class=HTMLResponse)
def page_admin_dashboard(
    request: Request,
    schedule_date: date | None = Query(default=None),
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    if user.role not in (ROLE_OWNER, ROLE_MANAGER):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập trang quản trị.")

    now = ensure_vn_tz(get_adapters().clock.now())
    target_date = schedule_date or now.date()
    win_start = datetime.combine(target_date, time(8, 0), tzinfo=VN_TZ)
    win_end = win_start + timedelta(hours=28)
    total_sec = (win_end - win_start).total_seconds()

    rooms = db.scalars(select(Room).order_by(Room.code.asc())).all()
    timeline_rows = []
    for r in rooms:
        slots = db.scalars(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.room_id == r.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                RoomScheduleSlot.occupied_start_at < win_end,
                RoomScheduleSlot.occupied_end_at > win_start,
            )
        ).all()
        segments = []
        has_checked_in_now = False
        for s in slots:
            st = max(ensure_vn_tz(s.occupied_start_at), win_start)
            en = min(ensure_vn_tz(s.occupied_end_at), win_end)
            left_pct = round(((st - win_start).total_seconds() / total_sec) * 100, 2)
            width_pct = round(((en - st).total_seconds() / total_sec) * 100, 2)
            dur_min = int((ensure_vn_tz(s.occupied_end_at) - ensure_vn_tz(s.occupied_start_at)).total_seconds() // 60)
            bk_ref = db.get(Booking, s.booking_id) if s.booking_id else None
            if bk_ref and bk_ref.lifecycle_status == "CHECKED_IN":
                has_checked_in_now = True
            color_cls = (
                "bg-[#0F766E]"
                if s.slot_type == "BOOKING_CONFIRMED"
                else ("bg-[#F59E0B]" if s.slot_type == "LOST_ITEM_HOLD" else "bg-[#64748B]")
            )
            t_range = f"{ensure_vn_tz(s.occupied_start_at).strftime('%H:%M')}–{ensure_vn_tz(s.occupied_end_at).strftime('%H:%M')}"
            if bk_ref:
                prefix = "Đang ở" if bk_ref.lifecycle_status == "CHECKED_IN" else "Đã đặt"
                seg_label = f"{prefix} #{bk_ref.booking_code} ({t_range})"
            elif s.slot_type == "LOST_ITEM_HOLD":
                seg_label = f"Bỏ quên đồ ({t_range})"
            else:
                seg_label = f"Bảo trì ({t_range})"
            segments.append(
                {
                    "left_pct": left_pct,
                    "width_pct": max(width_pct, 0.4),
                    "is_short_callout": dur_min <= 20,
                    "color_cls": color_cls,
                    "label": seg_label,
                }
            )
        if has_checked_in_now:
            effective_status = "OCCUPIED"
            status_vi = "Đang có khách"
        elif segments:
            effective_status = "RESERVED"
            status_vi = "Có lịch đặt"
        elif r.readiness_status == "CLEANING_PENDING" and target_date == now.date():
            effective_status = "CLEANING_PENDING"
            status_vi = "Đang dọn"
        else:
            effective_status = "READY"
            status_vi = f"Trống {target_date.strftime('%d/%m')}"
        timeline_rows.append(
            {
                "room_id": str(r.id),
                "room_code": r.code,
                "readiness_status": effective_status,
                "readiness_status_vi": status_vi,
                "segments": segments,
            }
        )

    all_pkg_prices = db.scalars(select(RoomPackagePrice)).all()
    pkg_price_by_room: dict[uuid.UUID, dict[str, int]] = {}
    for pp in all_pkg_prices:
        pkg_price_by_room.setdefault(pp.room_id, {})[pp.package_code] = pp.price_vnd
    room_by_code = {rm.code: rm for rm in rooms}

    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "schedule_date": target_date.isoformat(),
            "schedule_range_vi": f"{win_start.strftime('%H:%M (%d/%m/%Y)')} → {win_end.strftime('%H:%M (%d/%m/%Y)')}",
            "date_options": _build_date_options(now.date(), target_date),
            "timeline_rows": timeline_rows,
            "bookings": AdminService.list_admin_bookings(db, now),
            "reconciliations": AdminService.list_reconciliations(db),
            "audit_logs": AdminService.list_audit_logs(db),
            "lost_items": LostItemService.list_requests_for_admin(db),
            "rooms_summary": [
                {
                    "id": str(room_by_code[row["room_code"]].id) if row["room_code"] in room_by_code else "",
                    "code": row["room_code"],
                    "name": room_by_code[row["room_code"]].name if row["room_code"] in room_by_code else row["room_code"],
                    "description": room_by_code[row["room_code"]].description if row["room_code"] in room_by_code else "",
                    "max_guests": room_by_code[row["room_code"]].max_guests if row["room_code"] in room_by_code else 2,
                    "extension_hourly_price_vnd": room_by_code[row["room_code"]].extension_hourly_price_vnd if row["room_code"] in room_by_code else 120000,
                    "is_published": room_by_code[row["room_code"]].is_published if row["room_code"] in room_by_code else True,
                    "package_prices": pkg_price_by_room.get(room_by_code[row["room_code"]].id, {}) if row["room_code"] in room_by_code else {},
                    "readiness_status": row["readiness_status"],
                }
                for row in timeline_rows
            ],
        }
    )
    return templates.TemplateResponse(request, "admin/dashboard.html", ctx)


@router.get("/admin/users", response_class=HTMLResponse)
def page_admin_users(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    if user.role != ROLE_OWNER:
        raise HTTPException(status_code=403, detail="Chỉ Chủ Homestay (OWNER) được phân quyền RBAC.")
    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "users": AdminService.list_internal_users(db, homestay_id=user.homestay_id),
            "all_perms": DEFAULT_PERMISSIONS_BY_ROLE[ROLE_OWNER],
        }
    )
    return templates.TemplateResponse(request, "admin/users_rbac.html", ctx)


@router.get("/bookings/{booking_code}/stay-guests", response_class=HTMLResponse)
def page_stay_guests(
    booking_code: str,
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    booking = db.scalar(select(Booking).where(Booking.booking_code == booking_code, Booking.guest_user_id == user.id))
    if booking is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt đặt phòng.")
    room = db.get(Room, booking.room_id)
    ctx = _base_ctx(request, user, db)
    ctx.update(
        {
            "booking": booking,
            "room": room,
            "guests": PrivacyRetentionService.list_stay_guests(db, booking=booking),
        }
    )
    return templates.TemplateResponse(request, "guest/stay_guests.html", ctx)


@router.get("/guests/me/privacy", response_class=HTMLResponse)
def page_guest_privacy(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    ctx = _base_ctx(request, user, db)
    return templates.TemplateResponse(request, "guest/privacy.html", ctx)


@router.get("/my-bookings", response_class=HTMLResponse)
def page_my_bookings(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    bookings = db.scalars(
        select(Booking).where(Booking.guest_user_id == user.id).order_by(Booking.check_in_at.desc(), Booking.created_at.desc())
    ).all()
    room_map = {r.id: r for r in db.scalars(select(Room)).all()}
    ctx = _base_ctx(request, user, db)
    ctx.update({"bookings": bookings, "room_map": room_map})
    return templates.TemplateResponse(request, "guest/my_bookings.html", ctx)


@router.get("/account", response_class=HTMLResponse)
def page_guest_account(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    bookings = db.scalars(
        select(Booking).where(Booking.guest_user_id == user.id).order_by(Booking.created_at.desc()).limit(5)
    ).all()
    room_map = {r.id: r for r in db.scalars(select(Room)).all()}
    ctx = _base_ctx(request, user, db)
    ctx.update({"bookings": bookings, "room_map": room_map})
    return templates.TemplateResponse(request, "guest/account.html", ctx)


@router.get("/account/profile", response_class=HTMLResponse)
def page_guest_profile(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    return templates.TemplateResponse(request, "guest/account_profile.html", _base_ctx(request, user, db))


@router.get("/account/history", response_class=HTMLResponse)
def page_guest_history(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    bookings = db.scalars(
        select(Booking).where(Booking.guest_user_id == user.id).order_by(Booking.check_in_at.desc(), Booking.created_at.desc())
    ).all()
    room_map = {r.id: r for r in db.scalars(select(Room)).all()}
    ctx = _base_ctx(request, user, db)
    ctx.update({"bookings": bookings, "room_map": room_map})
    return templates.TemplateResponse(request, "guest/account_history.html", ctx)


@router.get("/account/notifications", response_class=HTMLResponse)
def page_guest_notifications(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    bookings = db.scalars(
        select(Booking).where(Booking.guest_user_id == user.id).order_by(Booking.created_at.desc()).limit(5)
    ).all()
    room_map = {r.id: r for r in db.scalars(select(Room)).all()}
    ctx = _base_ctx(request, user, db)
    ctx.update({"bookings": bookings, "room_map": room_map})
    return templates.TemplateResponse(request, "guest/account_notifications.html", ctx)


@router.get("/account/notifications/preferences", response_class=HTMLResponse)
def page_guest_notification_prefs(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    return templates.TemplateResponse(request, "guest/account_notification_prefs.html", _base_ctx(request, user, db))


@router.get("/account/settings", response_class=HTMLResponse)
def page_guest_settings(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    return templates.TemplateResponse(request, "guest/account_settings.html", _base_ctx(request, user, db))


@router.get("/account/settings/theme", response_class=HTMLResponse)
def page_guest_theme(
    request: Request,
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(url="/auth", status_code=302)
    return templates.TemplateResponse(request, "guest/account_theme.html", _base_ctx(request, user, db))
