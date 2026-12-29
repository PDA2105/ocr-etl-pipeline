from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from src.domain.ocr.models import ImageInfo, InvalidImageError
from src.infrastructure.config.settings_loader import PreprocessConfig
from src.infrastructure.storage.path_guard import PathGuard

__all__ = ["ImagePreprocessor", "PreprocessConfig"]

_ALLOWED_EXTENSIONS: dict[str, Literal["PNG", "JPEG"]] = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
}
_MIN_DESKEW_APPLY_DEGREES = 0.15
_DESKEW_SCAN_LIMIT_DEGREES = 15.0


def _estimate_deskew_angle(gray: np.ndarray, max_scan_degrees: float) -> float:
    """Ước lượng góc xoay hiệu chỉnh (độ) bằng cực đại hóa phương sai chiếu ngang dòng chữ.

    Giá trị trả về là góc truyền trực tiếp vào `cv2.getRotationMatrix2D` để đưa các
    dòng chữ/kẻ ngang về phương nằm ngang (0 độ).
    """
    h, w = gray.shape[:2]
    margin_y = max(2, int(h * 0.05))
    margin_x = max(2, int(w * 0.05))
    cropped = (
        gray[margin_y : h - margin_y, margin_x : w - margin_x]
        if (h > 2 * margin_y + 10 and w > 2 * margin_x + 10)
        else gray
    )

    blurred = cv2.GaussianBlur(cropped, (3, 3), 0)
    _, fg = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    max_dim = max(fg.shape[:2])
    if max_dim > 480:
        scale = 480.0 / float(max_dim)
        new_w = max(32, int(round(fg.shape[1] * scale)))
        new_h = max(32, int(round(fg.shape[0] * scale)))
        fg_small = cv2.resize(fg, (new_w, new_h), interpolation=cv2.INTER_AREA)
        _, fg_small = cv2.threshold(fg_small, 64, 255, cv2.THRESH_BINARY)
    else:
        fg_small = fg

    fg_binary = (fg_small > 0).astype(np.uint8)
    if int(fg_binary.sum()) < 20:
        return 0.0

    sh, sw = fg_binary.shape[:2]
    center = (sw / 2.0, sh / 2.0)

    def _score_angle(angle_deg: float) -> float:
        if abs(angle_deg) < 1e-6:
            rotated = fg_binary
        else:
            mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
            rotated = cv2.warpAffine(
                fg_binary,
                mat,
                (sw, sh),
                flags=cv2.INTER_NEAREST,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
        row_sums = rotated.sum(axis=1, dtype=np.float64)
        return float(np.var(row_sums))

    coarse_angles = np.arange(-max_scan_degrees, max_scan_degrees + 0.01, 0.5)
    best_coarse = 0.0
    best_score = -1.0
    for candidate in coarse_angles:
        score = _score_angle(float(candidate))
        if score > best_score:
            best_score = score
            best_coarse = float(candidate)

    fine_start = max(-max_scan_degrees, best_coarse - 0.5)
    fine_end = min(max_scan_degrees, best_coarse + 0.5)
    fine_angles = np.arange(fine_start, fine_end + 0.01, 0.1)
    best_angle = best_coarse
    for candidate in fine_angles:
        score = _score_angle(float(candidate))
        if score > best_score:
            best_score = score
            best_angle = float(candidate)

    # Nếu góc 0 độ có điểm xấp xỉ cực đại (ảnh vốn đã thẳng), giữ nguyên 0.0 để tránh nội suy thừa
    zero_score = _score_angle(0.0)
    if best_score <= zero_score * 1.01:
        return 0.0

    return round(best_angle, 2)


def _rotate_image(image: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(
        image,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _atomic_write_bytes(target: Path, payload: bytes, path_guard: PathGuard) -> None:
    path_guard.ensure_writable(target)
    path_guard.ensure_writable(target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class ImagePreprocessor:
    """Kiểm tra tính hợp lệ của ảnh gốc và tiền xử lý ảnh hóa đơn (grayscale, deskew, binarize)."""

    def __init__(
        self,
        path_guard: PathGuard,
        output_dir: Path = Path("data/processed/ocr_preprocessed"),
        config: PreprocessConfig = PreprocessConfig(),
        *,
        min_width: int = 200,
        min_height: int = 200,
    ) -> None:
        if min_width <= 0 or min_height <= 0:
            raise ValueError("Kích thước tối thiểu min_width và min_height phải > 0.")
        self._path_guard = path_guard
        self._output_dir = Path(output_dir)
        self._config = config
        self._min_width = min_width
        self._min_height = min_height

    @property
    def config(self) -> PreprocessConfig:
        return self._config

    @property
    def output_dir(self) -> Path:
        return self._output_dir

    def _read_and_validate(
        self, image_path: Path, *, decode_array: bool
    ) -> tuple[np.ndarray | None, ImageInfo]:
        candidate = Path(image_path)
        if not candidate.is_file():
            raise InvalidImageError(f"Không tìm thấy tệp ảnh: {candidate}")

        ext = candidate.suffix.lower()
        expected_format = _ALLOWED_EXTENSIONS.get(ext)
        if expected_format is None:
            raise InvalidImageError(
                f"Định dạng phần mở rộng '{candidate.suffix}' không được hỗ trợ (chỉ nhận PNG/JPG/JPEG)."
            )

        try:
            raw_bytes = candidate.read_bytes()
        except OSError as exc:
            raise InvalidImageError(f"Không thể đọc tệp ảnh '{candidate}': {exc}") from exc

        if not raw_bytes:
            raise InvalidImageError(f"Tệp ảnh rỗng (0 byte): {candidate}")

        try:
            with Image.open(io.BytesIO(raw_bytes)) as pil_img:
                actual_format = pil_img.format
                if actual_format not in ("PNG", "JPEG") or actual_format != expected_format:
                    raise InvalidImageError(
                        f"Nội dung nhị phân của '{candidate.name}' ({actual_format}) "
                        f"không khớp định dạng {expected_format}."
                    )
                pil_img.load()
                width, height = pil_img.size
                if width < self._min_width or height < self._min_height:
                    raise InvalidImageError(
                        f"Kích thước ảnh {width}x{height} nhỏ hơn ngưỡng tối thiểu "
                        f"{self._min_width}x{self._min_height}."
                    )
                bgr: np.ndarray | None = None
                if decode_array:
                    rgb_arr = np.asarray(pil_img.convert("RGB"), dtype=np.uint8)
                    bgr = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
        except InvalidImageError:
            raise
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            OSError,
            ValueError,
            SyntaxError,
        ) as exc:
            raise InvalidImageError(f"Không thể giải mã dữ liệu ảnh '{candidate}': {exc}") from exc

        detected_fmt: Literal["PNG", "JPEG"] = "PNG" if actual_format == "PNG" else "JPEG"
        return bgr, ImageInfo(width=int(width), height=int(height), format=detected_fmt)

    def inspect(self, image_path: Path) -> ImageInfo:
        """Kiểm tra định dạng, khả năng giải mã và kích thước ảnh gốc (chỉ đọc, không sửa tệp)."""
        _, info = self._read_and_validate(image_path, decode_array=False)
        return info

    def preprocess(
        self,
        image_path: Path,
        doc_id: str,
        *,
        output_dir: Path | None = None,
    ) -> Path:
        """Tiền xử lý ảnh hóa đơn và ghi `<doc_id>.png` kèm `<doc_id>.preprocess.json`."""
        clean_doc_id = doc_id.strip()
        if not clean_doc_id or "/" in clean_doc_id or "\\" in clean_doc_id or ".." in clean_doc_id:
            raise ValueError(f"doc_id không hợp lệ: {doc_id!r}")

        target_dir = Path(output_dir) if output_dir is not None else self._output_dir
        out_png_path = target_dir / f"{clean_doc_id}.png"
        out_meta_path = target_dir / f"{clean_doc_id}.preprocess.json"

        # Kiểm tra PathGuard sớm trước khi xử lý để từ chối ngay nếu trỏ vào vùng data/raw/
        self._path_guard.ensure_writable(out_png_path)
        self._path_guard.ensure_writable(out_meta_path)

        bgr, info = self._read_and_validate(image_path, decode_array=True)
        assert bgr is not None

        use_gray = self._config.grayscale or self._config.binarize or self._config.deskew
        working: np.ndarray = (
            cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if use_gray else bgr.copy()
        )

        estimated_angle = 0.0
        applied_angle = 0.0
        if self._config.deskew and self._config.max_deskew_degrees > 0:
            scan_limit = max(_DESKEW_SCAN_LIMIT_DEGREES, self._config.max_deskew_degrees + 2.0)
            gray_for_deskew = (
                working if working.ndim == 2 else cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
            )
            estimated_angle = _estimate_deskew_angle(gray_for_deskew, scan_limit)
            if _MIN_DESKEW_APPLY_DEGREES <= abs(estimated_angle) <= self._config.max_deskew_degrees:
                working = _rotate_image(working, estimated_angle)
                applied_angle = estimated_angle

        if self._config.binarize:
            gray_img = (
                working if working.ndim == 2 else cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
            )
            denoised = cv2.GaussianBlur(gray_img, (3, 3), 0)
            if self._config.threshold_method == "adaptive":
                working = cv2.adaptiveThreshold(
                    denoised,
                    255,
                    cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                    cv2.THRESH_BINARY,
                    31,
                    15,
                )
            else:
                _, working = cv2.threshold(
                    denoised,
                    0,
                    255,
                    cv2.THRESH_BINARY | cv2.THRESH_OTSU,
                )

        ok, encoded = cv2.imencode(".png", working)
        if not ok:
            raise InvalidImageError(f"Không thể mã hóa ảnh PNG đầu ra cho '{clean_doc_id}'.")

        metadata = {
            "doc_id": clean_doc_id,
            "source_format": info.format,
            "width": info.width,
            "height": info.height,
            "grayscale": self._config.grayscale,
            "binarize": self._config.binarize,
            "threshold_method": self._config.threshold_method,
            "deskew": self._config.deskew,
            "max_deskew_degrees": self._config.max_deskew_degrees,
            "estimated_deskew_degrees": estimated_angle,
            "applied_deskew_degrees": applied_angle,
        }
        meta_bytes = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

        _atomic_write_bytes(out_png_path, encoded.tobytes(), self._path_guard)
        _atomic_write_bytes(out_meta_path, meta_bytes, self._path_guard)
        return out_png_path
