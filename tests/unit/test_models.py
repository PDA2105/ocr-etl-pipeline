from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime, timezone

import pytest

from src.domain.ocr.models import (
    FIELD_NAMES,
    Correction,
    DocScore,
    EffectiveField,
    EvaluationReport,
    ExtractedField,
    FieldValidationError,
    GroupScore,
    ImageInfo,
    ImageRecord,
    InvalidImageError,
    InvoiceExtraction,
    LabelRecord,
    OcrEngineError,
    RawDataProtectedError,
    ValidationResult,
)


def test_field_names_contains_four_canonical_fields() -> None:
    assert FIELD_NAMES == ("invoice_no", "date", "vendor", "total_vnd")
    assert len(FIELD_NAMES) == 4


def test_domain_exceptions_preserve_context() -> None:
    err = FieldValidationError("total_vnd", "NEGATIVE_AMOUNT")
    assert err.field == "total_vnd"
    assert err.reason == "NEGATIVE_AMOUNT"
    assert "total_vnd" in str(err)
    assert "NEGATIVE_AMOUNT" in str(err)

    assert issubclass(InvalidImageError, Exception)
    assert issubclass(RawDataProtectedError, Exception)
    assert issubclass(OcrEngineError, Exception)


def test_all_domain_dataclasses_are_frozen() -> None:
    info = ImageInfo(width=800, height=1200, format="PNG")
    rec = ImageRecord(
        doc_id="INV-001",
        path="dev/INV-001.png",
        template_id="TPL1",
        split_set="dev",
        quality_type="clear",
    )
    val = ValidationResult(
        field="total_vnd", is_valid=True, normalized="1250000", reason=None
    )
    ext_field = ExtractedField(
        field="total_vnd", raw="1.250.000", normalized="1250000", needs_review=False
    )
    extraction = InvoiceExtraction(doc_id="INV-001", fields={"total_vnd": ext_field})
    corr = Correction(
        doc_id="INV-001",
        field="vendor",
        before_val="Cty A",
        after_val="Công ty TNHH A",
        edited_at=datetime.now(timezone.utc),
    )
    eff = EffectiveField(
        field="vendor", value="Công ty TNHH A", needs_review=False, corrected=True
    )
    label = LabelRecord(
        doc_id="INV-001",
        invoice_no="HD-001",
        date=date(2027, 1, 12),
        vendor="Công ty TNHH A",
        total_vnd=1250000,
    )
    doc_score = DocScore(
        doc_id="INV-001",
        quality_type="clear",
        correct_fields={f: True for f in FIELD_NAMES},
        exact_match=1.0,
    )
    group_score = GroupScore(
        quality_type="clear",
        doc_count=1,
        exact_match=1.0,
        per_field_accuracy={f: 1.0 for f in FIELD_NAMES},
    )
    report = EvaluationReport(
        split_set="test",
        overall=group_score,
        by_quality={"clear": group_score, "hard": None},
    )

    instances_and_attrs = [
        (info, "width", 100),
        (rec, "doc_id", "INV-002"),
        (val, "is_valid", False),
        (ext_field, "needs_review", True),
        (extraction, "doc_id", "INV-002"),
        (corr, "after_val", "Khác"),
        (eff, "corrected", False),
        (label, "total_vnd", 0),
        (doc_score, "exact_match", 0.5),
        (group_score, "doc_count", 2),
        (report, "split_set", "dev"),
    ]
    for instance, attr_name, new_value in instances_and_attrs:
        with pytest.raises(FrozenInstanceError):
            setattr(instance, attr_name, new_value)
