# -*- coding: utf-8 -*-
"""Kiểm thử lọc ảnh CCCD tối, mờ và không đủ độ phân giải."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.services.cccd_image_quality import ImageQualityError, assess_cccd_image


def _make_image(*, brightness: int = 245, blur_radius: float = 0, size: tuple[int, int] = (1200, 760)) -> bytearray:
    image = Image.new("RGB", size, (brightness, brightness, brightness))
    draw = ImageDraw.Draw(image)
    for y in range(60, max(61, size[1] - 60), 40):
        draw.rectangle((40, y, size[0] - 40, y + 4), fill=(20, 20, 20))
    for x in range(40, max(41, size[0] - 40), 80):
        draw.rectangle((x, 80, x + 3, size[1] - 80), fill=(40, 40, 40))
    if blur_radius:
        image = image.filter(ImageFilter.GaussianBlur(blur_radius))
    output = BytesIO()
    image.save(output, format="JPEG", quality=90)
    return bytearray(output.getvalue())


def test_clear_image_passes_quality_screen() -> None:
    result = assess_cccd_image(_make_image())
    assert result.brightness >= 55
    assert result.sharpness >= 30


def test_low_light_image_is_rejected() -> None:
    with pytest.raises(ImageQualityError) as exc_info:
        assess_cccd_image(_make_image(brightness=30))
    assert exc_info.value.error_code == "CCCD_IMAGE_TOO_DARK"


def test_blurry_image_is_rejected() -> None:
    with pytest.raises(ImageQualityError) as exc_info:
        assess_cccd_image(_make_image(blur_radius=5))
    assert exc_info.value.error_code == "CCCD_IMAGE_BLURRY"


def test_low_resolution_image_is_rejected() -> None:
    with pytest.raises(ImageQualityError) as exc_info:
        assess_cccd_image(_make_image(size=(480, 280)))
    assert exc_info.value.error_code == "CCCD_IMAGE_RESOLUTION_LOW"


def test_invalid_image_is_rejected_without_echoing_input() -> None:
    with pytest.raises(ImageQualityError) as exc_info:
        assess_cccd_image(bytearray(b"not an image"))
    assert exc_info.value.error_code == "INVALID_IMAGE"
    assert "not an image" not in str(exc_info.value)
