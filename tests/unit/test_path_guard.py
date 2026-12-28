from __future__ import annotations

from pathlib import Path

import pytest

from src.domain.ocr.models import RawDataProtectedError
from src.infrastructure.storage.path_guard import PathGuard


def test_path_guard_blocks_raw_zone_files_and_subdirectories(tmp_path: Path) -> None:
    raw_root = tmp_path / "data" / "raw"
    guard = PathGuard(raw_root)

    protected_paths = [
        raw_root,
        raw_root / "ocr_images" / "x.png",
        raw_root / "etl_sources" / "branch_a.csv",
        raw_root / "ocr_labels.csv",
    ]
    for target in protected_paths:
        assert guard.is_protected(target) is True
        with pytest.raises(RawDataProtectedError):
            guard.ensure_writable(target)
        assert not target.exists()


def test_path_guard_blocks_parent_traversal_and_case_variants(tmp_path: Path) -> None:
    raw_root = tmp_path / "data" / "raw"
    guard = PathGuard(raw_root)

    traversal = tmp_path / "data" / "processed" / ".." / "raw" / "ocr_images" / "x.png"
    upper_case = tmp_path / "DATA" / "RAW" / "OCR_IMAGES" / "X.PNG"

    for target in (traversal, upper_case):
        assert guard.is_protected(target) is True
        with pytest.raises(RawDataProtectedError):
            guard.ensure_writable(target)


def test_path_guard_allows_processed_reports_and_non_raw_siblings(tmp_path: Path) -> None:
    raw_root = tmp_path / "data" / "raw"
    guard = PathGuard(raw_root)

    allowed_paths = [
        tmp_path / "data" / "processed" / "ocr_invoices.csv",
        tmp_path / "data" / "processed" / "ocr_preprocessed" / "INV-001.png",
        tmp_path / "data" / "reports" / "ocr_exact_match.json",
        tmp_path / "data" / "raw_backup" / "note.txt",
    ]
    for target in allowed_paths:
        assert guard.is_protected(target) is False
        assert guard.ensure_writable(target) == target
