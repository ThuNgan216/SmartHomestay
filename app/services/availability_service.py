# -*- coding: utf-8 -*-
"""Dịch vụ tra cứu phòng trống theo ngày/giờ VN (+15p đệm) và thu hồi lười lượt giữ quá hạn."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import get_adapters
from app.db.models import (
    AccessCode,
    Booking,
    Homestay,
    HouseRuleVersion,
    Room,
    RoomPackagePrice,
    RoomScheduleSlot,
)
from app.domain.pricing import calculate_package_price
from app.domain.schedule import StayWindow, compute_stay_window, ensure_vn_tz


@dataclass(frozen=True)
class RoomQuoteDTO:
    room_id: str
    room_code: str
    room_name: str
    description: str
    max_guests: int
    readiness_status: str
    is_available: bool
    conflict_reason: str | None
    package_code: str
    check_in_at: datetime
    check_out_at: datetime
    buffer_end_at: datetime
    code_deliver_at: datetime
    total_vnd: int
    deposit_50_vnd: int
    remaining_50_vnd: int
    all_package_prices: dict[str, int]
    support_phone: str
    general_rule_version_id: str
    general_rule_version_number: int
    rules_text_vi: str
    cancellation_policy_text_vi: str
    earliest_available_at: datetime | None = None
    availability_label_vi: str = "Sẵn sàng"


class AvailabilityService:
    @staticmethod
    def release_expired_holds(session: Session, now: datetime) -> int:
        """Thu hồi lười (lazy expiry) các lượt giữ chỗ 10 phút đã quá hạn."""
        expired_slots = session.scalars(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.slot_type == "BOOKING_HOLD",
                RoomScheduleSlot.is_active == True,  # noqa: E712
                RoomScheduleSlot.hold_expires_at < now,
            )
        ).all()
        count = 0
        for s in expired_slots:
            s.is_active = False
            if s.booking_id:
                bk = session.get(Booking, s.booking_id)
                if bk and bk.lifecycle_status == "PENDING_DEPOSIT":
                    bk.lifecycle_status = "HOLD_EXPIRED"
                    bk.deposit_status = "EXPIRED"
            count += 1
        if count:
            session.flush()
        return count

    @staticmethod
    def is_slot_available(session: Session, room_id: uuid.UUID, start_at: datetime, end_at: datetime) -> bool:
        conflict = session.scalar(
            select(RoomScheduleSlot).where(
                RoomScheduleSlot.room_id == room_id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                RoomScheduleSlot.occupied_start_at < end_at,
                RoomScheduleSlot.occupied_end_at > start_at,
            )
        )
        return conflict is None

    @staticmethod
    def _evaluate_room_availability(
        session: Session,
        room: Room,
        now: datetime,
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[bool, str | None, datetime | None, str]:
        """Tính khả năng đặt, lý do bận và mốc đặt sớm nhất theo checkout + 15p đệm và thời điểm phòng READY."""
        conflicts = session.scalars(
            select(RoomScheduleSlot)
            .where(
                RoomScheduleSlot.room_id == room.id,
                RoomScheduleSlot.is_active == True,  # noqa: E712
                RoomScheduleSlot.occupied_start_at < end_at,
                RoomScheduleSlot.occupied_end_at > start_at,
            )
            .order_by(RoomScheduleSlot.occupied_end_at.asc())
        ).all()

        slot_ready_at: datetime | None = None
        checkout_at: datetime | None = None
        has_maintenance = False
        has_lost_item = False
        for slot in conflicts:
            slot_end = ensure_vn_tz(slot.occupied_end_at)
            if slot_ready_at is None or slot_end > slot_ready_at:
                slot_ready_at = slot_end
            if slot.slot_type == "MAINTENANCE_BLOCK":
                has_maintenance = True
            elif slot.slot_type == "LOST_ITEM_HOLD":
                has_lost_item = True
            elif slot.booking_id:
                bk = session.get(Booking, slot.booking_id)
                if bk is not None:
                    bk_out = ensure_vn_tz(bk.check_out_at)
                    if checkout_at is None or bk_out > checkout_at:
                        checkout_at = bk_out

        # Xét thời điểm phòng thực sự sẵn sàng (nếu đang dọn hoặc đang có khách chưa trả)
        cleaning_ready_at: datetime | None = None
        if room.readiness_status == "CLEANING_PENDING":
            latest_code = session.scalar(
                select(AccessCode)
                .where(
                    AccessCode.room_id == room.id,
                    AccessCode.code_type == "BOOKING_CHECKIN",
                )
                .order_by(AccessCode.valid_until.desc())
            )
            est_clean = now + timedelta(minutes=25)
            if latest_code is not None:
                code_end = ensure_vn_tz(latest_code.valid_until)
                cleaning_ready_at = code_end if code_end > est_clean else est_clean
            else:
                cleaning_ready_at = est_clean

        earliest_at = slot_ready_at
        if cleaning_ready_at is not None and ensure_vn_tz(start_at) < cleaning_ready_at:
            if earliest_at is None or cleaning_ready_at > earliest_at:
                earliest_at = cleaning_ready_at

        if room.readiness_status == "CLEANING_PENDING" and earliest_at is not None and ensure_vn_tz(start_at) < earliest_at:
            t_str = earliest_at.strftime("%H:%M")
            return (
                False,
                f"Phòng đang dọn đến {t_str}. Có thể đặt từ {t_str}.",
                earliest_at,
                f"Đang dọn đến {t_str} • Đặt từ {t_str}",
            )

        if conflicts and earliest_at is not None:
            t_ready = earliest_at.strftime("%H:%M")
            if checkout_at is not None:
                t_out = checkout_at.strftime("%H:%M")
                return (
                    False,
                    f"Phòng có khách đến {t_out} (+15p đệm dọn phòng). Có thể đặt từ {t_ready}.",
                    earliest_at,
                    f"Có khách đến {t_out} • Đặt từ {t_ready}",
                )
            if has_maintenance:
                return (
                    False,
                    f"Phòng đang bảo trì đến {t_ready}. Có thể đặt từ {t_ready}.",
                    earliest_at,
                    f"Đang bảo trì đến {t_ready}",
                )
            if has_lost_item:
                return (
                    False,
                    f"Phòng đang giữ khung lấy đồ bỏ quên đến {t_ready}.",
                    earliest_at,
                    f"Bận đến {t_ready}",
                )
            return (
                False,
                f"Đã có lượt giữ chỗ đến {t_ready} (+15p đệm). Có thể đặt từ {t_ready}.",
                earliest_at,
                f"Có giữ chỗ • Đặt từ {t_ready}",
            )

        return True, None, None, "Sẵn sàng"

    def get_rooms_availability(
        self,
        session: Session,
        *,
        package_code: str,
        check_in_date: date,
        check_in_time: time | None = None,
        check_out_date: date | None = None,
    ) -> list[RoomQuoteDTO]:
        now = get_adapters().clock.now()
        self.release_expired_holds(session, now)
        window: StayWindow = compute_stay_window(package_code, check_in_date, check_in_time, check_out_date)

        homestay = session.scalar(select(Homestay).limit(1))
        if homestay is None:
            return []
        rule = (
            session.get(HouseRuleVersion, homestay.current_general_rule_version_id)
            if homestay.current_general_rule_version_id
            else None
        )
        rooms = session.scalars(select(Room).where(Room.is_published == True).order_by(Room.code.asc())).all()  # noqa: E712

        result: list[RoomQuoteDTO] = []
        for r in rooms:
            prices = session.scalars(select(RoomPackagePrice).where(RoomPackagePrice.room_id == r.id)).all()
            price_map = {p.package_code: p.price_vnd for p in prices}
            if package_code == "MULTI_DAY":
                if "OVERNIGHT" not in price_map:
                    continue
                eff_out = check_out_date if (check_out_date is not None and check_out_date > check_in_date) else (check_in_date + timedelta(days=1))
                nights = max(1, (eff_out - check_in_date).days)
                bd = calculate_package_price(price_map["OVERNIGHT"] * nights)
            else:
                if package_code not in price_map:
                    continue
                bd = calculate_package_price(price_map[package_code])
            avail, conflict_reason, earliest_at, avail_label = self._evaluate_room_availability(
                session, r, now, window.check_in_at, window.buffer_end_at
            )
            result.append(
                RoomQuoteDTO(
                    room_id=str(r.id),
                    room_code=r.code,
                    room_name=r.name,
                    description=r.description,
                    max_guests=r.max_guests,
                    readiness_status=r.readiness_status,
                    is_available=avail,
                    conflict_reason=conflict_reason,
                    package_code=package_code,
                    check_in_at=window.check_in_at,
                    check_out_at=window.check_out_at,
                    buffer_end_at=window.buffer_end_at,
                    code_deliver_at=window.code_deliver_at,
                    total_vnd=bd.total_vnd,
                    deposit_50_vnd=bd.deposit_50_vnd,
                    remaining_50_vnd=bd.remaining_50_vnd,
                    all_package_prices=price_map,
                    support_phone=homestay.support_phone,
                    general_rule_version_id=str(rule.id) if rule else "",
                    general_rule_version_number=rule.version_number if rule else 1,
                    rules_text_vi=rule.content_vi if rule else "",
                    cancellation_policy_text_vi=homestay.policy_text_vi,
                    earliest_available_at=earliest_at,
                    availability_label_vi=avail_label,
                )
            )
        return result

    def list_public_rooms_preview(self, session: Session) -> list[dict]:
        """Danh sách phòng công khai khi khách chưa chọn lịch (không gắn trạng thái Sẵn sàng hay giá gói)."""
        rooms = session.scalars(select(Room).where(Room.is_published == True).order_by(Room.code.asc())).all()  # noqa: E712
        return [
            {
                "room_id": str(r.id),
                "room_code": r.code,
                "room_name": r.name,
                "description": r.description,
                "max_guests": r.max_guests,
            }
            for r in rooms
        ]

    def get_checkin_time_options(
        self,
        session: Session,
        *,
        package_code: str,
        check_in_date: date,
    ) -> list[dict]:
        """Tải danh sách khung giờ nhận phòng khả dụng cho ngày và gói đã chọn."""
        now = ensure_vn_tz(get_adapters().clock.now())
        if package_code == "OVERNIGHT":
            candidates = ["22:00"]
        elif package_code == "MULTI_DAY":
            candidates = ["14:00"]
        else:
            candidates = [
                "06:00", "07:00", "08:00", "09:00", "10:00", "11:00",
                "12:00", "13:00", "14:00", "15:00", "16:00", "17:00",
                "18:00", "19:00", "20:00", "21:00", "22:00",
            ]

        slots: list[dict] = []
        for hm in candidates:
            hh, mm = (int(x) for x in hm.split(":"))
            t = time(hh, mm)
            dt_vn = datetime.combine(check_in_date, t, tzinfo=now.tzinfo)
            is_past = dt_vn < now
            if is_past:
                continue
            quotes = self.get_rooms_availability(
                session, package_code=package_code, check_in_date=check_in_date, check_in_time=t
            )
            avail_count = sum(1 for q in quotes if q.is_available)
            slots.append(
                {
                    "time": hm,
                    "check_out_label": quotes[0].check_out_at.strftime("%H:%M (%d/%m)") if quotes else "",
                    "available_count": avail_count,
                    "total_rooms": len(quotes),
                }
            )
        return slots

    def get_room_quote(
        self,
        session: Session,
        *,
        room_id: uuid.UUID,
        package_code: str,
        check_in_date: date,
        check_in_time: time | None = None,
        check_out_date: date | None = None,
    ) -> RoomQuoteDTO | None:
        all_quotes = self.get_rooms_availability(
            session,
            package_code=package_code,
            check_in_date=check_in_date,
            check_in_time=check_in_time,
            check_out_date=check_out_date,
        )
        rid_str = str(room_id)
        for q in all_quotes:
            if q.room_id == rid_str:
                return q
        return None
