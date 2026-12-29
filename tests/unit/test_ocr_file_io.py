from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.domain.ocr.models import EvaluationReport, GroupScore, RawDataProtectedError
from src.infrastructure.ocr.file_io import INVOICE_CSV_COLUMNS, FileIO
from src.infrastructure.storage.path_guard import PathGuard


def test_OCR_TC13_write_invoices_csv_utf8_sorted_by_doc_id_and_byte_deterministic(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "data" / "raw"
    proc_dir = tmp_path / "data" / "processed"
    csv_out = proc_dir / "ocr_invoices.csv"

    file_io = FileIO(
        PathGuard(raw_dir),
        ocr_text_dir=proc_dir / "ocr_text",
        invoices_csv=csv_out,
        reports_dir=tmp_path / "data" / "reports",
    )

    assert INVOICE_CSV_COLUMNS == (
        "doc_id",
        "invoice_no",
        "date",
        "vendor",
        "total_vnd",
    )

    rows_order_a = [
        {
            "doc_id": "INV-010",
            "invoice_no": "POS-2027-0010",
            "date": "2027-01-24",
            "vendor": 'Đại lý Gia dụng "Hùng Cường"',
            "total_vnd": "2850000",
        },
        {
            "doc_id": "INV-001",
            "invoice_no": "HD-2027-0001",
            "date": "2027-01-06",
            "vendor": "Công ty Cổ phần Phân phối Ánh Dương",
            "total_vnd": 2434000,
        },
        {
            "doc_id": "INV-005",
            "invoice_no": "HD-2027-0005",
            "date": "2027-01-14",
            "vendor": "Công ty Cổ phần Kho vận Miền Bắc, Chi nhánh Hà Nội",
            "total_vnd": "5077000",
        },
    ]

    written_path = file_io.write_invoices_csv(rows_order_a)
    assert written_path == csv_out
    assert csv_out.is_file()

    # Không để sót tệp tạm sau khi ghi nguyên tử
    leftover_tmps = list(proc_dir.glob("*.tmp"))
    assert leftover_tmps == []

    bytes_first_run = csv_out.read_bytes()
    text_content = bytes_first_run.decode("utf-8")
    assert "\r\n" not in text_content

    with csv_out.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == INVOICE_CSV_COLUMNS
        parsed_rows = list(reader)

    assert [r["doc_id"] for r in parsed_rows] == ["INV-001", "INV-005", "INV-010"]
    assert parsed_rows[1]["vendor"] == "Công ty Cổ phần Kho vận Miền Bắc, Chi nhánh Hà Nội"
    assert parsed_rows[2]["vendor"] == 'Đại lý Gia dụng "Hùng Cường"'
    assert parsed_rows[0]["total_vnd"] == "2434000"

    # Chạy xuất lại với thứ tự đầu vào đảo lộn -> nội dung byte phải giống hệt 100% (Requirement 7.3)
    rows_order_b = [rows_order_a[1], rows_order_a[2], rows_order_a[0]]
    file_io.write_invoices_csv(rows_order_b)
    assert csv_out.read_bytes() == bytes_first_run


def test_file_io_blocks_all_writes_targeting_raw_zone(tmp_path: Path) -> None:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    guard = PathGuard(raw_dir)
    file_io = FileIO(guard)

    sample_row = [
        {
            "doc_id": "INV-001",
            "invoice_no": "HD-2027-0001",
            "date": "2027-01-06",
            "vendor": "Công ty TNHH Sao Mai",
            "total_vnd": "1000000",
        }
    ]

    with pytest.raises(RawDataProtectedError):
        file_io.write_invoices_csv(sample_row, csv_path=raw_dir / "ocr_invoices.csv")

    with pytest.raises(RawDataProtectedError):
        file_io.write_ocr_text("INV-001", "raw text", text_dir=raw_dir / "ocr_text")

    dummy_report = EvaluationReport(
        split_set="test",
        overall=None,
        by_quality={"clear": None, "hard": None},
    )
    with pytest.raises(RawDataProtectedError):
        file_io.write_evaluation_report(dummy_report, reports_dir=raw_dir / "reports")

    assert list(raw_dir.rglob("*")) == []


def test_file_io_write_and_read_ocr_text_and_evaluation_report(tmp_path: Path) -> None:
    raw_dir = tmp_path / "data" / "raw"
    proc_text_dir = tmp_path / "data" / "processed" / "ocr_text"
    reports_dir = tmp_path / "data" / "reports"
    file_io = FileIO(
        PathGuard(raw_dir),
        ocr_text_dir=proc_text_dir,
        reports_dir=reports_dir,
    )

    txt_path = file_io.write_ocr_text("INV-001", "Số hóa đơn: HD-01\r\nTổng tiền: 500.000")
    assert txt_path == proc_text_dir / "INV-001.txt"
    assert file_io.read_ocr_text("INV-001") == "Số hóa đơn: HD-01\nTổng tiền: 500.000"
    assert file_io.read_ocr_text("INV-999") is None

    with pytest.raises(ValueError):
        file_io.write_ocr_text("../escape", "bad")

    report = EvaluationReport(
        split_set="test",
        overall=GroupScore(
            quality_type="all",
            doc_count=2,
            exact_match=0.875,
            per_field_accuracy={
                "invoice_no": 1.0,
                "date": 1.0,
                "vendor": 0.5,
                "total_vnd": 1.0,
            },
        ),
        by_quality={"clear": None, "hard": None},
        limitations=["NO_HARD_SAMPLES", "TEST_SET_TOO_SMALL"],
    )
    json_report = file_io.write_evaluation_report(report)
    assert json_report == reports_dir / "ocr_evaluation_test.json"
    assert json_report.is_file()
    assert (reports_dir / "ocr_evaluation_test.md").is_file()


def test_file_io_rejects_invalid_row_without_corrupting_existing_csv(tmp_path: Path) -> None:
    raw_dir = tmp_path / "data" / "raw"
    csv_out = tmp_path / "data" / "processed" / "ocr_invoices.csv"
    file_io = FileIO(PathGuard(raw_dir), invoices_csv=csv_out)

    valid_rows = [
        {
            "doc_id": "INV-001",
            "invoice_no": "HD-01",
            "date": "2027-01-06",
            "vendor": "Công ty A",
            "total_vnd": "100000",
        }
    ]
    file_io.write_invoices_csv(valid_rows)
    original_bytes = csv_out.read_bytes()

    # Ngày không chuẩn ISO (12/01/2027 thay vì 2027-01-12) hoặc số tiền âm phải bị chặn trước khi ghi đè
    with pytest.raises(ValueError, match="ISO YYYY-MM-DD"):
        file_io.write_invoices_csv(
            [
                {
                    "doc_id": "INV-002",
                    "invoice_no": "HD-02",
                    "date": "12/01/2027",
                    "vendor": "Công ty B",
                    "total_vnd": "200000",
                }
            ]
        )

    with pytest.raises(ValueError, match="không được âm"):
        file_io.write_invoices_csv(
            [
                {
                    "doc_id": "INV-002",
                    "invoice_no": "HD-02",
                    "date": "2027-01-12",
                    "vendor": "Công ty B",
                    "total_vnd": "-1",
                }
            ]
        )

    assert csv_out.read_bytes() == original_bytes


def test_file_io_reads_labels_csv_with_utf8_bom_and_real_dataset(tmp_path: Path) -> None:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    bom_csv = raw_dir / "ocr_labels.csv"
    bom_csv.write_bytes(
        (
            "doc_id,file_name,template_id,split_set,quality_type,invoice_no,date,vendor,total_vnd\n"
            "INV-001,dev/INV-001.png,TPL1,dev,clear,HD-2027-0001,2027-01-06,Công ty Ánh Dương,2434000\n"
        ).encode("utf-8-sig")
    )

    file_io = FileIO(PathGuard(raw_dir), labels_csv=bom_csv, images_dir=raw_dir / "ocr_images")
    manifest = file_io.read_dataset_manifest()
    assert len(manifest) == 1
    img_rec, lbl_rec = manifest[0]
    assert img_rec.doc_id == "INV-001"
    assert img_rec.template_id == "TPL1"
    assert lbl_rec.vendor == "Công ty Ánh Dương"
    assert lbl_rec.total_vnd == 2434000

    # Nếu bộ dữ liệu mẫu 60 ảnh của dự án đang có sẵn, kiểm chứng đọc đủ 60 nhãn không lỗi
    repo_labels = Path("data/raw/ocr_labels.csv")
    if repo_labels.is_file():
        repo_io = FileIO(PathGuard(Path("data/raw")), labels_csv=repo_labels)
        labels = repo_io.read_labels_csv()
        assert len(labels) == 60
