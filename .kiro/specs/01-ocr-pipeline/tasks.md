# Implementation Plan: 01 — OCR Pipeline

## Overview

Triển khai phân hệ OCR theo kiến trúc Backend 4 tầng (`src/`) + RESTful API (`FastAPI`) + UI Client độc lập (`ui/`). Tuân thủ tuyệt đối `AGENTS.md`: không ghi vào `data/raw/`, không dùng SQLite, không chứa mã đề tài trong code/config/schema, cuối mỗi task chạy `pytest` xanh 100%. Tên hàm test gắn với từng ca bắt buộc phải chứa mã `OCR_TC01`..`OCR_TC16`.

## Tasks

- [x] 1. Khung dự án
  - [x] 1.1 Tạo khung thư mục 4 tầng + `ui/`, `requirements.txt`, `pytest.ini` và `configs/settings.yaml`
    - Gói Backend `src/{domain,application,infrastructure,presentation/{api,cli}}`, gói Client `ui/{pages}` và `tests/{unit,integration,e2e,fakes}`.
    - Cấu hình `configs/settings.yaml` không chứa DSN cứng (`DATABASE_DSN` / `TEST_DATABASE_DSN` / `API_BASE_URL` đọc từ biến môi trường).
    - Kiểm thử `tests/unit/test_smoke_imports.py`.
  - [x] 1.2 Tạo `src/domain/ocr/models.py`
    - Ngoại lệ miền (`InvalidImageError`, `RawDataProtectedError`, `OcrEngineError`, `FieldValidationError`), `FIELD_NAMES` và 11 dataclass bất biến (`frozen=True`).
    - Kiểm thử `tests/unit/test_models.py`.

- [x] 2. Quy tắc nghiệp vụ trong `src/domain/ocr/rules.py`
  - [x] 2.1 Cài đặt hàm chuẩn hóa: `normalize_text`, `normalize_amount`, `parse_date`, `to_iso`
    - Chỉ dùng thư viện chuẩn (`re`, `datetime`, `dataclasses`).
    - Viết `tests/unit/test_ocr_rules_normalize.py` gồm `test_OCR_TC07_normalize_amount_vnd`.
    - Chạy `pytest tests/unit/test_ocr_rules_normalize.py -q`.
  - [x] 2.2 Cài đặt kiểm tra trường: `validate_invoice_no`, `validate_date`, `validate_vendor`, `validate_total`, `validate_field`, `build_extracted_field`
    - Viết `tests/unit/test_ocr_rules_validation.py` gồm `OCR_TC08`, `OCR_TC09` (`12/01/2027` -> `2027-01-12`), `OCR_TC10` (`31/02/2027` -> `needs_review=True`).
    - Chạy `pytest tests/unit/test_ocr_rules_validation.py -q`.
  - [x] 2.3 Cài đặt `resolve_effective_fields`, `is_complete`, `missing_or_invalid`
    - Viết `tests/unit/test_ocr_rules_effective.py` (không hiệu chỉnh, nhiều hiệu chỉnh cùng trường, thiếu `date` ứng với `OCR_TC14` mức domain).
    - Chạy `pytest tests/unit/test_ocr_rules_effective.py -q`.
  - [x] 2.4 Cài đặt chấm điểm Exact Match: `fields_equal`, `score_document`, `aggregate_scores`, `overall_score`, `evaluation_limitations`
    - Viết `tests/unit/test_ocr_rules_scoring.py` gồm `OCR_TC15` (3/4 trường đúng -> `0.75`) và `OCR_TC16` (thiếu mẫu `hard` -> `NO_HARD_SAMPLES`), dưới 15 ảnh -> `TEST_SET_TOO_SMALL`.
    - Chạy `pytest tests/unit/test_ocr_rules_scoring.py -q`.
  - [ ]* 2.5 Property tests bằng `hypothesis` cho chuẩn hóa tiền, ngày, hiệu chỉnh và chấm điểm
    - Tệp `tests/unit/test_ocr_properties.py` (`max_examples=100`).

- [x] 3. Checkpoint: domain OCR hoàn chỉnh
  - Chạy `pytest tests/unit -q`.

- [x] 4. Kiểm tra kiến trúc và bảo vệ dữ liệu gốc
  - [x] 4.1 Tạo `tests/unit/test_architecture.py`
    - Quét AST kiểm soát ranh giới `domain`, `application`, `infrastructure`, `presentation/{api,cli}`, cô lập vật lý `ui/` (cấm import `src.*`), cấm `sqlite3` và cấm mã đề tài.
  - [x] 4.2 Cài đặt `src/infrastructure/storage/path_guard.py`
    - `PathGuard.is_protected` và `ensure_writable` chặn mọi đường dẫn trong `data/raw/`.
    - Kiểm thử `tests/unit/test_path_guard.py`.

- [ ] 5. Hạ tầng xử lý ảnh, OCR, Regex, File I/O và Cấu hình
  - [ ] 5.1 Cài đặt `ImagePreprocessor` (`inspect` và `preprocess`) trong `src/infrastructure/ocr/image_preprocessor.py`
    - Viết `tests/integration/test_ocr_ingest_preprocess.py`: `OCR_TC01`, `OCR_TC02`, `OCR_TC03`, `OCR_TC04` (SHA-256 ảnh gốc không đổi).
    - Chạy `pytest tests/integration/test_ocr_ingest_preprocess.py -q`.
  - [ ] 5.2 Cài đặt `TesseractClient` trong `src/infrastructure/ocr/tesseract_client.py`
    - Viết `tests/integration/test_tesseract_client.py` (hỗ trợ guard `CI=true` không cho skip âm thầm): `OCR_TC05`, `OCR_TC06` và lỗi `OcrEngineError`.
    - Chạy `pytest tests/integration/test_tesseract_client.py -q`.
  - [ ] 5.3 Cài đặt `RegexFieldParser` trong `src/infrastructure/ocr/regex_parser.py`
    - Viết `tests/unit/test_regex_parser.py`: `OCR_TC07`, `OCR_TC08`, văn bản rỗng (`OCR_TC06` mức parser).
    - Chạy `pytest tests/unit/test_regex_parser.py -q`.
  - [ ] 5.4 Cài đặt `FileIO` và `INVOICE_CSV_COLUMNS` trong `src/infrastructure/ocr/file_io.py`
    - Ghi nguyên tử qua tệp tạm + `PathGuard`, sắp xếp theo `doc_id`.
    - Viết `tests/unit/test_ocr_file_io.py`: `OCR_TC13`, chặn ghi vào `data/raw/`.
    - Chạy `pytest tests/unit/test_ocr_file_io.py -q`.
  - [x] 5.5 Cài đặt `load_ocr_settings` (`src/infrastructure/config/settings_loader.py`) và script `scripts/generate_ocr_sample_data.py`
    - Đọc `DATABASE_DSN`; script sinh 60 ảnh giả lập đa kịch bản (không lặp tổng tiền, đa phông chữ, mờ/đứt nét/nén ảnh, dữ liệu bẩn tự làm sạch được & lỗi số tiền/ngày sai) có `MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN` và `data/raw/ocr_labels.csv` ở chế độ tạo mới (`"x"`/`"xb"`).
    - Viết `tests/unit/test_ocr_settings_and_generator.py`.
    - Chạy `pytest tests/unit/test_ocr_settings_and_generator.py -q`.

- [ ] 6. Lưu trữ PostgreSQL (`schema.sql`, `postgres_db.py`, `ocr_repository.py`)
  - [ ] 6.1 Tạo `PostgresDb` (`psycopg` v3, `connect_timeout=5`, `transaction()` `COMMIT`/`ROLLBACK`) và schema `ocr` trong `src/infrastructure/persistence/schema.sql`
    - Viết `tests/integration/test_ocr_schema.py` (dùng `TEST_DATABASE_DSN`, `CI=true` fail nếu thiếu).
  - [ ] 6.2 Cài đặt `OcrRepository` trong `src/infrastructure/persistence/ocr_repository.py`
    - Viết `tests/integration/test_ocr_repository.py`: `OCR_TC11`, `OCR_TC12`, `replace_extraction` lũy đẳng.

- [ ] 7. Tầng Application (`ports.py`, `services.py`, Use Cases)
  - [ ] 7.1 Tạo `src/application/ocr/ports.py`, `services.py` (`OcrServices`) và `tests/fakes/{memory_ocr_repository.py, fake_ocr.py}`
  - [ ] 7.2 Cài đặt `ExtractInvoice` (`ingest`, `run`), `ReviewInvoice` (`list_documents`, `list_pending`, `get_review_item`, `apply_correction`, `export_csv`) và `EvaluateOcr` (`load_labels`, `compute`, `run`)
    - Viết `tests/unit/test_ocr_use_cases.py` bao phủ `OCR_TC01`, `OCR_TC02`, `OCR_TC06`..`OCR_TC08`, `OCR_TC11`..`OCR_TC16` với repository giả.
    - Chạy `pytest tests/unit/test_ocr_use_cases.py -q`.

- [ ] 8. FastAPI Router, CLI Batch và Streamlit HTTP Client (`ui/`)
  - [ ] 8.1 Tạo `build_ocr_services` trong `src/bootstrap.py` và CLI `src/presentation/cli/run_ocr_batch.py` (exit codes `0/1/2`)
    - Viết `tests/unit/test_cli_run_ocr_batch.py`.
  - [ ] 8.2 Cài đặt FastAPI OCR Router (`src/presentation/api/routers/ocr.py`, `schemas.py`, `dependencies.py`, `app.py` với `/health`)
    - Viết `tests/unit/test_api_ocr.py` bằng `fastapi.testclient.TestClient` (kiểm tra `200`, `404`, `422` cho `OCR_TC11`, `OCR_TC12`, `OCR_TC13`).
  - [ ] 8.3 Cài đặt `ui/api_client.py` (`httpx`) và `ui/pages/ocr_review.py`
    - Viết `tests/unit/test_ui_ocr_review.py` dùng `httpx.MockTransport` + `AppTest` và chạy lại `test_architecture.py` khẳng định `ui/` không import `src.*`.

- [ ] 9. Kiểm thử E2E, độ phủ `OCR_TC01..OCR_TC16` và cập nhật `.ai-context.md`
  - [ ] 9.1 Viết `tests/e2e/test_ocr_end_to_end.py` và `tests/unit/test_ocr_tc_coverage.py`
    - Khẳng định đủ `OCR_TC01`..`OCR_TC16` và vùng `data/raw/` giữ nguyên mã băm SHA-256.
    - Cập nhật `.ai-context.md` và chạy `pytest -q`.
