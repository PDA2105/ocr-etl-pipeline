# Implementation Plan: 02 — ETL Pipeline

## Overview

Triển khai phân hệ ETL theo kiến trúc Backend 4 tầng (`src/`) + RESTful API (`FastAPI`) + UI Client độc lập (`ui/`). Dùng chung `PostgresDb`, `PathGuard`, `configs/settings.yaml` và `schema.sql` với spec `01-ocr-pipeline`. Mọi bài kiểm thử bắt buộc gắn mã `ETL_TC01`..`ETL_TC16`.

## Tasks

- [ ] 1. Hợp đồng dữ liệu mẫu & Mô hình miền ETL
  - [ ] 1.1 Tạo `configs/schemas/{ocr_source.yaml, branch_a.yaml, branch_b.yaml}`
    - Đường dẫn nguồn trỏ vào `data/processed/ocr_invoices.csv` (`encoding: utf-8-sig`) và `data/raw/etl_sources/{branch_a.csv, branch_b.xlsx}`.
  - [ ] 1.2 Tạo `src/domain/etl/models.py`
    - Ngoại lệ (`ContractError`, `SourceFileError`, `SourceSchemaError`, `ReconciliationError`, `EtlLoadError`), `CANONICAL_FIELDS`, `REASON_PRIORITY` và các dataclass bất biến (`RunSummary.balanced`).
    - Viết `tests/unit/test_etl_models.py` và chạy `pytest tests/unit -q`.

- [ ] 2. Quy tắc nghiệp vụ trong `src/domain/etl/rules.py`
  - [ ] 2.1 Cài đặt phân tích dữ liệu: `clean_cell`, `parse_date_by_formats`, `to_iso`, `parse_qty`, `parse_unit_vnd`, `missing_required_columns`
    - Viết `tests/unit/test_etl_rules_parse.py`: `ETL_TC02`, `ETL_TC03` (`12/01/2027` -> `2027-01-12`), `ETL_TC04`.
  - [ ] 2.2 Cài đặt `map_row` và `validate_staging_row`
    - Viết `tests/unit/test_etl_rules_validate.py`: `ETL_TC04`, `ETL_TC05`, `ETL_TC06`, `ETL_TC11` (`unit_vnd = -1` -> `INVALID_PRICE`), kiểm tra thứ tự ưu tiên lý do lỗi.
  - [ ] 2.3 Cài đặt `classify_batch`, `conflict_reject`, `to_clean_transaction`
    - Viết `tests/unit/test_etl_rules_classify.py`: `ETL_TC07` (exact duplicate), `ETL_TC08` (cùng khóa khác giá -> `CONFLICT_KEY`), `ETL_TC09` (cùng `txn_id` khác `branch_id`), `ETL_TC14`.
  - [ ] 2.4 Cài đặt `build_summary`, `check_balance`, `contract_digest`, `compute_run_id`, `failed_run_id`, `derive_source_stats`
    - Viết `tests/unit/test_etl_rules_balance.py`: `ETL_TC15` (`100 = 90 + 8 + 2` -> `SUCCESS`), `ETL_TC16` (mất cân bằng -> `FAILED` + `ReconciliationError`).
  - [ ]* 2.5 Property tests bằng `hypothesis` cho ánh xạ lossless, phân loại bất biến, cân bằng dòng và `Run_ID`
    - Tệp `tests/unit/test_etl_properties.py` (`max_examples=100`).

- [ ] 3. Hạ tầng đọc nguồn, nạp hợp đồng YAML, ghi báo cáo và cấu hình
  - [ ] 3.1 Cài đặt `YamlContractLoader` (`src/infrastructure/etl/schema_mapper.py`) và `load_etl_settings` (`src/infrastructure/config/etl_settings_loader.py`)
    - Đọc `DATABASE_DSN`; viết `tests/unit/test_schema_mapper.py`.
  - [ ] 3.2 Cài đặt `FileSourceReader` (`CSV`, `XLSX`, `read_products`, `file_digest`, `products_digest`) trong `src/infrastructure/etl/file_readers.py`
    - Viết `tests/unit/test_file_readers.py`: `ETL_TC01` (CSV & XLSX), kiểm tra SHA-256 tệp nguồn không đổi.
  - [ ] 3.3 Cài đặt `ReportWriter` (`src/infrastructure/etl/report_writer.py`) ghi `etl_quality_<run_id>.{json,md}` qua `PathGuard`
    - Viết `tests/unit/test_etl_report_writer.py`.

- [ ] 4. Lưu trữ PostgreSQL (`schema.sql` & `etl_repository.py`)
  - [ ] 4.1 Hoàn thiện DDL hai schema `staging` và `clean` trong `src/infrastructure/persistence/schema.sql`
    - Viết `tests/integration/test_etl_schema.py` (`TEST_DATABASE_DSN`, `CI=true` fail-fast).
  - [ ] 4.2 Cài đặt `EtlRepository` và `PgEtlTransaction` trong `src/infrastructure/persistence/etl_repository.py`
    - Viết `tests/integration/test_etl_repository.py`: `ETL_TC09`, `ETL_TC10` (`ROLLBACK` khi lỗi giữa lô), `ETL_TC12` (dòng lỗi không vào `clean_transactions`, `raw` JSONB khớp bản gốc).

- [ ] 5. Tầng Application (`ports.py`, `services.py`, `RunEtlPipeline`, `GenerateQualityReport`)
  - [ ] 5.1 Tạo `src/application/etl/ports.py`, `services.py` (`EtlServices`) và `tests/fakes/memory_etl_repository.py` (hỗ trợ snapshot `ROLLBACK` và bơm lỗi giả lập)
  - [ ] 5.2 Cài đặt `RunEtlPipeline` và `GenerateQualityReport`
    - Viết `tests/unit/test_etl_use_cases.py` bao phủ `ETL_TC01`, `ETL_TC02`, `ETL_TC04`..`ETL_TC16` (gồm lũy đẳng `ETL_TC13` và xung đột khi đổi giá `ETL_TC14`).

- [ ] 6. FastAPI Router, CLI, Script dữ liệu mẫu & Streamlit HTTP Client (`ui/`)
  - [ ] 6.1 Bổ sung `build_etl_services` vào `src/bootstrap.py` và cài đặt CLI `src/presentation/cli/run_etl_pipeline.py` (exit codes `0/1/2`)
    - Viết `tests/unit/test_cli_run_etl_pipeline.py`.
  - [ ] 6.2 Cài đặt FastAPI ETL Router (`src/presentation/api/routers/etl.py`)
    - Viết `tests/unit/test_api_etl.py` bằng `fastapi.testclient.TestClient`.
  - [ ] 6.3 Mở rộng `ui/api_client.py` và cài đặt `ui/pages/etl_pipeline.py`
    - Viết `tests/unit/test_ui_etl_pipeline.py` bằng `httpx.MockTransport` + `AppTest`.
  - [ ] 6.4 Cài đặt `scripts/generate_etl_sample_data.py` sinh `data/raw/etl_sources/{branch_a.csv, branch_b.xlsx, products.csv}` ở chế độ tạo mới (`"x"`)
    - Viết `tests/unit/test_generate_etl_sample_data.py`.

- [ ] 7. Kiểm thử E2E, độ phủ `ETL_TC01..ETL_TC16` và cập nhật `.ai-context.md`
  - [ ] 7.1 Viết `tests/e2e/test_etl_end_to_end.py` và `tests/unit/test_etl_tc_coverage.py`
    - Cập nhật `.ai-context.md` và chạy `pytest -q`.
