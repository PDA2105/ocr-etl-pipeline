from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from src.domain.ocr.models import FIELD_NAMES


class SettingsError(Exception):
    """Ném khi tệp cấu hình YAML thiếu, sai kiểu hoặc thiếu biến môi trường DATABASE_DSN."""


@dataclass(frozen=True)
class PreprocessConfig:
    grayscale: bool = True
    binarize: bool = True
    threshold_method: Literal["otsu", "adaptive"] = "otsu"
    deskew: bool = True
    max_deskew_degrees: float = 5.0


@dataclass(frozen=True)
class OcrSettings:
    raw_root: Path
    images_dir: Path
    labels_csv: Path
    preprocessed_dir: Path
    ocr_text_dir: Path
    invoices_csv: Path
    reports_dir: Path
    min_image_width: int
    min_image_height: int
    tesseract_lang: str
    tesseract_psm: int
    tesseract_cmd: str | None
    preprocess: PreprocessConfig
    field_labels: dict[str, tuple[str, ...]]
    database_dsn: str


def _require_mapping(raw: Any, context: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise SettingsError(f"Mục cấu hình '{context}' phải là một ánh xạ (mapping) YAML.")
    return raw


def _parse_positive_int(value: Any, key_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise SettingsError(f"Tham số '{key_name}' phải là số nguyên dương (> 0).")
    return value


def load_ocr_settings(
    path: Path = Path("configs/settings.yaml"),
    *,
    require_dsn: bool = True,
    dsn_env: str = "DATABASE_DSN",
) -> OcrSettings:
    """Nạp cấu hình phân hệ OCR từ YAML kết hợp biến môi trường DATABASE_DSN."""
    config_path = Path(path)
    if not config_path.is_file():
        raise SettingsError(f"Không tìm thấy tệp cấu hình: {config_path}")

    try:
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SettingsError(f"Lỗi cú pháp YAML trong '{config_path}': {exc}") from exc

    root = _require_mapping(loaded, config_path.as_posix())
    paths_cfg = _require_mapping(root.get("paths"), "paths")
    image_cfg = _require_mapping(root.get("image"), "image")
    tess_cfg = _require_mapping(root.get("tesseract"), "tesseract")
    prep_cfg = _require_mapping(root.get("preprocess", {}), "preprocess")
    labels_cfg = _require_mapping(root.get("field_labels"), "field_labels")

    required_paths = (
        "raw_root",
        "images_dir",
        "labels_csv",
        "preprocessed_dir",
        "ocr_text_dir",
        "invoices_csv",
        "reports_dir",
    )
    resolved_paths: dict[str, Path] = {}
    for key in required_paths:
        val = paths_cfg.get(key)
        if not isinstance(val, str) or not val.strip():
            raise SettingsError(f"Thiếu đường dẫn bắt buộc 'paths.{key}' trong '{config_path}'.")
        resolved_paths[key] = Path(val.strip())

    min_width = _parse_positive_int(image_cfg.get("min_width"), "image.min_width")
    min_height = _parse_positive_int(image_cfg.get("min_height"), "image.min_height")

    lang = tess_cfg.get("lang")
    if not isinstance(lang, str) or not lang.strip():
        raise SettingsError("Tham số 'tesseract.lang' phải là chuỗi không rỗng.")
    psm = _parse_positive_int(tess_cfg.get("psm"), "tesseract.psm")
    cmd_raw = tess_cfg.get("cmd")
    if cmd_raw is not None and (not isinstance(cmd_raw, str) or not cmd_raw.strip()):
        raise SettingsError("Tham số 'tesseract.cmd' phải là null hoặc chuỗi đường dẫn hợp lệ.")

    threshold_method = prep_cfg.get("threshold_method", "otsu")
    if threshold_method not in ("otsu", "adaptive"):
        raise SettingsError(
            "Tham số 'preprocess.threshold_method' chỉ chấp nhận 'otsu' hoặc 'adaptive'."
        )
    max_deskew = prep_cfg.get("max_deskew_degrees", 5.0)
    if isinstance(max_deskew, bool) or not isinstance(max_deskew, (int, float)) or max_deskew < 0:
        raise SettingsError("Tham số 'preprocess.max_deskew_degrees' phải là số >= 0.")

    preprocess = PreprocessConfig(
        grayscale=bool(prep_cfg.get("grayscale", True)),
        binarize=bool(prep_cfg.get("binarize", True)),
        threshold_method=threshold_method,
        deskew=bool(prep_cfg.get("deskew", True)),
        max_deskew_degrees=float(max_deskew),
    )

    parsed_labels: dict[str, tuple[str, ...]] = {}
    for field_name in FIELD_NAMES:
        raw_list = labels_cfg.get(field_name)
        if not isinstance(raw_list, list) or not raw_list:
            raise SettingsError(
                f"Danh sách nhãn 'field_labels.{field_name}' phải là list không rỗng."
            )
        cleaned_items = tuple(
            item.strip() for item in raw_list if isinstance(item, str) and item.strip()
        )
        if not cleaned_items:
            raise SettingsError(
                f"Danh sách nhãn 'field_labels.{field_name}' không có chuỗi hợp lệ."
            )
        parsed_labels[field_name] = cleaned_items

    dsn = os.environ.get(dsn_env, "").strip()
    if require_dsn and not dsn:
        raise SettingsError(
            f"Thiếu biến môi trường '{dsn_env}'. Hãy cấu hình chuỗi kết nối PostgreSQL trong .env."
        )

    return OcrSettings(
        raw_root=resolved_paths["raw_root"],
        images_dir=resolved_paths["images_dir"],
        labels_csv=resolved_paths["labels_csv"],
        preprocessed_dir=resolved_paths["preprocessed_dir"],
        ocr_text_dir=resolved_paths["ocr_text_dir"],
        invoices_csv=resolved_paths["invoices_csv"],
        reports_dir=resolved_paths["reports_dir"],
        min_image_width=min_width,
        min_image_height=min_height,
        tesseract_lang=lang.strip(),
        tesseract_psm=psm,
        tesseract_cmd=cmd_raw.strip() if isinstance(cmd_raw, str) else None,
        preprocess=preprocess,
        field_labels=parsed_labels,
        database_dsn=dsn,
    )
