# Design Document — 01: OCR Pipeline

## Overview

Phân hệ OCR nhận ảnh hóa đơn giả lập, tiền xử lý bằng OpenCV, chạy Tesseract cục bộ, tách 4 trường bằng Regex, kiểm tra bằng quy tắc nghiệp vụ thuần Python, lưu vào PostgreSQL schema `ocr`, mở **RESTful API bằng FastAPI** (`src/presentation/api/routers/ocr.py`) để **Streamlit Client độc lập (`ui/`)** đối chiếu & hiệu chỉnh qua HTTP, và xuất `data/processed/ocr_invoices.csv`.

Các quyết định thiết kế chính:
1. **Tách bạch Backend 4 tầng (`src/`) và UI Client (`ui/`)**: `ui/` chỉ gọi HTTP REST API bằng `httpx` thông qua `ui/api_client.py` (cấu hình `API_BASE_URL`), tuyệt đối không import `src.*` hay đọc trực tiếp `data/raw/`.
2. **Quy tắc nghiệp vụ thuần ở `src/domain/ocr/rules.py`**: Chuẩn hóa tiền, phân tích ngày, kiểm tra trường, gộp hiệu chỉnh và chấm *Exact Match* hoàn toàn không I/O.
3. **Đảo phụ thuộc bằng `Protocol` (`src/application/ocr/ports.py`)** và nối tại composition root `src/bootstrap.py`.
4. **Không ghi đè OCR gốc khi hiệu chỉnh**: Hiệu chỉnh chỉ thêm bản ghi vào `ocr.corrections`; giá trị hiệu lực tính qua `resolve_effective_fields`.
5. **Chốt chặn `PathGuard` ở mọi điểm ghi tệp** và **Chiến lược CI 2 lớp** (`CI=true` cấm skip bài test tích hợp DB/Tesseract).

## Architecture

```mermaid
flowchart LR
    subgraph ui_client["ui/ (Decoupled Streamlit Client)"]
        ST["ui/pages/ocr_review.py"]
        CL["ui/api_client.py (httpx)"]
    end
    subgraph presentation["src/presentation"]
        API["api/routers/ocr.py (FastAPI)"]
        CLI["cli/run_ocr_batch.py"]
    end
    subgraph application["src/application/ocr"]
        EX["extract_invoice.py"]
        RV["review_invoice.py"]
        EV["evaluate_ocr.py"]
        PORTS["ports.py (Protocol)"]
    end
    subgraph domain["src/domain/ocr"]
        MD["models.py"]
        RL["rules.py"]
    end
    subgraph infrastructure["src/infrastructure"]
        PRE["ocr/image_preprocessor.py"]
        TES["ocr/tesseract_client.py"]
        RGX["ocr/regex_parser.py"]
        FIO["ocr/file_io.py"]
        GRD["storage/path_guard.py"]
        CFG["config/settings_loader.py"]
        REPO["persistence/ocr_repository.py"]
        DB["persistence/postgres_db.py"]
        DDL["persistence/schema.sql"]
    end
    BOOT["src/bootstrap.py"]

    ST --> CL -- "HTTP JSON / Image" --> API
    API & CLI --> EX & RV & EV
    EX & RV & EV --> RL & MD
    EX & RV & EV -.-> PORTS
    PRE & TES & RGX & FIO & REPO -.implements.-> PORTS
    PRE & FIO --> GRD
    REPO --> DB --> DDL
    BOOT --> PRE & TES & RGX & FIO & REPO & CFG
```

### Cấu trúc thư mục triển khai

```text
configs/settings.yaml
scripts/generate_ocr_sample_data.py
src/
├── bootstrap.py
├── domain/ocr/{models.py, rules.py}
├── application/ocr/{ports.py, services.py, extract_invoice.py, review_invoice.py, evaluate_ocr.py}
├── infrastructure/
│   ├── config/settings_loader.py
│   ├── storage/path_guard.py
│   ├── ocr/{image_preprocessor.py, tesseract_client.py, regex_parser.py, file_io.py}
│   └── persistence/{schema.sql, postgres_db.py, ocr_repository.py}
└── presentation/
    ├── api/{app.py, dependencies.py, schemas.py, routers/ocr.py}
    └── cli/run_ocr_batch.py
ui/
├── api_client.py
└── pages/ocr_review.py
tests/{unit, integration, e2e, fakes}
```

## Components and Interfaces

### 1. `src/domain/ocr/models.py` & `rules.py`
- `FIELD_NAMES = ("invoice_no", "date", "vendor", "total_vnd")`.
- Ngoại lệ miền: `InvalidImageError`, `RawDataProtectedError`, `OcrEngineError`, `FieldValidationError(field, reason)`.
- Các dataclass bất biến (`frozen=True`): `ImageInfo`, `ImageRecord`, `ValidationResult`, `ExtractedField`, `InvoiceExtraction`, `Correction`, `EffectiveField`, `LabelRecord`, `DocScore`, `GroupScore`, `EvaluationReport`.
- Hàm thuần trong `rules.py`:
  - `normalize_text`, `normalize_amount`, `parse_date`, `to_iso`
  - `validate_invoice_no`, `validate_date`, `validate_vendor`, `validate_total`, `validate_field`, `build_extracted_field`
  - `resolve_effective_fields`, `is_complete`, `missing_or_invalid`
  - `fields_equal`, `score_document`, `aggregate_scores`, `overall_score`, `evaluation_limitations`

### 2. `src/infrastructure/`
- `storage/path_guard.py`: `PathGuard(raw_root)` với `is_protected(path)` và `ensure_writable(path)`.
- `config/settings_loader.py`: `OcrSettings` và `load_ocr_settings(path)`; đọc `DATABASE_DSN` từ biến môi trường (hỗ trợ tham số `require_dsn: bool = True`).
- `ocr/image_preprocessor.py`: `PreprocessConfig`, `ImagePreprocessor.inspect` (`OCR_TC01`, `OCR_TC02`), `ImagePreprocessor.preprocess` (`OCR_TC03`, `OCR_TC04`).
- `ocr/tesseract_client.py`: `TesseractClient.is_available`, `image_to_text` (`OCR_TC05`, `OCR_TC06`).
- `ocr/regex_parser.py`: `RegexFieldParser.parse_fields` (`OCR_TC07`, `OCR_TC08`).
- `ocr/file_io.py`: `INVOICE_CSV_COLUMNS = ("doc_id", "invoice_no", "date", "vendor", "total_vnd")`, `FileIO` ghi nguyên tử qua tệp tạm và `PathGuard` (`OCR_TC13`).
- `persistence/postgres_db.py` & `ocr_repository.py`: `PostgresDb(dsn, connect_timeout=5)` với `transaction()` (`COMMIT`/`ROLLBACK`) và `apply_schema()`; `OcrRepository` truy vấn tham số hóa `%s` trên schema `ocr`.

### 3. `src/application/ocr/`
- `ports.py`: `ImageProcessorPort`, `OcrEnginePort`, `FieldParserPort`, `FileIoPort`, `OcrRepositoryPort`.
- `services.py`: `@dataclass(frozen=True) class OcrServices: extract: ExtractInvoice; review: ReviewInvoice; evaluate: EvaluateOcr`.
- `extract_invoice.py`: `ExtractInvoice.ingest` & `ExtractInvoice.run`.
- `review_invoice.py`: `ReviewInvoice.list_documents`, `list_pending`, `get_review_item`, `apply_correction` (`OCR_TC11`, `OCR_TC12`), `export_csv` (`OCR_TC13`, `OCR_TC14`).
- `evaluate_ocr.py`: `EvaluateOcr.load_labels`, `compute` (chỉ đọc DB), `run` (gọi `compute` rồi ghi báo cáo vào `data/reports/`, `OCR_TC15`, `OCR_TC16`).

### 4. RESTful API Endpoints (`src/presentation/api/routers/ocr.py`)

| Method & Path | Mô tả | Mã HTTP |
| :--- | :--- | :--- |
| `GET /api/v1/ocr/documents` | Danh sách chứng từ (`?pending_only=bool`) | `200` |
| `GET /api/v1/ocr/documents/{doc_id}` | Chi tiết `ReviewItem` (4 trường hiệu lực, `needs_review`, `is_complete`) | `200`, `404` |
| `GET /api/v1/ocr/documents/{doc_id}/image` | Trả ảnh gốc (`FileResponse`, chỉ đọc) cho UI hiển thị | `200`, `404` |
| `POST /api/v1/ocr/documents/{doc_id}/corrections` | Body `{"field": "...", "new_value": "..."}` -> `apply_correction` | `200`, `404`, `422` (`FieldValidationError`) |
| `POST /api/v1/ocr/export` | Xuất `data/processed/ocr_invoices.csv` -> trả `ExportResult` | `200` |
| `GET /api/v1/ocr/evaluation` | Query `?split_set=test` -> trả `EvaluationReport` | `200` |

### 5. CLI & UI Client độc lập
- `src/presentation/cli/run_ocr_batch.py`: `--config`, `--split`, `--import-labels`, `--evaluate`, `--export`. Exit code: `0` (thành công), `1` (có ảnh lỗi trong lô), `2` (lỗi cấu hình / hạ tầng DB hoặc OCR).
- `ui/api_client.py`: `ApiClient(base_url, transport=None)` dùng `httpx.Client` gọi các endpoint `/api/v1/ocr/*`.
- `ui/pages/ocr_review.py`: `render_ocr_review_page(client: ApiClient)` — hiển thị ảnh lấy từ API đối chiếu cạnh 4 ô nhập, cờ `needs_review`, nút Lưu hiệu chỉnh và Xuất CSV.

## Data Models (PostgreSQL Schema `ocr`)

| Bảng | Khóa & Ràng buộc chính |
| :--- | :--- |
| `ocr.images` | PK `doc_id`; `template_id IN ('TPL1','TPL2')`; `split_set IN ('dev','test')`; `quality_type IN ('clear','hard')` |
| `ocr.labels` | PK/FK `doc_id -> ocr.images`; `date DATE`; `total_vnd BIGINT CHECK (total_vnd >= 0)` |
| `ocr.extraction` | PK `id` identity; FK `doc_id`; `field IN ('invoice_no','date','vendor','total_vnd')`; `UNIQUE (doc_id, field)` |
| `ocr.corrections` | PK `id` identity; FK `doc_id`; `field IN (4 trường)`; `after_val NOT NULL`; `edited_at TIMESTAMPTZ DEFAULT NOW()` |

## Testing & CI Strategy

- **Unit (`tests/unit`)**: Không cần PostgreSQL hay Tesseract. Test `domain/ocr/rules.py`, `regex_parser.py`, `path_guard.py`, `file_io.py`, các use case với `MemoryOcrRepository`, test FastAPI router bằng `fastapi.testclient.TestClient` (bơm `OcrServices` giả), và test `ui/pages/ocr_review.py` bằng `httpx.MockTransport` + `streamlit.testing.v1.AppTest`.
- **Integration & E2E (`tests/integration`, `tests/e2e`)**: Dùng `TEST_DATABASE_DSN` và Tesseract. Ở máy local tự động `skipif` nếu chưa cấu hình; khi `CI=true` thì bắt buộc chạy thật (thiếu dịch vụ `pytest.fail` ngay).
