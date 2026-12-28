# Requirements Document — 03: Integration, API/UI Deployment & Reconciliation Report

## Introduction

Spec này hợp nhất toàn bộ hệ thống **OCR-to-ETL Pipeline** thành kiến trúc Client–Server hoàn chỉnh sẵn sàng cho CI và trình diễn:
1. Chốt hợp đồng bàn giao dữ liệu (`Handoff_Contract`) giữa `data/processed/ocr_invoices.csv` và `configs/schemas/ocr_source.yaml`.
2. Đóng gói hạ tầng `docker-compose.yml` (gồm `postgres:16-alpine`, `api` FastAPI và `ui` Streamlit), `.env.example`, script `scripts/apply_schema.py` và `src/infrastructure/persistence/schema.sql` hợp nhất đủ 3 schema (`ocr`, `staging`, `clean`).
3. Hoàn thiện dịch vụ đối soát (`HandoffService`), endpoint RESTful API `/health` + `/api/v1/reconciliation/*`, và ứng dụng Streamlit hợp nhất `ui/app.py` (3 tab: `OCR Review`, `ETL & Rejects`, `Báo cáo đối soát`) giao tiếp 100% qua HTTP.
4. Bộ kiểm thử đầu cuối `tests/e2e/test_ocr_to_etl_flow.py` và cấu hình CI 2 lớp chống "skip âm thầm" (`CI=true`).

## Requirements

### Requirement 1: Hợp đồng bàn giao OCR sang ETL (`Handoff_Contract`)

1. `FileIO.write_invoices_csv` xuất `data/processed/ocr_invoices.csv` với đúng 5 cột `doc_id, invoice_no, date, vendor, total_vnd` (UTF-8, ngày ISO `YYYY-MM-DD`, `total_vnd` nguyên không âm, sắp tăng dần theo `doc_id`).
2. `configs/schemas/ocr_source.yaml` dùng `encoding: utf-8-sig` (đọc an toàn cả có và không có BOM), ánh xạ `txn_id <- invoice_no`, `date <- date`, `unit_vnd <- total_vnd` cùng hằng `branch_id = SRC_OCR`, `sku = OCR_INVOICE`, `qty = 1`.
3. `HandoffService.preflight()` kiểm tra sự tồn tại của `ocr_invoices.csv`, danh sách cột thiếu và sự hiện diện của SKU `OCR_INVOICE` trong `products.csv`.

### Requirement 2: Docker Compose, Biến môi trường chuẩn & Schema 3 vùng

1. `docker-compose.yml` định nghĩa `postgres:16-alpine` (healthcheck `pg_isready`, volume có tên, khởi tạo `ocr_etl_test` và gắn `schema.sql` `:ro`), cùng cấu hình chạy `api` (FastAPI) và `ui` (Streamlit) không chứa mật khẩu cứng.
2. `.env.example` khai báo đầy đủ `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `DATABASE_DSN`, `TEST_DATABASE_DSN`, `API_BASE_URL`; `.env` nằm trong `.gitignore`.
3. `src/infrastructure/persistence/schema.sql` tạo đủ 3 schema (`ocr`, `staging`, `clean`) và 9 bảng với `IF NOT EXISTS`, không chứa lệnh `DROP`, chạy lặp lại an toàn không mất dữ liệu.

### Requirement 3: Đối soát liên phân hệ (`HandoffService`) & RESTful API hợp nhất

1. `HandoffService.reconcile()` là thao tác thuần đọc: đối chiếu số dòng `ocr_invoices.csv` hiện tại với số dòng `staging.staging_transactions` từ `ocr_invoices.csv` (`MATCH` / `MISMATCH` / `NOT_RUN`), kết hợp trạng thái cân bằng ETL để ra `Verdict` (`PASS` / `FAIL` / `NO_RUN`), và đính kèm báo cáo *Exact Match* tách `clear`/`hard` (không dùng *Exact Match* để quyết định `Verdict`).
2. `src/presentation/api/app.py` gom đủ các router:
   - `GET /health`
   - `/api/v1/ocr/*`
   - `/api/v1/etl/*` (gồm `GET /api/v1/etl/preflight`)
   - `GET /api/v1/reconciliation` và `POST /api/v1/reconciliation/report` (xuất `data/reports/integration_<run_id>.{json,md}`).

### Requirement 4: Ứng dụng Streamlit Client hợp nhất (`ui/app.py`)

1. `ui/app.py` hiển thị 3 tab đúng thứ tự: `OCR Review`, `ETL & Rejects`, `Báo cáo đối soát`.
2. `ui/` kết nối với Backend duy nhất qua `ApiClient` (`API_BASE_URL`), hiển thị thông báo hướng dẫn rõ ràng khi Backend API chưa bật hoặc trả lỗi HTTP, không bao giờ crash stack trace thô ra màn hình.
3. Không một tệp nào trong `ui/` được import `src.*`, `psycopg`, `cv2`, `pytesseract`, `pandas`.

### Requirement 5: Kiểm thử E2E & Chuẩn CI 2 lớp

1. `tests/e2e/test_ocr_to_etl_flow.py` kiểm chứng trọn luồng: sinh ảnh mẫu có watermark -> ingest & OCR -> hiệu chỉnh qua API -> xuất CSV -> chạy ETL qua API -> kiểm tra PostgreSQL sạch -> chạy lại lần 2 lũy đẳng -> sửa lại tổng tiền gây `CONFLICT_KEY` -> đối soát `Verdict = PASS` -> khẳng định mã băm `data/raw/` bất biến.
2. Khi biến môi trường `CI=true`, mọi bài test tích hợp & E2E bắt buộc chạy thật (thiếu `TEST_DATABASE_DSN` hoặc Tesseract phải `FAIL` ngay, không được `skip`).
3. Có tệp `.github/workflows/ci.yml` mẫu chạy cả 2 lớp kiểm thử và `README.md` hướng dẫn vận hành đầy đủ.
