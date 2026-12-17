# -*- coding: utf-8 -*-
"""Kiểm thử mã hóa riêng số CCCD và ràng buộc ciphertext theo lượt đặt."""

from __future__ import annotations

import uuid

import pytest
from cryptography.exceptions import InvalidTag

from app.services.document_crypto import decrypt_document_number, encrypt_document_number


def test_document_number_is_encrypted_and_round_trips_for_same_booking() -> None:
    booking_id = uuid.uuid4()
    raw_number = "079095001234"

    encrypted = encrypt_document_number(raw_number, booking_id=booking_id)

    assert encrypted.startswith("cccd:v1:")
    assert raw_number not in encrypted
    assert decrypt_document_number(encrypted, booking_id=booking_id) == raw_number


def test_document_number_ciphertext_cannot_be_moved_to_another_booking() -> None:
    encrypted = encrypt_document_number("079095001234", booking_id=uuid.uuid4())

    with pytest.raises(InvalidTag):
        decrypt_document_number(encrypted, booking_id=uuid.uuid4())


def test_document_number_rejects_empty_plaintext() -> None:
    with pytest.raises(ValueError, match="không được để trống"):
        encrypt_document_number(" ", booking_id=uuid.uuid4())


def test_document_number_rejects_unsupported_token_version() -> None:
    with pytest.raises(ValueError, match="không đúng phiên bản"):
        decrypt_document_number("legacy-token", booking_id=uuid.uuid4())
