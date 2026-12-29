from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytesseract
import pytest
from PIL import Image, ImageDraw, ImageFont

from src.domain.ocr.models import InvalidImageError, OcrEngineError
from src.infrastructure.ocr.tesseract_client import TesseractClient

pytestmark = pytest.mark.integration


def _is_ci_environment(env_value: str | None = None) -> bool:
    raw = os.environ.get("CI", "") if env_value is None else env_value
    return raw.strip().lower() in {"1", "true", "yes"}


def _require_tesseract_or_handle_ci(client: TesseractClient) -> None:
    """Chiến lược CI 2 lớp: Local cho phép skip nếu chưa cài Tesseract; CI=true bắt buộc FAIL."""
    if client.is_available():
        return
    msg = (
        f"Tesseract OCR (lang='{client.lang}', cmd='{client.resolved_cmd}') chưa được cài đặt "
        "hoặc thiếu gói ngôn ngữ 'vie'/'eng'."
    )
    if _is_ci_environment():
        pytest.fail(f"[CI=true] Cấm skip âm thầm: {msg}")
    pytest.skip(msg)


def _create_text_image(path: Path) -> Path:
    img = Image.new("L", (760, 260), color=255)
    draw = ImageDraw.Draw(img)
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).is_file():
            font = ImageFont.truetype(candidate, 30)
            break
    else:
        font = ImageFont.load_default()

    draw.text((40, 55), "HOA DON BAN HANG", fill=0, font=font)
    draw.text((40, 115), "So hoa don: HD-2027-0001", fill=0, font=font)
    draw.text((40, 175), "Tong tien: 2.434.000", fill=0, font=font)
    img.save(path, format="PNG")
    return path


def _create_blank_image(path: Path) -> Path:
    img = Image.new("L", (600, 400), color=255)
    img.save(path, format="PNG")
    return path


def test_OCR_TC05_tesseract_recognizes_text_from_preprocessed_image(tmp_path: Path) -> None:
    client = TesseractClient(lang="vie+eng", psm=6)
    _require_tesseract_or_handle_ci(client)

    # Ưu tiên thử trên ảnh đã tiền xử lý thật nếu có, kết hợp ảnh chữ chuẩn trong tmp_path
    img_path = _create_text_image(tmp_path / "invoice_text.png")
    extracted = client.image_to_text(img_path)

    assert extracted != ""
    upper_text = extracted.upper()
    assert "HD-2027-0001" in upper_text or "2027" in upper_text
    assert "2.434.000" in upper_text or "2434" in upper_text.replace(".", "")


def test_OCR_TC06_tesseract_blank_image_returns_empty_string(tmp_path: Path) -> None:
    client = TesseractClient(lang="vie+eng", psm=6)
    _require_tesseract_or_handle_ci(client)

    blank_path = _create_blank_image(tmp_path / "blank.png")
    extracted = client.image_to_text(blank_path)
    assert extracted == ""


def test_tesseract_client_raises_ocr_engine_error_when_binary_missing(tmp_path: Path) -> None:
    missing_cmd = str(tmp_path / "non_existent_tesseract_binary.exe")
    client = TesseractClient(lang="vie+eng", psm=6, cmd=missing_cmd)

    assert client.is_available() is False

    img_path = _create_blank_image(tmp_path / "sample.png")
    with pytest.raises(OcrEngineError) as exc_info:
        client.image_to_text(img_path)

    assert "không khả dụng" in str(exc_info.value)


def test_tesseract_client_raises_invalid_image_error_on_missing_or_corrupt_image(
    tmp_path: Path,
) -> None:
    client = TesseractClient(lang="vie+eng", psm=6)

    with pytest.raises(InvalidImageError):
        client.image_to_text(tmp_path / "missing.png")

    corrupt_file = tmp_path / "corrupt.png"
    corrupt_file.write_bytes(b"not-an-image")
    with pytest.raises(InvalidImageError):
        client.image_to_text(corrupt_file)


def test_tesseract_client_normalizes_formfeed_and_wraps_tesseract_error(
    tmp_path: Path,
) -> None:
    """Kiểm chứng logic chuẩn hóa chuỗi rỗng (ký tự ngắt trang \\x0c) và bọc lỗi gói ngôn ngữ."""
    img_path = _create_blank_image(tmp_path / "page.png")
    client = TesseractClient(lang="vie+eng", psm=6, cmd="custom_tesseract")
    original_global_cmd = pytesseract.pytesseract.tesseract_cmd

    with patch("pytesseract.image_to_string", return_value=" \r\n\x0c\n ") as mock_ocr:
        result = client.image_to_text(img_path)
        assert result == ""
        mock_ocr.assert_called_once()
        _, kwargs = mock_ocr.call_args
        assert kwargs["lang"] == "vie+eng"
        assert kwargs["config"] == "--psm 6"

    # Đảm bảo tesseract_cmd toàn cục của pytesseract được khôi phục nguyên vẹn sau khi gọi
    assert pytesseract.pytesseract.tesseract_cmd == original_global_cmd

    with patch(
        "pytesseract.image_to_string",
        side_effect=pytesseract.TesseractError(1, "Failed loading language 'vie'"),
    ):
        with pytest.raises(OcrEngineError, match="vie\\+eng"):
            client.image_to_text(img_path)


def test_ci_guard_fails_strictly_when_ci_true_and_tesseract_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_client = TesseractClient(
        lang="vie+eng",
        psm=6,
        cmd=str(tmp_path / "missing_tesseract.exe"),
    )
    monkeypatch.setenv("CI", "true")
    with pytest.raises(pytest.fail.Exception, match="CI=true"):
        _require_tesseract_or_handle_ci(missing_client)
