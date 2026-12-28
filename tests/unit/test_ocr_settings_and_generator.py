from __future__ import annotations

import csv
import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

from scripts.generate_ocr_sample_data import (
    LABELS_CSV_COLUMNS,
    WATERMARK_TEXT,
    _build_printed_field_lines,
    build_specs,
    main,
    render_invoice,
    write_dataset,
)
from src.domain.ocr.rules import build_extracted_field, validate_field
from src.infrastructure.config.settings_loader import SettingsError, load_ocr_settings


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_load_ocr_settings_reads_project_yaml_and_enforces_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_DSN", raising=False)
    with pytest.raises(SettingsError, match="DATABASE_DSN"):
        load_ocr_settings(Path("configs/settings.yaml"), require_dsn=True)

    offline_cfg = load_ocr_settings(Path("configs/settings.yaml"), require_dsn=False)
    assert offline_cfg.database_dsn == ""
    assert offline_cfg.images_dir == Path("data/raw/ocr_images")
    assert offline_cfg.labels_csv == Path("data/raw/ocr_labels.csv")
    assert offline_cfg.min_image_width == 200
    assert offline_cfg.preprocess.threshold_method == "otsu"

    monkeypatch.setenv("DATABASE_DSN", "postgresql://user:pass@127.0.0.1:5432/ocr_etl")
    online_cfg = load_ocr_settings(Path("configs/settings.yaml"), require_dsn=True)
    assert online_cfg.database_dsn == "postgresql://user:pass@127.0.0.1:5432/ocr_etl"
    assert set(online_cfg.field_labels.keys()) == {
        "invoice_no",
        "date",
        "vendor",
        "total_vnd",
    }


def test_load_ocr_settings_rejects_missing_or_invalid_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_DSN", "postgresql://user:pass@127.0.0.1:5432/ocr_etl")
    with pytest.raises(SettingsError):
        load_ocr_settings(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text(
        """
paths:
  raw_root: data/raw
  images_dir: data/raw/ocr_images
  labels_csv: data/raw/ocr_labels.csv
  preprocessed_dir: data/processed/ocr_preprocessed
  ocr_text_dir: data/processed/ocr_text
  invoices_csv: data/processed/ocr_invoices.csv
  reports_dir: data/reports
image:
  min_width: -10
  min_height: 200
tesseract:
  lang: vie+eng
  psm: 6
preprocess:
  threshold_method: invalid_mode
field_labels:
  invoice_no: ["Số HĐ"]
  date: ["Ngày"]
  vendor: ["Đơn vị"]
  total_vnd: ["Tổng tiền"]
""",
        encoding="utf-8",
    )
    with pytest.raises(SettingsError):
        load_ocr_settings(bad_yaml)


def test_build_specs_sixty_invoices_unique_amounts_and_full_case_coverage() -> None:
    specs_a = build_specs(count=60, seed=42)
    specs_b = build_specs(count=60, seed=42)
    assert specs_a == specs_b
    assert len(specs_a) == 60

    # Toàn bộ 60 hóa đơn phải có 60 mức tổng tiền duy nhất (không lặp lại)
    unique_totals = {s.label.total_vnd for s in specs_a}
    assert len(unique_totals) == 60

    assert {s.template_id for s in specs_a} == {"TPL1", "TPL2"}
    assert {s.font_style for s in specs_a} == {"sans", "serif", "mono"}
    assert {s.degradation_mode for s in specs_a if s.quality_type == "hard"} == {
        "skew_grain",
        "blur_defocus",
        "font_dropout_streak",
        "jpeg_low_res",
    }
    assert {s.data_case for s in specs_a} == {
        "clean_standard",
        "dirty_recoverable",
        "error_wrong_sum",
        "error_corrupted_amount",
        "error_negative_amount",
        "error_bad_date",
    }

    dev_specs = [s for s in specs_a if s.split_set == "dev"]
    test_specs = [s for s in specs_a if s.split_set == "test"]
    assert len(dev_specs) == 42 and len(test_specs) == 18
    assert len(test_specs) >= 15
    assert {s.quality_type for s in dev_specs} == {"clear", "hard"}
    assert {s.quality_type for s in test_specs} == {"clear", "hard"}
    assert {s.label.invoice_no for s in dev_specs}.isdisjoint(
        {s.label.invoice_no for s in test_specs}
    )


def test_dirty_recoverable_cases_normalize_to_ground_truth_and_errors_flag_review() -> None:
    specs = build_specs(count=60, seed=42)

    dirty_specs = [s for s in specs if s.data_case == "dirty_recoverable"]
    assert len(dirty_specs) >= 10
    for spec in dirty_specs:
        l_inv, l_date, l_vendor, l_total = _build_printed_field_lines(spec)
        raw_inv = l_inv.split(":", 1)[1]
        raw_date = l_date.split(":", 1)[1]
        raw_vendor = l_vendor.split(":", 1)[1]
        raw_total = l_total.split(":", 1)[1]

        assert validate_field("invoice_no", raw_inv).normalized == spec.label.invoice_no
        assert validate_field("date", raw_date).normalized == spec.label.date.isoformat()
        assert validate_field("vendor", raw_vendor).normalized == spec.label.vendor
        assert validate_field("total_vnd", raw_total).normalized == str(spec.label.total_vnd)

    # Kiểm tra các ca in lỗi cố ý phải kích hoạt needs_review hoặc lệch tổng so với mặt hàng
    for spec in specs:
        _l_inv, l_date, _l_vendor, l_total = _build_printed_field_lines(spec)
        raw_date = l_date.split(":", 1)[1]
        raw_total = l_total.split(":", 1)[1]

        if spec.data_case in ("error_negative_amount", "error_corrupted_amount"):
            assert build_extracted_field("total_vnd", raw_total).needs_review is True
        elif spec.data_case == "error_bad_date":
            assert build_extracted_field("date", raw_date).needs_review is True
        elif spec.data_case == "error_wrong_sum":
            extracted_total = validate_field("total_vnd", raw_total).normalized
            assert extracted_total != str(spec.label.total_vnd)
            assert sum(q * p for _, q, p in spec.items) == spec.label.total_vnd


def test_render_invoice_covers_all_degradation_modes_and_watermarks() -> None:
    specs = build_specs(count=60, seed=42)
    sample_by_mode = {}
    for s in specs:
        sample_by_mode.setdefault((s.template_id, s.degradation_mode), s)

    for (_tpl, _mode), spec in sample_by_mode.items():
        drawn_texts: list[str] = []
        orig_text = ImageDraw.ImageDraw.text

        def _spy_text(
            self: ImageDraw.ImageDraw, xy: object, text: str, *args: object, **kwargs: object
        ) -> object:
            drawn_texts.append(str(text))
            return orig_text(self, xy, text, *args, **kwargs)  # type: ignore[arg-type]

        with patch.object(ImageDraw.ImageDraw, "text", _spy_text):
            img = render_invoice(spec)

        assert img.width >= 800 and img.height >= 1100
        assert any(WATERMARK_TEXT in t for t in drawn_texts)


def test_write_dataset_creates_60_images_and_refuses_overwrite(tmp_path: Path) -> None:
    images_dir = tmp_path / "data" / "raw" / "ocr_images"
    labels_csv = tmp_path / "data" / "raw" / "ocr_labels.csv"
    specs = build_specs(count=60, seed=42)

    write_dataset(images_dir, labels_csv, specs)

    png_files = sorted(images_dir.rglob("*.png"))
    assert len(png_files) == 60
    assert labels_csv.is_file()

    with Image.open(png_files[0]) as im:
        assert im.format == "PNG"
        assert im.width >= 200 and im.height >= 200

    with labels_csv.open("r", encoding="utf-8") as fp:
        reader = csv.DictReader(fp)
        assert tuple(reader.fieldnames or ()) == LABELS_CSV_COLUMNS
        rows = list(reader)
        assert len(rows) == 60

    before_hashes = {p: _sha256(p) for p in [labels_csv, *png_files]}
    with pytest.raises(FileExistsError):
        write_dataset(images_dir, labels_csv, specs)
    after_hashes = {p: _sha256(p) for p in [labels_csv, *png_files]}
    assert before_hashes == after_hashes


def test_generator_cli_exit_codes(tmp_path: Path) -> None:
    cfg = tmp_path / "settings.yaml"
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    rep_dir = tmp_path / "reports"
    cfg.write_text(
        f"""
paths:
  raw_root: {raw_dir.as_posix()}
  images_dir: {(raw_dir / 'ocr_images').as_posix()}
  labels_csv: {(raw_dir / 'ocr_labels.csv').as_posix()}
  preprocessed_dir: {(proc_dir / 'ocr_preprocessed').as_posix()}
  ocr_text_dir: {(proc_dir / 'ocr_text').as_posix()}
  invoices_csv: {(proc_dir / 'ocr_invoices.csv').as_posix()}
  reports_dir: {rep_dir.as_posix()}
image:
  min_width: 200
  min_height: 200
tesseract:
  lang: vie+eng
  psm: 6
  cmd: null
preprocess:
  grayscale: true
  binarize: true
  threshold_method: otsu
  deskew: true
  max_deskew_degrees: 5.0
field_labels:
  invoice_no: ["Số hóa đơn", "Mã hóa đơn"]
  date: ["Ngày", "Ngày lập"]
  vendor: ["Đơn vị", "Nhà cung cấp"]
  total_vnd: ["Tổng tiền", "Thành tiền"]
""",
        encoding="utf-8",
    )

    assert main(["--config", str(cfg), "--count", "8", "--seed", "42"]) == 0
    assert main(["--config", str(cfg), "--count", "8", "--seed", "42"]) == 2
