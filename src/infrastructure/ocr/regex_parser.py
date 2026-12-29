from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence

from src.domain.ocr.models import FIELD_NAMES, FieldName

__all__ = ["DEFAULT_FIELD_LABELS", "RegexFieldParser"]

DEFAULT_FIELD_LABELS: dict[FieldName, tuple[str, ...]] = {
    "invoice_no": (
        "Số hóa đơn",
        "So hoa don",
        "Số HĐ",
        "So HD",
        "Mã hóa đơn",
        "Ma hoa don",
    ),
    "date": (
        "Ngày lập",
        "Ngay lap",
        "Ngày HĐ",
        "Ngay HD",
        "Ngày",
        "Ngay",
    ),
    "vendor": (
        "Tên đơn vị",
        "Ten don vi",
        "Nhà cung cấp",
        "Nha cung cap",
        "Đơn vị",
        "Don vi",
    ),
    "total_vnd": (
        "Tổng tiền",
        "Tong tien",
        "Tổng cộng",
        "Tong cong",
        "Thành tiền",
        "Thanh tien",
    ),
}

_VN_CHAR_CLASSES: dict[str, str] = {
    "a": "[aàáảãạăằắẳẵặâầấẩẫậ]",
    "e": "[eèéẻẽẹêềếểễệ]",
    "i": "[iìíỉĩị]",
    "o": "[oòóỏõọôồốổỗộơờớởỡợ]",
    "u": "[uùúủũụưừứửữự]",
    "y": "[yỳýỷỹỵ]",
    "d": "[dđ]",
}

_TRAILING_BORDER_NOISE_RE = re.compile(r"\s*[|¦]+\s*$")


def _fold_vietnamese_ascii(text: str) -> str:
    """Đưa chuỗi tiếng Việt về dạng cơ sở không dấu viết thường để gom nhóm nhãn tương đương."""
    nfc = unicodedata.normalize("NFC", text).strip().lower()
    replaced = nfc.replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", replaced)
    without_marks = "".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    )
    return " ".join(without_marks.split())


def _folded_label_to_regex(folded_label: str) -> str:
    """Biến nhãn cơ sở (vd: 'so hoa don') thành biểu thức chính quy chịu lỗi rụng dấu OCR."""
    token_patterns: list[str] = []
    for token in folded_label.split():
        chars = [_VN_CHAR_CLASSES.get(ch, re.escape(ch)) for ch in token]
        token_patterns.append("".join(chars))
    return r"\s+".join(token_patterns)


def _clean_captured_raw(raw_value: str) -> str | None:
    """Loại bỏ nhiễu vạch khung dọc ở rìa dòng OCR; trả về None nếu phần giá trị rỗng."""
    trimmed = _TRAILING_BORDER_NOISE_RE.sub("", raw_value).strip()
    return trimmed if trimmed else None


class RegexFieldParser:
    """Tách 4 trường thô (`invoice_no`, `date`, `vendor`, `total_vnd`) từ văn bản OCR bằng Regex."""

    def __init__(
        self,
        field_labels: Mapping[str, Sequence[str]] | None = None,
    ) -> None:
        source_labels = DEFAULT_FIELD_LABELS if field_labels is None else field_labels
        self._separator_patterns: dict[FieldName, re.Pattern[str]] = {}
        self._space_fallback_patterns: dict[FieldName, re.Pattern[str]] = {}

        for field_name in FIELD_NAMES:
            raw_list = source_labels.get(field_name)
            if not raw_list:
                raise ValueError(f"Thiếu cấu hình danh sách nhãn cho trường '{field_name}'.")

            unique_folded: set[str] = set()
            for item in raw_list:
                if isinstance(item, str) and item.strip():
                    folded = _fold_vietnamese_ascii(item)
                    if folded:
                        unique_folded.add(folded)

            if not unique_folded:
                raise ValueError(f"Danh sách nhãn cho trường '{field_name}' không hợp lệ.")

            # Sắp xếp nhãn dài trước ('ngày lập' trước 'ngày', 'tên đơn vị' trước 'đơn vị')
            ordered_folded = sorted(unique_folded, key=len, reverse=True)
            alternation = "|".join(_folded_label_to_regex(lbl) for lbl in ordered_folded)

            # Nhánh chính: Có dấu phân cách rõ ràng (:, ;, =) sau nhãn
            self._separator_patterns[field_name] = re.compile(
                rf"^\s*(?:[|¦!•·\-*]\s*)?(?:{alternation})\s*[:;=]\s*(?P<val>.*?)\s*$",
                re.IGNORECASE,
            )

            # Nhánh dự phòng khi ảnh đứt nét làm mờ mất dấu ':' (không đoán bừa nếu dòng không có giá trị)
            self._space_fallback_patterns[field_name] = re.compile(
                rf"^\s*(?:[|¦!•·\-*]\s*)?(?:{alternation})(?=\s)\s+(?P<val>\S.*?)\s*$",
                re.IGNORECASE,
            )

    def parse_fields(self, raw_text: str) -> dict[FieldName, str | None]:
        """Trích xuất chuỗi thô của 4 trường; trường không tìm thấy luôn trả về None."""
        results: dict[FieldName, str | None] = {field: None for field in FIELD_NAMES}
        if not raw_text or not raw_text.strip():
            return results

        normalized_text = unicodedata.normalize("NFC", raw_text)
        lines = [line.strip() for line in normalized_text.splitlines() if line.strip()]
        if not lines:
            return results

        # Lượt 1: Ưu tiên các dòng có dấu phân cách ':', ';', '='
        matched_via_separator: set[FieldName] = set()
        saw_empty_separator: set[FieldName] = set()
        for line in lines:
            for field_name in FIELD_NAMES:
                if field_name in matched_via_separator:
                    continue
                match = self._separator_patterns[field_name].match(line)
                if match is not None:
                    cleaned_val = _clean_captured_raw(match.group("val"))
                    if cleaned_val is not None:
                        matched_via_separator.add(field_name)
                        results[field_name] = cleaned_val
                    else:
                        saw_empty_separator.add(field_name)

        # Lượt 2: Dự phòng cho trường chưa bắt được ở lượt 1 do mờ mất dấu ':'
        for field_name in FIELD_NAMES:
            if field_name in matched_via_separator or field_name in saw_empty_separator:
                continue
            for line in lines:
                match = self._space_fallback_patterns[field_name].match(line)
                if match is None:
                    continue
                candidate = _clean_captured_raw(match.group("val"))
                if candidate is None:
                    continue
                # Với tổng tiền không có dấu ':', yêu cầu phần giá trị có ít nhất 1 chữ số để tránh bắt nhầm tiêu đề cột
                if field_name == "total_vnd" and not any(ch.isdigit() for ch in candidate):
                    continue
                results[field_name] = candidate
                break

        return results
