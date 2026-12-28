from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime

from src.domain.ocr.models import (
    FIELD_NAMES,
    Correction,
    DocScore,
    EffectiveField,
    ExtractedField,
    FieldName,
    GroupScore,
    InvoiceExtraction,
    LabelRecord,
    QualityType,
    ValidationResult,
)

# ==============================================================================
# 2.1. Chuẩn hóa dữ liệu thô (Văn bản, Tiền VND, Ngày tháng ISO)
# ==============================================================================

_CURRENCY_SUFFIX_RE = re.compile(r"\s*(?:vn[đd]|[đ₫])\s*$", re.IGNORECASE)
_PLAIN_INT_RE = re.compile(r"^([+-]?)\s*(\d+)$")
_GROUPED_INT_RE = re.compile(r"^([+-]?)\s*(\d{1,3}(?:([., ])\d{3})+)$")
_DMY_DATE_RE = re.compile(r"^(\d{1,2})([/.-])(\d{1,2})\2(\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def normalize_text(value: str | None) -> str | None:
    """Xóa khoảng trắng hai đầu, gộp khoảng trắng liên tiếp; chuỗi rỗng trả về None."""
    if value is None:
        return None
    collapsed = " ".join(value.split())
    return collapsed if collapsed else None


def normalize_amount(raw: str | None) -> int | None:
    """Chuẩn hóa chuỗi tiền VND (có dấu '.', ',', khoảng trắng phân tách nghìn) về int.

    Giữ nguyên dấu âm (ví dụ '-1' -> -1) để bộ kiểm tra phân biệt NEGATIVE_AMOUNT với NOT_INTEGER.
    Trả về None nếu rỗng, có chữ cái lạ hoặc là số thập phân lẻ (ví dụ '12.5').
    """
    cleaned = normalize_text(raw)
    if cleaned is None:
        return None

    without_currency = _CURRENCY_SUFFIX_RE.sub("", cleaned).strip()
    if not without_currency:
        return None

    plain_match = _PLAIN_INT_RE.match(without_currency)
    if plain_match:
        sign, digits = plain_match.groups()
        return int(f"{sign}{digits}")

    grouped_match = _GROUPED_INT_RE.match(without_currency)
    if grouped_match:
        sign, grouped_digits, sep = grouped_match.groups()
        digits = grouped_digits.replace(sep, "")
        return int(f"{sign}{digits}")

    return None


def parse_date(raw: str | None) -> date | None:
    """Phân tích ngày dạng 'dd/mm/yyyy' (hoặc '-', '.') và 'YYYY-MM-DD'.

    Trả về None nếu sai định dạng hoặc ngày không có thật trên lịch (ví dụ 31/02/2027).
    """
    cleaned = normalize_text(raw)
    if cleaned is None:
        return None

    iso_match = _ISO_DATE_RE.match(cleaned)
    if iso_match:
        year, month, day = (int(part) for part in iso_match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            return None

    dmy_match = _DMY_DATE_RE.match(cleaned)
    if dmy_match:
        day_s, _sep, month_s, year_s = dmy_match.groups()
        try:
            return date(int(year_s), int(month_s), int(day_s))
        except ValueError:
            return None

    return None


def to_iso(d: date) -> str:
    """Định dạng đối tượng date sang chuỗi chuẩn ISO 'YYYY-MM-DD'."""
    return d.isoformat()


# ==============================================================================
# 2.2. Kiểm tra tính hợp lệ của 4 trường & dựng ExtractedField
# ==============================================================================


def validate_invoice_no(raw: str | None) -> ValidationResult:
    norm = normalize_text(raw)
    if norm is None:
        return ValidationResult("invoice_no", False, None, "EMPTY")
    return ValidationResult("invoice_no", True, norm, None)


def validate_date(raw: str | None) -> ValidationResult:
    norm = normalize_text(raw)
    if norm is None:
        return ValidationResult("date", False, None, "EMPTY")
    parsed = parse_date(norm)
    if parsed is None:
        return ValidationResult("date", False, None, "BAD_DATE")
    return ValidationResult("date", True, to_iso(parsed), None)


def validate_vendor(raw: str | None) -> ValidationResult:
    norm = normalize_text(raw)
    if norm is None:
        return ValidationResult("vendor", False, None, "EMPTY")
    return ValidationResult("vendor", True, norm, None)


def validate_total(raw: str | None) -> ValidationResult:
    norm = normalize_text(raw)
    if norm is None:
        return ValidationResult("total_vnd", False, None, "EMPTY")
    amount = normalize_amount(norm)
    if amount is None:
        return ValidationResult("total_vnd", False, None, "NOT_INTEGER")
    if amount < 0:
        return ValidationResult("total_vnd", False, None, "NEGATIVE_AMOUNT")
    return ValidationResult("total_vnd", True, str(amount), None)


def validate_field(field: FieldName, raw: str | None) -> ValidationResult:
    if field == "invoice_no":
        return validate_invoice_no(raw)
    if field == "date":
        return validate_date(raw)
    if field == "vendor":
        return validate_vendor(raw)
    if field == "total_vnd":
        return validate_total(raw)
    raise ValueError(f"Trường không được hỗ trợ: {field}")


def build_extracted_field(field: FieldName, raw: str | None) -> ExtractedField:
    """Chuyển chuỗi thô từ parser thành ExtractedField, không tự đoán giá trị thiếu."""
    result = validate_field(field, raw)
    stored_raw = None if normalize_text(raw) is None else raw
    return ExtractedField(
        field=field,
        raw=stored_raw,
        normalized=result.normalized,
        needs_review=not result.is_valid,
    )


# ==============================================================================
# 2.3. Gộp vết hiệu chỉnh (before/after) & Kiểm tra hoàn tất chứng từ
# ==============================================================================


def _correction_sort_key(item: tuple[int, Correction]) -> tuple[int, float, int]:
    idx, corr = item
    if corr.edited_at is None:
        return (1, 0.0, idx)
    ts = (
        corr.edited_at.timestamp()
        if isinstance(corr.edited_at, datetime)
        else 0.0
    )
    return (0, ts, idx)


def resolve_effective_fields(
    extraction: InvoiceExtraction,
    corrections: Sequence[Correction],
) -> dict[FieldName, EffectiveField]:
    """Tính giá trị hiệu lực cho 4 trường: hiệu chỉnh mới nhất thắng OCR gốc."""
    latest_by_field: dict[FieldName, Correction] = {}
    for _idx, corr in sorted(enumerate(corrections), key=_correction_sort_key):
        if corr.doc_id == extraction.doc_id and corr.field in FIELD_NAMES:
            latest_by_field[corr.field] = corr

    effective: dict[FieldName, EffectiveField] = {}
    for field_name in FIELD_NAMES:
        if field_name in latest_by_field:
            effective[field_name] = EffectiveField(
                field=field_name,
                value=latest_by_field[field_name].after_val,
                needs_review=False,
                corrected=True,
            )
        else:
            ext = extraction.fields.get(field_name)
            if ext is None:
                effective[field_name] = EffectiveField(
                    field=field_name,
                    value=None,
                    needs_review=True,
                    corrected=False,
                )
            else:
                effective[field_name] = EffectiveField(
                    field=field_name,
                    value=ext.normalized,
                    needs_review=ext.needs_review,
                    corrected=False,
                )
    return effective


def missing_or_invalid(
    effective: Mapping[FieldName, EffectiveField],
) -> list[FieldName]:
    """Liệt kê các trường đang thiếu hoặc không hợp lệ theo thứ tự FIELD_NAMES."""
    bad_fields: list[FieldName] = []
    for field_name in FIELD_NAMES:
        eff = effective.get(field_name)
        if eff is None or eff.needs_review or eff.value is None:
            bad_fields.append(field_name)
        elif not validate_field(field_name, eff.value).is_valid:
            bad_fields.append(field_name)
    return bad_fields


def is_complete(effective: Mapping[FieldName, EffectiveField]) -> bool:
    """Chứng từ chỉ hoàn tất khi cả 4 trường đều có giá trị hiệu lực hợp lệ."""
    return len(missing_or_invalid(effective)) == 0


# ==============================================================================
# 2.4. Chấm điểm Exact Match tách nhóm chất lượng ảnh (clear / hard)
# ==============================================================================


def fields_equal(field: FieldName, predicted: str | None, label: str) -> bool:
    """So khớp giá trị trích xuất với nhãn chuẩn theo ngữ nghĩa từng trường."""
    if predicted is None:
        return False
    if field == "total_vnd":
        pred_amt = normalize_amount(predicted)
        lbl_amt = normalize_amount(label)
        return pred_amt is not None and pred_amt == lbl_amt
    if field == "date":
        pred_date = parse_date(predicted)
        lbl_date = parse_date(label)
        return pred_date is not None and pred_date == lbl_date
    pred_text = normalize_text(predicted)
    lbl_text = normalize_text(label)
    return pred_text is not None and pred_text == lbl_text


def score_document(
    doc_id: str,
    quality_type: QualityType,
    extraction: InvoiceExtraction,
    label: LabelRecord,
) -> DocScore:
    """Chấm điểm Exact Match cho 1 chứng từ dựa trên kết quả OCR gốc (chia cho 4)."""
    expected_map: dict[FieldName, str] = {
        "invoice_no": label.invoice_no,
        "date": to_iso(label.date),
        "vendor": label.vendor,
        "total_vnd": str(label.total_vnd),
    }
    correct_fields: dict[FieldName, bool] = {}
    for field_name in FIELD_NAMES:
        ext = extraction.fields.get(field_name)
        predicted = ext.normalized if ext is not None else None
        correct_fields[field_name] = fields_equal(
            field_name, predicted, expected_map[field_name]
        )

    matched_count = sum(1 for matched in correct_fields.values() if matched)
    return DocScore(
        doc_id=doc_id,
        quality_type=quality_type,
        correct_fields=correct_fields,
        exact_match=matched_count / len(FIELD_NAMES),
    )


def _compute_group_score(
    group_label: QualityType | str,
    bucket: Sequence[DocScore],
) -> GroupScore | None:
    if not bucket:
        return None
    count = len(bucket)
    avg_exact = sum(item.exact_match for item in bucket) / count
    per_field = {
        field_name: sum(
            1 for item in bucket if item.correct_fields.get(field_name, False)
        )
        / count
        for field_name in FIELD_NAMES
    }
    return GroupScore(
        quality_type=group_label,  # type: ignore[arg-type]
        doc_count=count,
        exact_match=avg_exact,
        per_field_accuracy=per_field,
    )


def aggregate_scores(
    scores: Sequence[DocScore],
) -> dict[QualityType, GroupScore | None]:
    """Gộp điểm Exact Match và độ chính xác từng trường tách riêng 'clear' và 'hard'."""
    clear_docs = [s for s in scores if s.quality_type == "clear"]
    hard_docs = [s for s in scores if s.quality_type == "hard"]
    return {
        "clear": _compute_group_score("clear", clear_docs),
        "hard": _compute_group_score("hard", hard_docs),
    }


def overall_score(scores: Sequence[DocScore]) -> GroupScore | None:
    """Tính điểm tổng hợp trên toàn bộ chứng từ được chấm."""
    return _compute_group_score("all", scores)


def evaluation_limitations(
    by_quality: Mapping[QualityType, GroupScore | None],
    test_doc_count: int,
    min_test_size: int = 15,
) -> list[str]:
    """Phát hiện giới hạn tập đánh giá (thiếu mẫu 'hard' hoặc tập test < 15 ảnh)."""
    limitations: list[str] = []
    hard_score = by_quality.get("hard")
    if hard_score is None or hard_score.doc_count == 0:
        limitations.append("NO_HARD_SAMPLES")
    if test_doc_count < min_test_size:
        limitations.append("TEST_SET_TOO_SMALL")
    return limitations
