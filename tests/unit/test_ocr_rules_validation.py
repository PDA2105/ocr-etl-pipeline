from __future__ import annotations

import pytest

from src.domain.ocr.rules import (
    build_extracted_field,
    validate_date,
    validate_field,
    validate_invoice_no,
    validate_total,
    validate_vendor,
)


def test_OCR_TC09_valid_date_normalized_to_iso() -> None:
    res = validate_date("12/01/2027")
    assert res.is_valid is True
    assert res.normalized == "2027-01-12"
    assert res.reason is None

    ext = build_extracted_field("date", "12/01/2027")
    assert ext.normalized == "2027-01-12"
    assert ext.needs_review is False


def test_OCR_TC10_impossible_calendar_date_flagged_for_review() -> None:
    res = validate_date("31/02/2027")
    assert res.is_valid is False
    assert res.normalized is None
    assert res.reason == "BAD_DATE"

    ext = build_extracted_field("date", "31/02/2027")
    assert ext.normalized is None
    assert ext.needs_review is True


def test_OCR_TC08_missing_total_vnd_marks_needs_review_without_guessing() -> None:
    ext_none = build_extracted_field("total_vnd", None)
    assert ext_none.raw is None
    assert ext_none.normalized is None
    assert ext_none.needs_review is True

    ext_blank = build_extracted_field("total_vnd", "   ")
    assert ext_blank.raw is None
    assert ext_blank.normalized is None
    assert ext_blank.needs_review is True


def test_validate_total_rejects_negative_and_non_integer() -> None:
    neg = validate_total("-1")
    assert neg.is_valid is False
    assert neg.normalized is None
    assert neg.reason == "NEGATIVE_AMOUNT"

    non_int = validate_total("12.50")
    assert non_int.is_valid is False
    assert non_int.reason == "NOT_INTEGER"

    zero = validate_total("0")
    assert zero.is_valid is True
    assert zero.normalized == "0"


def test_validate_invoice_no_vendor_and_dispatcher() -> None:
    assert validate_invoice_no("  INV-001 ").normalized == "INV-001"
    assert validate_invoice_no(" ").reason == "EMPTY"
    assert validate_vendor("  Công ty  A ").normalized == "Công ty A"
    assert validate_vendor(None).reason == "EMPTY"

    assert validate_field("total_vnd", "1.250.000").normalized == "1250000"
    with pytest.raises(ValueError):
        validate_field("unknown_field", "abc")  # type: ignore[arg-type]
