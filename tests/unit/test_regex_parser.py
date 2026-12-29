from __future__ import annotations

import unicodedata

from scripts.generate_ocr_sample_data import _build_printed_field_lines, build_specs
from src.domain.ocr.models import FIELD_NAMES
from src.domain.ocr.rules import build_extracted_field
from src.infrastructure.ocr.regex_parser import RegexFieldParser


def test_OCR_TC06_parse_fields_returns_all_none_for_empty_or_whitespace_text() -> None:
    parser = RegexFieldParser()

    for blank_text in ("", "   ", "\n\t\r\n  "):
        parsed = parser.parse_fields(blank_text)
        assert set(parsed.keys()) == set(FIELD_NAMES)
        assert parsed == {
            "invoice_no": None,
            "date": None,
            "vendor": None,
            "total_vnd": None,
        }


def test_OCR_TC07_parse_total_vnd_and_normalize_to_integer_string() -> None:
    parser = RegexFieldParser()
    ocr_text = (
        "HÓA ĐƠN BÁN HÀNG\n"
        "MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN\n"
        "Số hóa đơn: HD-2027-0001\n"
        "Ngày: 12/01/2027\n"
        "Đơn vị: Công ty Cổ phần Phân phối Ánh Dương\n"
        "Tổng tiền: 1.250.000\n"
    )

    parsed = parser.parse_fields(ocr_text)
    assert parsed["invoice_no"] == "HD-2027-0001"
    assert parsed["date"] == "12/01/2027"
    assert parsed["vendor"] == "Công ty Cổ phần Phân phối Ánh Dương"
    assert parsed["total_vnd"] == "1.250.000"

    total_field = build_extracted_field("total_vnd", parsed["total_vnd"])
    assert total_field.raw == "1.250.000"
    assert total_field.normalized == "1250000"
    assert total_field.needs_review is False


def test_OCR_TC08_missing_total_vnd_returns_none_and_flags_needs_review() -> None:
    parser = RegexFieldParser()
    ocr_text_without_total = (
        "HÓA ĐƠN BÁN HÀNG\n"
        "Mã hóa đơn: POS-2027-0019\n"
        "Ngày lập: 15/02/2027\n"
        "Nhà cung cấp: Đại lý Gia dụng Hùng Cường\n"
        "Sản phẩm        Đơn giá    SL    T.Tiền\n"
        "Kệ sắt 4 tầng   875,000    1     875,000\n"
    )

    parsed = parser.parse_fields(ocr_text_without_total)
    assert parsed["invoice_no"] == "POS-2027-0019"
    assert parsed["date"] == "15/02/2027"
    assert parsed["vendor"] == "Đại lý Gia dụng Hùng Cường"
    assert parsed["total_vnd"] is None

    total_field = build_extracted_field("total_vnd", parsed["total_vnd"])
    assert total_field.raw is None
    assert total_field.normalized is None
    assert total_field.needs_review is True


def test_regex_parser_handles_partial_accent_drop_nfd_unicode_and_border_pipes() -> None:
    """Mô phỏng văn bản OCR thực tế bị rụng một phần dấu tiếng Việt, tổ hợp NFD và dính vạch khung '|'."""
    parser = RegexFieldParser()
    noisy_ocr_text = unicodedata.normalize(
        "NFD",
        "| Số hoa đon: HD-2027-0042 |\n"
        "| Ngay lâp; 05.03.2027 |\n"
        "| Tên đon vi: Công ty TNHH Thực phẩm Đồng Xanh |\n"
        "STT  TÊN HÀNG HÓA   SL   ĐƠN GIÁ   Thành tiền\n"
        "1    Gạo thơm ST25  2    189.000   378.000\n"
        "| Tông tiên: 378 000 vnd |\n",
    )

    parsed = parser.parse_fields(noisy_ocr_text)
    assert parsed["invoice_no"] == "HD-2027-0042"
    assert parsed["date"] == "05.03.2027"
    assert parsed["vendor"] == "Công ty TNHH Thực phẩm Đồng Xanh"
    assert parsed["total_vnd"] == "378 000 vnd"

    assert build_extracted_field("date", parsed["date"]).normalized == "2027-03-05"
    assert build_extracted_field("total_vnd", parsed["total_vnd"]).normalized == "378000"


def test_regex_parser_handles_faded_colon_and_empty_value_after_colon() -> None:
    parser = RegexFieldParser()
    faded_colon_text = (
        "Số hóa đơn   HD-2027-0099\n"
        "Ngày:\n"
        "Đơn vị:   \n"
        "Tổng cộng   985.000 đ\n"
    )

    parsed = parser.parse_fields(faded_colon_text)
    assert parsed["invoice_no"] == "HD-2027-0099"
    assert parsed["date"] is None
    assert parsed["vendor"] is None
    assert parsed["total_vnd"] == "985.000 đ"


def test_regex_parser_extracts_all_60_sample_generator_scenarios() -> None:
    """Đảm bảo RegexFieldParser + domain.rules tương thích 100% với cả 60 mẫu hóa đơn đa kịch bản."""
    parser = RegexFieldParser()
    specs = build_specs(count=60, seed=42)

    for spec in specs:
        invoice_text = "\n".join(
            (
                "HÓA ĐƠN BÁN HÀNG",
                "MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN",
                *_build_printed_field_lines(spec),
            )
        )
        parsed = parser.parse_fields(invoice_text)
        extracted = {
            field: build_extracted_field(field, parsed[field]) for field in FIELD_NAMES
        }

        if spec.data_case in ("clean_standard", "dirty_recoverable"):
            assert extracted["invoice_no"].normalized == spec.label.invoice_no
            assert extracted["date"].normalized == spec.label.date.isoformat()
            assert extracted["vendor"].normalized == spec.label.vendor
            assert extracted["total_vnd"].normalized == str(spec.label.total_vnd)
            assert all(not ef.needs_review for ef in extracted.values())
        elif spec.data_case in ("error_negative_amount", "error_corrupted_amount"):
            assert extracted["total_vnd"].needs_review is True
        elif spec.data_case == "error_bad_date":
            assert extracted["date"].needs_review is True
