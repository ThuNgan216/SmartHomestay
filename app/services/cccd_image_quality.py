# -*- coding: utf-8 -*-
"""Kiểm tra chất lượng ảnh CCCD trong RAM trước khi xử lý xác minh tuổi."""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageStat, UnidentifiedImageError

MAX_IMAGE_PIXELS = 20_000_000
MIN_LONG_EDGE = 480
MIN_SHORT_EDGE = 300
MIN_BRIGHTNESS = 50.0
MIN_EDGE_STDDEV = 26.0
SAMPLE_SIZE = (512, 512)


@dataclass(frozen=True)
class ImageQualityResult:
    brightness: float
    sharpness: float


class ImageQualityError(ValueError):
    """Lỗi ảnh không giải mã được hoặc không đạt điều kiện đầu vào."""

    def __init__(self, error_code: str, message_vi: str) -> None:
        super().__init__(message_vi)
        self.error_code = error_code
        self.message_vi = message_vi


def assess_cccd_image(image_bytes: bytearray) -> ImageQualityResult:
    """Giải mã trong RAM, chặn ảnh nguy hiểm và phát hiện ảnh tối/mờ bằng heuristic."""
    stream = io.BytesIO(image_bytes)
    image: Image.Image | None = None
    grayscale: Image.Image | None = None
    edge_image: Image.Image | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                image = Image.open(stream)
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ImageQualityError(
                        "INVALID_IMAGE", "Không đọc được ảnh. Vui lòng chọn ảnh JPEG, PNG hoặc WEBP."
                    )

                width, height = image.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise ImageQualityError(
                        "CCCD_IMAGE_TOO_LARGE", "Ảnh có độ phân giải quá lớn. Vui lòng chụp lại ở độ phân giải thấp hơn."
                    )
                if max(width, height) < MIN_LONG_EDGE or min(width, height) < MIN_SHORT_EDGE:
                    raise ImageQualityError(
                        "CCCD_IMAGE_RESOLUTION_LOW",
                        "Ảnh có độ phân giải thấp. Vui lòng chụp rõ toàn bộ mặt trước CCCD.",
                    )
                if getattr(image, "n_frames", 1) != 1:
                    raise ImageQualityError(
                        "CCCD_IMAGE_INVALID", "Vui lòng tải lên một ảnh tĩnh của mặt trước CCCD."
                    )

                image.load()
                image.thumbnail(SAMPLE_SIZE, Image.Resampling.LANCZOS)
                grayscale = image.convert("L")
                brightness = float(ImageStat.Stat(grayscale).mean[0])
                if brightness < MIN_BRIGHTNESS:
                    raise ImageQualityError(
                        "CCCD_IMAGE_TOO_DARK",
                        "Ảnh CCCD thiếu sáng. Hãy bật thêm đèn, tránh bóng tối rồi chụp lại.",
                    )

                edge_image = grayscale.filter(ImageFilter.FIND_EDGES)
                sharpness = float(ImageStat.Stat(edge_image).stddev[0])
                if sharpness < MIN_EDGE_STDDEV:
                    raise ImageQualityError(
                        "CCCD_IMAGE_BLURRY",
                        "Ảnh CCCD bị mờ hoặc rung. Hãy giữ điện thoại chắc tay và chụp lại rõ nét.",
                    )
                return ImageQualityResult(brightness=brightness, sharpness=sharpness)
            except ImageQualityError:
                raise
            except (Image.DecompressionBombError, Image.DecompressionBombWarning):
                raise ImageQualityError(
                    "CCCD_IMAGE_TOO_LARGE", "Ảnh có độ phân giải quá lớn. Vui lòng chụp lại."
                ) from None
            except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
                raise ImageQualityError(
                    "INVALID_IMAGE", "Tệp ảnh bị lỗi hoặc không đọc được. Vui lòng chọn ảnh khác."
                ) from None
    finally:
        try:
            if edge_image is not None:
                edge_image.close()
            if grayscale is not None:
                grayscale.close()
            view = stream.getbuffer()
            for start in range(0, len(view), 64 * 1024):
                end = min(start + 64 * 1024, len(view))
                view[start:end] = bytes(end - start)
            view.release()
        except ValueError:
            # Pillow may already have closed the BytesIO after a decode failure.
            pass
        finally:
            if image is not None:
                image.close()
            stream.close()
