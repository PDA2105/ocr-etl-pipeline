from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.domain.ocr.models import Correction, InvoiceExtraction
from src.domain.ocr.rules import (
    build_extracted_field,
    is_complete,
    missing_or_invalid,
    resolve_effective_fields,
)


def _sample_extraction(date_raw: str | None = "12/01/2027") -> InvoiceExtraction:
    return InvoiceExtraction(
        doc_id="INV-001",
        fields={
            "invoice_no": build_extracted_field("invoice_no", "HD-001"),
            "date": build_extracted_field("date", date_raw),
            "vendor": build_extracted_field("vendor", "Cty Nhầm OCR"),
            "total_vnd": build_extracted_field("total_vnd", "1.250.000"),
        },
    )


def test_resolve_effective_fields_without_corrections_matches_extraction() -> None:
    extraction = _sample_extraction()
    effective = resolve_effective_fields(extraction, corrections=[])

    assert is_complete(effective) is True
    assert missing_or_invalid(effective) == []
    assert effective["vendor"].value == "Cty Nhầm OCR"
    assert effective["vendor"].corrected is False
    assert effective["vendor"].needs_review is False


def test_resolve_effective_fields_picks_latest_correction_and_clears_review_flag() -> None:
    extraction = _sample_extraction(date_raw="31/02/2027")
    t0 = datetime(2027, 1, 12, 8, 0, tzinfo=timezone.utc)
    corrections = [
        Correction(
            doc_id="INV-001",
            field="vendor",
            before_val="Cty Nhầm OCR",
            after_val="Công ty Lần 1",
            edited_at=t0,
        ),
        Correction(
            doc_id="INV-001",
            field="vendor",
            before_val="Công ty Lần 1",
            after_val="Công ty TNHH Chuẩn",
            edited_at=t0 + timedelta(minutes=5),
        ),
        Correction(
            doc_id="INV-001",
            field="date",
            before_val=None,
            after_val="2027-02-28",
            edited_at=t0 + timedelta(minutes=6),
        ),
    ]

    effective = resolve_effective_fields(extraction, corrections)
    assert effective["vendor"].value == "Công ty TNHH Chuẩn"
    assert effective["vendor"].corrected is True
    assert effective["vendor"].needs_review is False
    assert effective["date"].value == "2027-02-28"
    assert effective["date"].needs_review is False
    assert is_complete(effective) is True

    # OCR gốc trong extraction vẫn giữ nguyên không bị ghi đè
    assert extraction.fields["vendor"].normalized == "Cty Nhầm OCR"
    assert extraction.fields["date"].needs_review is True


def test_OCR_TC14_incomplete_invoice_missing_date_is_detected() -> None:
    extraction = _sample_extraction(date_raw=None)
    effective = resolve_effective_fields(extraction, corrections=[])

    assert is_complete(effective) is False
    assert missing_or_invalid(effective) == ["date"]
