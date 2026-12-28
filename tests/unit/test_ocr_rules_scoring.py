from __future__ import annotations

from datetime import date

from src.domain.ocr.models import InvoiceExtraction, LabelRecord
from src.domain.ocr.rules import (
    aggregate_scores,
    build_extracted_field,
    evaluation_limitations,
    fields_equal,
    overall_score,
    score_document,
)


def _make_label(doc_id: str = "INV-001") -> LabelRecord:
    return LabelRecord(
        doc_id=doc_id,
        invoice_no="HD-2027-01",
        date=date(2027, 1, 12),
        vendor="Công ty TNHH Sao Mai",
        total_vnd=1250000,
    )


def test_OCR_TC15_three_of_four_correct_fields_scores_75_percent() -> None:
    label = _make_label("INV-001")
    extraction = InvoiceExtraction(
        doc_id="INV-001",
        fields={
            "invoice_no": build_extracted_field("invoice_no", "HD-2027-01"),
            "date": build_extracted_field("date", "12/01/2027"),
            "vendor": build_extracted_field("vendor", "Công ty TNHH Sao Hỏa"),  # sai 1 trường
            "total_vnd": build_extracted_field("total_vnd", "1.250.000"),
        },
    )

    score = score_document("INV-001", "clear", extraction, label)
    assert score.exact_match == 0.75
    assert score.correct_fields == {
        "invoice_no": True,
        "date": True,
        "vendor": False,
        "total_vnd": True,
    }


def test_OCR_TC16_no_hard_samples_reports_limitation_and_none_hard_group() -> None:
    label = _make_label("INV-001")
    perfect_extraction = InvoiceExtraction(
        doc_id="INV-001",
        fields={
            "invoice_no": build_extracted_field("invoice_no", "HD-2027-01"),
            "date": build_extracted_field("date", "12/01/2027"),
            "vendor": build_extracted_field("vendor", "  Công ty   TNHH Sao Mai "),
            "total_vnd": build_extracted_field("total_vnd", "1.250.000 đ"),
        },
    )

    s1 = score_document("INV-001", "clear", perfect_extraction, label)
    by_quality = aggregate_scores([s1])
    overall = overall_score([s1])
    limitations = evaluation_limitations(by_quality, test_doc_count=16, min_test_size=15)

    assert by_quality["clear"] is not None
    assert by_quality["clear"].exact_match == 1.0
    assert by_quality["hard"] is None
    assert overall is not None and overall.exact_match == 1.0
    assert "NO_HARD_SAMPLES" in limitations
    assert "TEST_SET_TOO_SMALL" not in limitations


def test_evaluation_limitations_flags_small_test_set_and_fields_equal_edge_cases() -> None:
    by_quality = aggregate_scores([])
    assert overall_score([]) is None

    limitations = evaluation_limitations(by_quality, test_doc_count=10, min_test_size=15)
    assert limitations == ["NO_HARD_SAMPLES", "TEST_SET_TOO_SMALL"]

    assert fields_equal("total_vnd", "1.250.000", "1250000") is True
    assert fields_equal("date", "12/01/2027", "2027-01-12") is True
    assert fields_equal("vendor", None, "Công ty A") is False
