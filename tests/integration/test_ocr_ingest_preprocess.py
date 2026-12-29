from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.domain.ocr.models import InvalidImageError, RawDataProtectedError
from src.infrastructure.ocr.image_preprocessor import ImagePreprocessor, PreprocessConfig
from src.infrastructure.storage.path_guard import PathGuard

pytestmark = pytest.mark.integration


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_synthetic_invoice_array(
    width: int = 640,
    height: int = 800,
    skew_degrees: float = 0.0,
) -> np.ndarray:
    """Tạo ảnh giả lập có các dòng kẻ và vạch chữ nằm ngang để kiểm thử tiền xử lý & khử nghiêng."""
    canvas = np.full((height, width, 3), 248, dtype=np.uint8)
    for idx, y in enumerate(range(110, height - 110, 48)):
        line_w = 420 if idx % 2 == 0 else 340
        cv2.rectangle(canvas, (80, y), (80 + line_w, y + 10), (25, 30, 40), thickness=-1)
    cv2.rectangle(canvas, (70, 320), (width - 70, 580), (50, 55, 65), thickness=2)
    cv2.line(canvas, (70, 375), (width - 70, 375), (50, 55, 65), thickness=2)

    if abs(skew_degrees) > 1e-6:
        center = (width / 2.0, height / 2.0)
        mat = cv2.getRotationMatrix2D(center, skew_degrees, 1.0)
        canvas = cv2.warpAffine(
            canvas,
            mat,
            (width, height),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(248, 248, 248),
        )
    return canvas


def _write_cv_image(path: Path, image: np.ndarray, ext: str = ".png") -> Path:
    ok, buf = cv2.imencode(ext, image)
    assert ok
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.tobytes())
    return path


def _row_profile_variance(gray: np.ndarray) -> float:
    fg = (gray < 128).astype(np.float64)
    return float(np.var(fg.sum(axis=1)))


def test_OCR_TC01_inspect_valid_png_and_jpeg_returns_dimensions_and_format(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    preprocessor = ImagePreprocessor(
        path_guard=PathGuard(raw_dir),
        output_dir=proc_dir,
        min_width=200,
        min_height=200,
    )

    sample = _make_synthetic_invoice_array(width=480, height=620)
    png_path = _write_cv_image(raw_dir / "inv_01.png", sample, ".png")
    jpg_path = _write_cv_image(raw_dir / "inv_02.jpg", sample, ".jpg")
    jpeg_path = _write_cv_image(raw_dir / "inv_03.jpeg", sample, ".jpg")

    png_info = preprocessor.inspect(png_path)
    assert png_info.width == 480
    assert png_info.height == 620
    assert png_info.format == "PNG"

    jpg_info = preprocessor.inspect(jpg_path)
    assert jpg_info.width == 480
    assert jpg_info.height == 620
    assert jpg_info.format == "JPEG"

    jpeg_info = preprocessor.inspect(jpeg_path)
    assert jpeg_info.format == "JPEG"


def test_OCR_TC02_inspect_rejects_corrupted_unsupported_and_undersized_images(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    preprocessor = ImagePreprocessor(
        path_guard=PathGuard(raw_dir),
        output_dir=tmp_path / "processed",
        min_width=200,
        min_height=200,
    )

    # 1. Tệp không tồn tại
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(raw_dir / "missing.png")

    # 2. Tệp hỏng không giải mã được thành ảnh
    corrupted_png = raw_dir / "corrupted.png"
    corrupted_png.write_bytes(b"\x89PNG\r\n\x1a\nnot-a-valid-png-stream")
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(corrupted_png)

    # 3. Sai phần mở rộng (.txt, .bmp)
    bad_ext = raw_dir / "note.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(bad_ext)

    bmp_img = _make_synthetic_invoice_array(width=300, height=300)
    ok, bmp_buf = cv2.imencode(".bmp", bmp_img)
    assert ok
    bmp_path = raw_dir / "legacy.bmp"
    bmp_path.write_bytes(bmp_buf.tobytes())
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(bmp_path)

    # 4. Giả mạo đuôi .png nhưng ruột là BMP
    disguised = raw_dir / "disguised.png"
    disguised.write_bytes(bmp_buf.tobytes())
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(disguised)

    # 5. Ảnh hợp lệ nhưng nhỏ hơn kích thước tối thiểu 200x200
    tiny = _make_synthetic_invoice_array(width=180, height=220)
    tiny_path = _write_cv_image(raw_dir / "tiny.png", tiny, ".png")
    with pytest.raises(InvalidImageError):
        preprocessor.inspect(tiny_path)


def test_OCR_TC03_preprocess_binarizes_deskews_and_saves_metadata_json(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "data" / "raw"
    proc_dir = tmp_path / "data" / "processed" / "ocr_preprocessed"
    guard = PathGuard(raw_dir)
    cfg = PreprocessConfig(
        grayscale=True,
        binarize=True,
        threshold_method="otsu",
        deskew=True,
        max_deskew_degrees=5.0,
    )
    preprocessor = ImagePreprocessor(path_guard=guard, output_dir=proc_dir, config=cfg)

    skewed = _make_synthetic_invoice_array(width=640, height=800, skew_degrees=3.2)
    src_path = _write_cv_image(raw_dir / "ocr_images" / "dev" / "DOC_TC03.png", skewed, ".png")

    out_png = preprocessor.preprocess(src_path, "DOC_TC03")
    out_meta = proc_dir / "DOC_TC03.preprocess.json"

    assert out_png == proc_dir / "DOC_TC03.png"
    assert out_png.is_file()
    assert out_meta.is_file()

    decoded = cv2.imdecode(np.frombuffer(out_png.read_bytes(), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    assert decoded is not None
    assert decoded.ndim == 2, "Ảnh sau tiền xử lý phải là ảnh xám 1 kênh"
    assert decoded.shape == (800, 640)

    unique_vals = set(np.unique(decoded).tolist())
    assert unique_vals.issubset({0, 255}), f"Ảnh nhị phân chỉ được chứa 0 và 255, gặp {unique_vals}"
    assert unique_vals == {0, 255}

    # Kiểm tra ảnh đã được xoay thẳng trở lại (phương sai dòng ngang tăng rõ rệt và góc bù xấp xỉ -3.2 độ)
    before_gray = cv2.cvtColor(skewed, cv2.COLOR_BGR2GRAY)
    assert _row_profile_variance(decoded) > _row_profile_variance(before_gray) * 1.25

    meta = json.loads(out_meta.read_text(encoding="utf-8"))
    assert meta["doc_id"] == "DOC_TC03"
    assert meta["source_format"] == "PNG"
    assert meta["binarize"] is True
    assert meta["threshold_method"] == "otsu"
    assert meta["deskew"] is True
    assert -4.0 <= float(meta["applied_deskew_degrees"]) <= -2.4

    # Đảm bảo PathGuard chặn mọi nỗ lực ghi đè vào vùng data/raw/
    with pytest.raises(RawDataProtectedError):
        preprocessor.preprocess(src_path, "DOC_TC03", output_dir=raw_dir / "ocr_images")


def test_OCR_TC04_preprocess_preserves_original_image_bytes_size_and_sha256(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "data" / "raw"
    proc_dir = tmp_path / "data" / "processed" / "ocr_preprocessed"
    preprocessor = ImagePreprocessor(
        path_guard=PathGuard(raw_dir),
        output_dir=proc_dir,
    )

    sample = _make_synthetic_invoice_array(width=600, height=760, skew_degrees=-2.5)
    src_path = _write_cv_image(raw_dir / "ocr_images" / "test" / "DOC_TC04.png", sample, ".png")

    bytes_before = src_path.read_bytes()
    size_before = src_path.stat().st_size
    sha_before = _sha256(src_path)

    info = preprocessor.inspect(src_path)
    out_path = preprocessor.preprocess(src_path, "DOC_TC04")

    assert out_path.is_file()
    assert (info.width, info.height) == (600, 760)
    assert src_path.stat().st_size == size_before
    assert _sha256(src_path) == sha_before
    assert src_path.read_bytes() == bytes_before

    # Kiểm chứng thêm trên 1 ảnh mẫu thật trong data/raw/ocr_images/ nếu bộ dữ liệu mẫu đã sinh
    repo_raw = Path("data/raw")
    real_candidates = sorted((repo_raw / "ocr_images").rglob("*.png")) if repo_raw.exists() else []
    if real_candidates:
        real_img = real_candidates[0]
        real_sha_before = _sha256(real_img)
        real_size_before = real_img.stat().st_size
        real_guard = PathGuard(repo_raw)
        real_prep = ImagePreprocessor(path_guard=real_guard, output_dir=proc_dir)

        real_out = real_prep.preprocess(real_img, real_img.stem)
        assert real_out.is_file()
        assert real_img.stat().st_size == real_size_before
        assert _sha256(real_img) == real_sha_before
