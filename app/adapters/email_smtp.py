# -*- coding: utf-8 -*-
"""Gửi Email thật qua SMTP (Gmail / SMTP Server) cho mã OTP và mã mở cửa 6 số."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import get_settings


def is_smtp_configured() -> bool:
    return get_settings().is_smtp_configured


def send_smtp_email(*, to_email: str, subject: str, text_body: str, html_body: str) -> None:
    s = get_settings()
    if not s.is_smtp_configured:
        raise RuntimeError("SMTP chưa được cấu hình (thiếu SMTP_USERNAME hoặc SMTP_PASSWORD).")

    from_addr = s.smtp_from_email or s.smtp_username
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{s.smtp_from_name} <{from_addr}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as server:
        if s.smtp_use_tls:
            server.starttls()
        server.login(s.smtp_username, s.smtp_password)
        server.send_message(msg)


def send_otp_email(*, to_email: str, otp_code: str, booking_code: str | None = None) -> None:
    ref = f" cho lượt đặt {booking_code}" if booking_code else ""
    subject = f"[Smart Homestay] Mã xác thực OTP: {otp_code}"
    text_body = (
        f"Xin chào,\n\n"
        f"Mã xác thực OTP nhận mã cửa{ref} của bạn là: {otp_code}\n"
        f"Mã có hiệu lực trong 5 phút. Vui lòng không chia sẻ mã này cho người khác.\n\n"
        f"Trân trọng,\nSmart Homestay"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:20px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#0f766e;margin:0 0 12px;">Smart Homestay</h2>
      <p style="color:#334155;font-size:14px;">Mã xác thực OTP nhận mã cửa{ref} của bạn là:</p>
      <div style="background:#ecfdf5;border:1px solid #0f766e;border-radius:10px;padding:14px;text-align:center;margin:14px 0;">
        <span style="font-family:monospace;font-size:28px;font-weight:bold;letter-spacing:6px;color:#0f766e;">{otp_code}</span>
      </div>
      <p style="color:#64748b;font-size:12px;margin:0;">Mã có hiệu lực trong 5 phút. Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email.</p>
    </div>
    """
    send_smtp_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)


def send_checkin_pin_email(
    *,
    to_email: str,
    booking_code: str,
    pin: str,
    room_code: str = "",
    check_in_label: str = "",
) -> None:
    subject = f"[Smart Homestay] Mã mở cửa phòng {room_code or ''} — Đơn {booking_code}".strip()
    text_body = (
        f"Xin chào,\n\n"
        f"Lượt đặt phòng {booking_code} ({room_code}) đã sẵn sàng nhận phòng.\n"
        f"Mã mở cửa 6 số của bạn là: {pin}\n"
        f"{('Thời gian nhận phòng: ' + check_in_label) if check_in_label else ''}\n\n"
        f"Lưu ý: Vui lòng thanh toán 50% còn lại sau khi check-in.\n"
        f"Trân trọng,\nSmart Homestay"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto;padding:20px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#0f766e;margin:0 0 12px;">Mã mở cửa Smart Homestay</h2>
      <p style="color:#334155;font-size:14px;">Đơn đặt phòng <strong>{booking_code}</strong> {f'(Phòng {room_code})' if room_code else ''}:</p>
      <div style="background:#0f172a;border-radius:10px;padding:16px;text-align:center;margin:14px 0;">
        <div style="color:#94a3b8;font-size:12px;margin-bottom:4px;">MÃ KHÓA CỬA 6 SỐ</div>
        <span style="font-family:monospace;font-size:32px;font-weight:bold;letter-spacing:8px;color:#2dd4bf;">{pin}</span>
      </div>
      {f'<p style="color:#334155;font-size:13px;">Thời gian nhận phòng: <strong>{check_in_label}</strong></p>' if check_in_label else ''}
      <p style="color:#64748b;font-size:12px;margin:0;">Vui lòng giữ bí mật mã cửa và thanh toán phần còn lại sau khi nhận phòng.</p>
    </div>
    """
    send_smtp_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
