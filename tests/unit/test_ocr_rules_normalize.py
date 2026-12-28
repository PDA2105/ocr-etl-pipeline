from __future__ import annotations

from datetime import date

from src.domain.ocr.rules import (
    normalize_amount,
    normalize_text,
    parse_date,
    to_iso,
)


def test_normalize_text_collapses_spaces_and_handles_empty() -> None:
    assert normalize_text(None) is None
    assert normalize_text("") is None
    assert normalize_text("   \t\n  ") is None
    assert normalize_text("  Công   ty   TNHH   ABC  ") == "Công ty TNHH ABC"


def test_OCR_TC07_normalize_amount_vnd() -> None:
    assert normalize_amount("1.250.000") == 1250000
    assert normalize_amount("1,250,000") == 1250000
    assert normalize_amount("1 250 000 đ") == 1250000
    assert normalize_amount("1.250.000 VND") == 1250000
    assert normalize_amount("1.250.000đ") == 1250000
    assert normalize_amount("0") == 0


def test_normalize_amount_preserves_negative_and_rejects_non_integers() -> None:
    assert normalize_amount("-1") == -1
    assert normalize_amount("-1.250.000 VND") == -1250000
    assert normalize_amount(None) is None
    assert normalize_amount("") is None
    assert normalize_amount("12.5") is None
    assert normalize_amount("1.25.000") is None
    assert normalize_amount("12abc") is None


def test_parse_date_and_to_iso_handles_valid_and_invalid_calendar_dates() -> None:
    d1 = parse_date("12/01/2027")
    assert d1 == date(2027, 1, 12)
    assert to_iso(d1) == "2027-01-12"

    assert parse_date("5-9-2027") == date(2027, 9, 5)
    assert parse_date("05.09.2027") == date(2027, 9, 5)
    assert parse_date("2027-01-12") == date(2027, 1, 12)
    assert parse_date("29/02/2028") == date(2028, 2, 29)

    assert parse_date("31/02/2027") is None
    assert parse_date("29/02/2027") is None
    assert parse_date("12/01-2027") is None
    assert parse_date("") is None
    assert parse_date(None) is None
