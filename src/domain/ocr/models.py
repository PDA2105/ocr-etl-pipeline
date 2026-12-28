from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

FieldName = Literal["invoice_no", "date", "vendor", "total_vnd"]
FIELD_NAMES: tuple[FieldName, ...] = ("invoice_no", "date", "vendor", "total_vnd")
SplitSet = Literal["dev", "test"]
QualityType = Literal["clear", "hard"]
TemplateId = Literal["TPL1", "TPL2"]


class InvalidImageError(Exception):
    """Ném khi tệp ảnh không đọc được, sai định dạng hoặc nhỏ hơn kích thước tối thiểu (TC02)."""


class RawDataProtectedError(Exception):
    """Ném khi có thao tác ghi/sửa/xóa xâm phạm vùng dữ liệu bất biến data/raw/."""


class OcrEngineError(Exception):
    """Ném khi Tesseract OCR không khả dụng hoặc thiếu gói ngôn ngữ."""


class FieldValidationError(Exception):
    """Ném khi giá trị hiệu chỉnh không vượt qua quy tắc kiểm tra trường (TC12)."""

    def __init__(self, field: FieldName, reason: str) -> None:
        self.field: FieldName = field
        self.reason: str = reason
        super().__init__(f"Giá trị không hợp lệ cho trường '{field}': {reason}")


@dataclass(frozen=True)
class ImageInfo:
    width: int
    height: int
    format: Literal["PNG", "JPEG"]


@dataclass(frozen=True)
class ImageRecord:
    doc_id: str
    path: str
    template_id: TemplateId
    split_set: SplitSet
    quality_type: QualityType


@dataclass(frozen=True)
class ValidationResult:
    field: FieldName
    is_valid: bool
    normalized: str | None
    reason: str | None


@dataclass(frozen=True)
class ExtractedField:
    field: FieldName
    raw: str | None
    normalized: str | None
    needs_review: bool


@dataclass(frozen=True)
class InvoiceExtraction:
    doc_id: str
    fields: dict[FieldName, ExtractedField]


@dataclass(frozen=True)
class Correction:
    doc_id: str
    field: FieldName
    before_val: str | None
    after_val: str
    edited_at: datetime | None = None


@dataclass(frozen=True)
class EffectiveField:
    field: FieldName
    value: str | None
    needs_review: bool
    corrected: bool


@dataclass(frozen=True)
class LabelRecord:
    doc_id: str
    invoice_no: str
    date: date
    vendor: str
    total_vnd: int


@dataclass(frozen=True)
class DocScore:
    doc_id: str
    quality_type: QualityType
    correct_fields: dict[FieldName, bool]
    exact_match: float


@dataclass(frozen=True)
class GroupScore:
    quality_type: QualityType | Literal["all"]
    doc_count: int
    exact_match: float
    per_field_accuracy: dict[FieldName, float]


@dataclass(frozen=True)
class EvaluationReport:
    split_set: SplitSet
    overall: GroupScore | None
    by_quality: dict[QualityType, GroupScore | None]
    skipped_unlabeled: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
