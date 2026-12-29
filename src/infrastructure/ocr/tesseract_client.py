from __future__ import annotations

import io
import os
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytesseract
from PIL import Image, UnidentifiedImageError

from src.domain.ocr.models import InvalidImageError, OcrEngineError

__all__ = ["TesseractClient"]

_PYTESSERACT_LOCK = threading.Lock()


def _default_windows_candidates() -> tuple[Path, ...]:
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    candidates: list[Path] = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ]
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
        candidates.append(Path(local_app_data) / "Tesseract-OCR" / "tesseract.exe")
    return tuple(candidates)


def resolve_tesseract_cmd(explicit_cmd: str | None = None) -> str:
    """Xác định đường dẫn thực thi Tesseract theo thứ tự: tham số -> biến môi trường -> PATH -> thư mục chuẩn Windows."""
    if explicit_cmd is not None and explicit_cmd.strip():
        return explicit_cmd.strip()

    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd:
        return env_cmd

    which_cmd = shutil.which("tesseract")
    if which_cmd:
        return which_cmd

    if os.name == "nt":
        for candidate in _default_windows_candidates():
            if candidate.is_file():
                return str(candidate)

    return "tesseract"


class TesseractClient:
    """Adapter gọi Tesseract OCR cục bộ 100% để trích xuất văn bản thô từ ảnh hóa đơn."""

    def __init__(
        self,
        lang: str = "vie+eng",
        psm: int = 6,
        cmd: str | None = None,
    ) -> None:
        clean_lang = lang.strip()
        if not clean_lang:
            raise ValueError("Tham số 'lang' cho Tesseract không được rỗng.")
        if isinstance(psm, bool) or not isinstance(psm, int) or not (0 <= psm <= 13):
            raise ValueError("Tham số 'psm' cho Tesseract phải là số nguyên trong đoạn 0..13.")

        self._lang = clean_lang
        self._psm = psm
        self._explicit_cmd = cmd.strip() if isinstance(cmd, str) and cmd.strip() else None

    @property
    def lang(self) -> str:
        return self._lang

    @property
    def psm(self) -> int:
        return self._psm

    @property
    def resolved_cmd(self) -> str:
        return resolve_tesseract_cmd(self._explicit_cmd)

    @property
    def required_languages(self) -> tuple[str, ...]:
        return tuple(part.strip() for part in self._lang.split("+") if part.strip())

    @contextmanager
    def _scoped_tesseract_cmd(self) -> Iterator[str]:
        target_cmd = self.resolved_cmd
        with _PYTESSERACT_LOCK:
            previous_cmd = pytesseract.pytesseract.tesseract_cmd
            pytesseract.pytesseract.tesseract_cmd = target_cmd
            try:
                yield target_cmd
            finally:
                pytesseract.pytesseract.tesseract_cmd = previous_cmd

    def is_available(self) -> bool:
        """Kiểm tra Tesseract binary và các gói ngôn ngữ cấu hình (vd: vie, eng) có sẵn trên máy không."""
        try:
            with self._scoped_tesseract_cmd():
                pytesseract.get_tesseract_version()
                installed_langs = set(pytesseract.get_languages(config=""))
        except (
            pytesseract.TesseractNotFoundError,
            pytesseract.TesseractError,
            OSError,
            RuntimeError,
        ):
            return False

        return all(req in installed_langs for req in self.required_languages)

    def _load_pil_image(self, image_path: Path) -> Image.Image:
        candidate = Path(image_path)
        if not candidate.is_file():
            raise InvalidImageError(f"Không tìm thấy tệp ảnh đầu vào cho OCR: {candidate}")

        try:
            raw_bytes = candidate.read_bytes()
            if not raw_bytes:
                raise InvalidImageError(f"Tệp ảnh rỗng (0 byte): {candidate}")
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.load()
                return img.copy()
        except InvalidImageError:
            raise
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            OSError,
            ValueError,
            SyntaxError,
        ) as exc:
            raise InvalidImageError(f"Không thể đọc ảnh '{candidate}' để chạy OCR: {exc}") from exc

    def image_to_text(self, image_path: Path) -> str:
        """Chạy Tesseract cục bộ trên ảnh và trả về chuỗi văn bản UTF-8 (ảnh trắng trả về chuỗi rỗng '')."""
        pil_image = self._load_pil_image(image_path)
        tess_config = f"--psm {self._psm}"

        try:
            with self._scoped_tesseract_cmd() as active_cmd:
                raw_text = pytesseract.image_to_string(
                    pil_image,
                    lang=self._lang,
                    config=tess_config,
                )
        except (pytesseract.TesseractNotFoundError, FileNotFoundError, PermissionError) as exc:
            raise OcrEngineError(
                f"Tesseract OCR không khả dụng tại '{active_cmd}'. "
                f"Hãy cài đặt Tesseract (kèm gói ngôn ngữ '{self._lang}') hoặc cấu hình TESSERACT_CMD."
            ) from exc
        except pytesseract.TesseractError as exc:
            raise OcrEngineError(
                f"Tesseract OCR gặp lỗi khi nhận dạng với lang='{self._lang}', psm={self._psm}: {exc}"
            ) from exc
        except OSError as exc:
            raise OcrEngineError(f"Lỗi hệ điều hành khi gọi Tesseract OCR: {exc}") from exc
        finally:
            pil_image.close()

        normalized_newlines = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        return normalized_newlines.strip()
