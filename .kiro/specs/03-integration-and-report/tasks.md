# Implementation Plan: 03 — Integration, API/UI Deployment & Reconciliation Report

## Overview

Hợp nhất hai phân hệ OCR (`01-ocr-pipeline`) và ETL (`02-etl-pipeline`), hoàn thiện Docker Compose + DDL 3 schema (`ocr`, `staging`, `clean`), dịch vụ đối soát `HandoffService`, ứng dụng FastAPI hợp nhất, ứng dụng Streamlit Client 3 tab (`ui/app.py`), pipeline GitHub Actions CI 2 lớp và bộ kiểm thử E2E qua HTTP API + PostgreSQL thật.

## Tasks

- [ ] 1. Hợp đồng bàn giao OCR -> ETL & Hạ tầng Docker PostgreSQL
  - [ ] 1.1 Kiểm thử hợp đồng bàn giao `tests/integration/test_handoff_contract.py`
    - Khẳng định `INVOICE_CSV_COLUMNS` khớp `required_columns` của `configs/schemas/ocr_source.yaml`, xử lý BOM UTF-8 và ký tự tiếng Việt/dấu phẩy/nháy kép trong `vendor`.
  - [ ] 1.2 Kiểm thử schema hợp nhất 3 vùng (`ocr`, `staging`, `clean` — 9 bảng) trong `tests/integration/test_full_schema.py`
  - [ ] 1.3 Tạo `docker-compose.yml`, `docker/postgres/initdb/00_create_test_db.sql`, `Dockerfile`, `.env.example` và `scripts/apply_schema.py`
    - Viết `tests/unit/test_compose_and_env.py` và `tests/unit/test_apply_schema_cli.py`.

- [ ] 2. Đối soát liên phân hệ (`HandoffService`) & FastAPI Reconciliation Router
  - [ ] 2.1 Tạo `src/domain/integration/{models.py, rules.py}`
    - Viết `tests/unit/test_integration_rules.py` (kiểm tra `PreflightResult`, `HandoffCheck`, `Verdict`).
  - [ ] 2.2 Tạo `src/application/integration/{ports.py, services.py, handoff_service.py}` và `src/infrastructure/etl/integration_report_writer.py`
    - Viết `tests/unit/test_handoff_service.py` và `tests/unit/test_integration_report_writer.py`.
  - [ ] 2.3 Lắp ghép `build_app_services` trong `src/bootstrap.py` và hoàn thiện FastAPI App (`src/presentation/api/app.py`, `routers/reconciliation.py`, `/health`)
    - Viết `tests/unit/test_api_reconciliation.py` bằng `fastapi.testclient.TestClient`.

- [ ] 3. Ứng dụng Streamlit Client hợp nhất (`ui/`)
  - [ ] 3.1 Thêm panel Preflight & bộ lọc `rejects` vào `ui/pages/etl_pipeline.py` và cài đặt `ui/pages/reconciliation.py`
    - Viết `tests/unit/test_ui_reconciliation.py` bằng `httpx.MockTransport` + `AppTest`.
  - [ ] 3.2 Cài đặt `ui/app.py` với 3 tab (`OCR Review`, `ETL & Rejects`, `Báo cáo đối soát`) và xử lý lỗi mất kết nối API thân thiện
    - Viết `tests/unit/test_ui_app.py` và chạy `tests/unit/test_architecture.py`.

- [ ] 4. Kiểm thử E2E toàn luồng, GitHub Actions CI & Tài liệu bàn giao
  - [ ] 4.1 Tạo `tests/e2e/conftest.py` (với quy tắc `CI=true` cấm skip âm thầm) và `tests/e2e/test_ocr_to_etl_flow.py`
    - Kiểm chứng luồng đầu cuối qua FastAPI `TestClient` -> PostgreSQL thật: nạp ảnh -> OCR -> hiệu chỉnh API -> xuất CSV -> chạy ETL API -> chạy lại lũy đẳng -> đổi tổng tiền báo `CONFLICT_KEY` -> đối soát `PASS` -> `data/raw/` giữ nguyên SHA-256.
  - [ ] 4.2 Tạo `.github/workflows/ci.yml` (2 job: `unit-and-arch` và `integration-and-e2e` có service `postgres:16` + `tesseract-ocr`) và `README.md`
  - [ ] 4.3 Cập nhật `.ai-context.md` và chạy toàn bộ `pytest -q`.
