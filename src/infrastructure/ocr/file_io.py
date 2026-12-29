from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.domain.ocr.models import (
    EvaluationReport,
    ImageRecord,
    LabelRecord,
    QualityType,
    SplitSet,
    TemplateId,
)
from src.domain.ocr.rules import parse_date
from src.infrastructure.storage.path_guard import PathGuard

__all__ = ["FileIO", "INVOICE_CSV_COLUMNS"]

INVOICE_CSV_COLUMNS: tuple[str, ...] = (
    "doc_id",
    "invoice_no",
    "date",
    "vendor",
    "total_vnd",
)

_ISO_DATE_STRICT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_safe_doc_id(doc_id: str) -> str:
    clean = doc_id.strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        raise ValueError(f"doc_id không hợp lệ cho tên tệp: {doc_id!r}")
    return clean


def _atomic_write_bytes(target: Path, payload: bytes, path_guard: PathGuard) -> Path:
    """Ghi tệp nguyên tử qua tệp tạm cùng thư mục + os.replace sau khi kiểm tra PathGuard."""
    path_guard.ensure_writable(target)
    path_guard.ensure_writable(target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def _normalize_csv_row(raw_row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    missing_cols = [col for col in INVOICE_CSV_COLUMNS if col not in raw_row or raw_row[col] is None]
    if missing_cols:
        raise ValueError(f"Dòng xuất CSV thiếu cột bắt buộc: {missing_cols}")

    doc_id = str(raw_row["doc_id"]).strip()
    invoice_no = str(raw_row["invoice_no"]).strip()
    date_str = str(raw_row["date"]).strip()
    vendor = str(raw_row["vendor"]).strip()
    total_raw = str(raw_row["total_vnd"]).strip()

    if not doc_id or not invoice_no or not vendor:
        raise ValueError(f"Chứng từ '{doc_id}' có trường chuỗi rỗng không thể xuất CSV.")

    if not _ISO_DATE_STRICT_RE.match(date_str) or parse_date(date_str) is None:
        raise ValueError(
            f"Trường 'date' của chứng từ '{doc_id}' phải ở định dạng ISO YYYY-MM-DD hợp lệ (gặp {date_str!r})."
        )

    try:
        total_int = int(total_raw)
    except ValueError as exc:
        raise ValueError(
            f"Trường 'total_vnd' của chứng từ '{doc_id}' phải là số nguyên (gặp {total_raw!r})."
        ) from exc

    if total_int < 0:
        raise ValueError(
            f"Trường 'total_vnd' của chứng từ '{doc_id}' không được âm (gặp {total_int})."
        )

    return (doc_id, invoice_no, date_str, vendor, str(total_int))


class FileIO:
    """Thực hiện mọi thao tác đọc/ghi tệp của phân hệ OCR (văn bản thô, CSV bàn giao ETL, nhãn, báo cáo)."""

    def __init__(
        self,
        path_guard: PathGuard,
        *,
        ocr_text_dir: Path = Path("data/processed/ocr_text"),
        invoices_csv: Path = Path("data/processed/ocr_invoices.csv"),
        labels_csv: Path = Path("data/raw/ocr_labels.csv"),
        images_dir: Path = Path("data/raw/ocr_images"),
        reports_dir: Path = Path("data/reports"),
    ) -> None:
        self._path_guard = path_guard
        self._ocr_text_dir = Path(ocr_text_dir)
        self._invoices_csv = Path(invoices_csv)
        self._labels_csv = Path(labels_csv)
        self._images_dir = Path(images_dir)
        self._reports_dir = Path(reports_dir)

    @property
    def invoices_csv_path(self) -> Path:
        return self._invoices_csv

    def write_ocr_text(
        self,
        doc_id: str,
        text: str,
        *,
        text_dir: Path | None = None,
    ) -> Path:
        """Lưu văn bản thô từ OCR vào `data/processed/ocr_text/<doc_id>.txt` (UTF-8, nguyên tử)."""
        clean_id = _validate_safe_doc_id(doc_id)
        base_dir = Path(text_dir) if text_dir is not None else self._ocr_text_dir
        target = base_dir / f"{clean_id}.txt"
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        return _atomic_write_bytes(target, normalized.encode("utf-8"), self._path_guard)

    def read_ocr_text(
        self,
        doc_id: str,
        *,
        text_dir: Path | None = None,
    ) -> str | None:
        """Đọc văn bản thô đã lưu của chứng từ; trả về None nếu tệp chưa tồn tại."""
        clean_id = _validate_safe_doc_id(doc_id)
        base_dir = Path(text_dir) if text_dir is not None else self._ocr_text_dir
        target = base_dir / f"{clean_id}.txt"
        if not target.is_file():
            return None
        return target.read_text(encoding="utf-8")

    def write_invoices_csv(
        self,
        rows: Sequence[Mapping[str, Any]],
        *,
        csv_path: Path | None = None,
    ) -> Path:
        """Xuất `data/processed/ocr_invoices.csv` chuẩn UTF-8, sắp tăng dần theo `doc_id`, ghi nguyên tử."""
        target = Path(csv_path) if csv_path is not None else self._invoices_csv
        self._path_guard.ensure_writable(target)
        self._path_guard.ensure_writable(target.parent)

        normalized_tuples = [_normalize_csv_row(row) for row in rows]
        sorted_tuples = sorted(normalized_tuples, key=lambda item: item[0])

        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(INVOICE_CSV_COLUMNS)
        writer.writerows(sorted_tuples)

        payload = buffer.getvalue().encode("utf-8")
        return _atomic_write_bytes(target, payload, self._path_guard)

    def read_dataset_manifest(
        self,
        *,
        labels_csv: Path | None = None,
        images_dir: Path | None = None,
    ) -> list[tuple[ImageRecord, LabelRecord]]:
        """Đọc tệp `ocr_labels.csv` (chỉ đọc, hỗ trợ cả UTF-8 có/không BOM) thành cặp (ImageRecord, LabelRecord)."""
        src_csv = Path(labels_csv) if labels_csv is not None else self._labels_csv
        base_images = Path(images_dir) if images_dir is not None else self._images_dir
        if not src_csv.is_file():
            raise FileNotFoundError(f"Không tìm thấy tệp nhãn OCR: {src_csv}")

        records: list[tuple[ImageRecord, LabelRecord]] = []
        with src_csv.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for idx, row in enumerate(reader, start=2):
                doc_id = (row.get("doc_id") or "").strip()
                file_name = (row.get("file_name") or "").strip()
                template_id = (row.get("template_id") or "").strip()
                split_set = (row.get("split_set") or "").strip()
                quality_type = (row.get("quality_type") or "").strip()
                invoice_no = (row.get("invoice_no") or "").strip()
                date_raw = (row.get("date") or "").strip()
                vendor = (row.get("vendor") or "").strip()
                total_raw = (row.get("total_vnd") or "").strip()

                parsed_dt = parse_date(date_raw)
                if not doc_id or parsed_dt is None:
                    raise ValueError(f"Dòng {idx} trong '{src_csv}' có doc_id hoặc ngày không hợp lệ.")
                if template_id not in ("TPL1", "TPL2"):
                    raise ValueError(f"Dòng {idx} trong '{src_csv}' có template_id không hợp lệ: {template_id!r}")
                if split_set not in ("dev", "test"):
                    raise ValueError(f"Dòng {idx} trong '{src_csv}' có split_set không hợp lệ: {split_set!r}")
                if quality_type not in ("clear", "hard"):
                    raise ValueError(f"Dòng {idx} trong '{src_csv}' có quality_type không hợp lệ: {quality_type!r}")

                total_vnd = int(total_raw)
                if total_vnd < 0:
                    raise ValueError(f"Dòng {idx} trong '{src_csv}' có total_vnd âm: {total_vnd}")

                img_path = (base_images / file_name).as_posix() if file_name else (base_images / f"{doc_id}.png").as_posix()
                img_rec = ImageRecord(
                    doc_id=doc_id,
                    path=img_path,
                    template_id=template_id,  # type: ignore[arg-type]
                    split_set=split_set,  # type: ignore[arg-type]
                    quality_type=quality_type,  # type: ignore[arg-type]
                )
                lbl_rec = LabelRecord(
                    doc_id=doc_id,
                    invoice_no=invoice_no,
                    date=parsed_dt,
                    vendor=vendor,
                    total_vnd=total_vnd,
                )
                records.append((img_rec, lbl_rec))
        return records

    def read_labels_csv(
        self,
        *,
        labels_csv: Path | None = None,
    ) -> list[LabelRecord]:
        """Đọc danh sách `LabelRecord` từ `ocr_labels.csv` phục vụ đánh giá Exact Match."""
        return [lbl for _img, lbl in self.read_dataset_manifest(labels_csv=labels_csv)]

    def write_evaluation_report(
        self,
        report: EvaluationReport,
        *,
        reports_dir: Path | None = None,
    ) -> Path:
        """Ghi báo cáo đánh giá Exact Match (`.json` và `.md`) vào `data/reports/` qua PathGuard."""
        out_dir = Path(reports_dir) if reports_dir is not None else self._reports_dir
        json_path = out_dir / f"ocr_evaluation_{report.split_set}.json"
        md_path = out_dir / f"ocr_evaluation_{report.split_set}.md"

        self._path_guard.ensure_writable(json_path)
        self._path_guard.ensure_writable(md_path)

        json_payload = (
            json.dumps(asdict(report), ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")

        md_lines = [
            f"# Báo cáo đánh giá OCR — Tập `{report.split_set}`",
            "",
        ]
        if report.overall is None:
            md_lines.append("- Không có chứng từ đủ nhãn để chấm điểm.")
        else:
            md_lines.append(
                f"- **Tổng số chứng từ**: {report.overall.doc_count} | "
                f"**Exact Match tổng hợp**: {report.overall.exact_match:.2%}"
            )
            for q_key in ("clear", "hard"):
                grp = report.by_quality.get(q_key)  # type: ignore[arg-type]
                if grp is None:
                    md_lines.append(f"- Nhóm `{q_key}`: `None` (0 mẫu)")
                else:
                    md_lines.append(
                        f"- Nhóm `{q_key}` ({grp.doc_count} mẫu): Exact Match = {grp.exact_match:.2%}"
                    )
        if report.limitations:
            md_lines.append(f"- **Giới hạn ghi nhận**: `{', '.join(report.limitations)}`")
        if report.skipped_unlabeled:
            md_lines.append(
                f"- **Bỏ qua chưa có nhãn**: `{', '.join(report.skipped_unlabeled)}`"
            )
        md_payload = ("\n".join(md_lines) + "\n").encode("utf-8")

        _atomic_write_bytes(json_path, json_payload, self._path_guard)
        _atomic_write_bytes(md_path, md_payload, self._path_guard)
        return json_path
