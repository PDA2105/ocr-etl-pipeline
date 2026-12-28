# Requirements Document — 02: ETL Pipeline

## Introduction

Phân hệ **ETL Pipeline** đọc dữ liệu giao dịch từ nhiều nguồn (`data/processed/ocr_invoices.csv` từ phân hệ OCR và các tệp `CSV`/`XLSX` của chi nhánh trong `data/raw/etl_sources/`) theo hợp đồng dữ liệu YAML (`configs/schemas/*.yaml`), chuẩn hóa về schema chung với ngày ISO `YYYY-MM-DD`, kiểm tra chất lượng miền, phân loại trùng chính xác và xung đột khóa (`CONFLICT_KEY`), rồi nạp nguyên tử vào PostgreSQL (hai schema `staging` và `clean`). Dòng lỗi được cách ly vào `clean.rejects` (cột `raw` kiểu `JSONB`). Mỗi lần chạy đảm bảo lũy đẳng và thỏa phương trình cân bằng `input_count = accepted + rejected + duplicates`. Hệ thống mở **RESTful API (FastAPI)** tại `/api/v1/etl/*` để **Streamlit Client độc lập (`ui/`)** kích hoạt và tra cứu qua HTTP.

Điều kiện tiên quyết: dùng chung `PostgresDb`, `PathGuard`, `configs/settings.yaml` và `src/infrastructure/persistence/schema.sql` với spec `01-ocr-pipeline`.

Giả định chuẩn:
- Khóa duy nhất giao dịch là `(branch_id, txn_id)`.
- `branch_id` của chi nhánh lấy từ hằng hợp đồng (`SRC_A`, `SRC_B`); nguồn hóa đơn OCR là `SRC_OCR` (`txn_id <- invoice_no`, `unit_vnd <- total_vnd`, hằng `qty = 1`, `sku = OCR_INVOICE`).
- Danh mục chuẩn `data/raw/etl_sources/products.csv` có cột `sku, name` (gồm `OCR_INVOICE`).
- `branch_a.csv` có cột `txn, day, sku, qty, unit_vnd`; `branch_b.xlsx` có cột `id, date, item, quantity, price`.

## Glossary

- **ETL_System**: Toàn bộ phân hệ ETL (Backend 4 tầng + UI Client tương ứng).
- **Data_Contract**: Tệp YAML trong `configs/schemas/` mô tả một nguồn dữ liệu.
- **Contract_Loader**: Thành phần nạp và kiểm tra các Data_Contract (`YamlContractLoader`).
- **Source_Reader**: Thành phần đọc chỉ đọc `CSV`/`XLSX` và `products.csv` (`FileSourceReader`).
- **Validator & Deduplicator**: Các hàm thuần trong `src/domain/etl/rules.py`.
- **Repository & Loader**: `EtlRepository` / `PgEtlTransaction` dùng `psycopg` v3 bọc `TRANSACTION` / `ROLLBACK`.
- **ETL_API**: FastAPI router tại `src/presentation/api/routers/etl.py` (`/api/v1/etl/...`).
- **ETL_UI**: Trang giao diện Streamlit độc lập tại `ui/pages/etl_pipeline.py` gọi `ETL_API` qua `httpx`.
- **ETL_CLI**: Lệnh `src/presentation/cli/run_etl_pipeline.py` (exit codes `0/1/2`).
- **Transaction_Key**: Cặp `(branch_id, txn_id)`.
- **Row_Content**: Bộ `(date, sku, qty, unit_vnd)` đã chuẩn hóa.
- **Reason_Code**: Một trong `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `INVALID_PRICE`, `UNKNOWN_SKU`, `CONFLICT_KEY`.

## Requirements

### Requirement 1: Đọc đa nguồn theo hợp đồng dữ liệu YAML (US01)

1. WHEN pipeline khởi chạy, THE Contract_Loader SHALL nạp mọi tệp `configs/schemas/*.yaml`; hợp đồng sai cấu trúc ném `ContractError`.
2. WHEN tệp nguồn có đủ cột bắt buộc, THE Source_Reader SHALL đọc toàn bộ dòng dữ liệu (`CSV`/`XLSX`) dạng chuỗi và đánh `row_no` từ 1 (`ETL_TC01`).
3. IF tệp nguồn thiếu cột bắt buộc, THEN THE ETL_System SHALL dừng với `SourceSchemaError` nêu tên nguồn cùng cột thiếu, không nạp dòng nào (`ETL_TC02`).
4. IF tệp nguồn không tồn tại, THEN THE Source_Reader SHALL ném `SourceFileError` và không nạp dòng nào.
5. THE Source_Reader SHALL mở tệp ở chế độ chỉ đọc, giữ nguyên mã băm SHA-256 của tệp nguồn.

### Requirement 2: Chuẩn hóa schema, kiểu và ngày ISO (US02)

1. Mọi `Source_Row` được ánh xạ thành `StagingRow` theo `columns` và `constants` của hợp đồng, bảo toàn nguyên vẹn dòng gốc trong `raw_payload`.
2. Chuỗi ngày khớp `date_formats` của hợp đồng và có thật trên lịch được chuẩn hóa về `YYYY-MM-DD`, ví dụ `12/01/2027` -> `2027-01-12` (`ETL_TC03`).
3. Ngày rỗng, lệch định dạng hợp đồng hoặc không tồn tại trên lịch bị cách ly với `BAD_DATE` (`ETL_TC04`).
4. Giá trị `unit_vnd` được nhân với `unit_scale >= 1`. Mọi `StagingRow` (kể cả dòng lỗi) đều được lưu vào `staging.staging_transactions`.

### Requirement 3: Kiểm tra chất lượng dòng (US03)

1. Dòng có `branch_id`, `txn_id` không rỗng, ngày hợp lệ, `qty > 0` nguyên, `unit_vnd >= 0` nguyên và `sku` tồn tại trong `clean.products` được giữ làm ứng viên sạch (`ETL_TC05`).
2. Dòng có `sku` không tồn tại trong `products` bị cách ly với `UNKNOWN_SKU` (`ETL_TC06`).
3. Khi một dòng vi phạm nhiều quy tắc, gán duy nhất 1 `Reason_Code` theo thứ tự ưu tiên: `MISSING_KEY` -> `BAD_DATE` -> `INVALID_QTY` -> `INVALID_PRICE` -> `UNKNOWN_SKU`.

### Requirement 4: Trùng chính xác và xung đột khóa (US04)

1. Nhiều dòng hợp lệ cùng `Transaction_Key` và cùng `Row_Content` trong lô: nhận 1 dòng vào `accepted`, các dòng còn lại tính vào `duplicates` (`ETL_TC07`).
2. Các dòng cùng `Transaction_Key` nhưng khác `Row_Content` trong cùng lô: cách ly toàn bộ nhóm vào `clean.rejects` với `CONFLICT_KEY`, không tự chọn (`ETL_TC08`).
3. Khóa đã tồn tại trong `clean.clean_transactions` với cùng `Row_Content` -> tính `duplicates`; khác `Row_Content` -> cách ly dòng mới với `CONFLICT_KEY` và giữ nguyên bản ghi cũ (`ETL_TC14`).

### Requirement 5: Nạp nguyên tử PostgreSQL (US05)

1. Hai dòng có cùng `txn_id` nhưng khác `branch_id` (ví dụ `SRC_A, T01` và `SRC_B, T01`) đều được lưu giữ đủ 2 bản ghi (`ETL_TC09`).
2. Toàn bộ thao tác nạp của một lần chạy bọc trong một `TRANSACTION` duy nhất có `pg_advisory_xact_lock`; bất kỳ lỗi nào giữa lô phải `ROLLBACK` sạch sẽ, không để dữ liệu dở dang (`ETL_TC10`).
3. Lần chạy thất bại ghi `clean.run_log` với `status = 'FAILED'` dưới `FAILED-<run_id>-<UTC>` trong giao dịch riêng sau `ROLLBACK`, không ghi đè dòng `SUCCESS` trước đó.

### Requirement 6: Hồ sơ dòng lỗi dạng JSONB (US06)

1. Dòng có `unit_vnd = -1` bị cách ly vào `clean.rejects` với `reason = 'INVALID_PRICE'` và cột `raw` kiểu `JSONB` lưu nguyên dòng gốc (`ETL_TC11`).
2. Không một dòng bị cách ly nào được xuất hiện trong `clean.clean_transactions` (`ETL_TC12`).

### Requirement 7: Lũy đẳng khi chạy lại (US07)

1. `Run_ID` suy ra tất định từ SHA-256 của nội dung tệp nguồn, `products.csv` và hợp đồng YAML.
2. Chạy 2 lần liên tiếp trên cùng bộ tệp và cấu hình: `purge_run` và nạp lại trong cùng `TRANSACTION`, để lại trạng thái `staging_transactions`, `rejects`, `clean_transactions`, `run_log` giống hệt lần 1 (`ETL_TC13`).
3. Thay đổi nội dung một dòng cùng khóa ở lần chạy sau sinh `Run_ID` mới và báo `CONFLICT_KEY` đúng quy tắc (`ETL_TC14`).

### Requirement 8: Báo cáo chất lượng & cân bằng dòng (US08)

1. Khi `input_count = accepted + rejected + duplicates`, đặt `status = 'SUCCESS'` (`ETL_TC15`).
2. Khi mất cân bằng, `ROLLBACK`, đặt `status = 'FAILED'` và ném `ReconciliationError`, không xác nhận đạt (`ETL_TC16`).
3. Ràng buộc `CHECK run_log_balanced_when_success` chặn ghi `SUCCESS` mất cân bằng ngay ở tầng PostgreSQL. Báo cáo xuất ra `data/reports/etl_quality_<run_id>.{json,md}`.

### Requirement 9: RESTful API, CLI, UI Client & CI

1. `ETL_CLI` (`run_etl_pipeline.py`) trả mã thoát `0` (`SUCCESS`), `1` (`ReconciliationError` / `EtlLoadError`), `2` (`ContractError` / `SourceSchemaError` / `SourceFileError`).
2. `ETL_API` (`src/presentation/api/routers/etl.py`) cung cấp các endpoint kích hoạt ETL, xem báo cáo chất lượng và lọc `rejects` theo `reason`.
3. `ETL_UI` (`ui/pages/etl_pipeline.py`) nằm ngoài `src/`, chỉ gọi `ETL_API` qua `httpx`, không import `src.*`.
4. Đủ bài kiểm thử tự động mang mã `ETL_TC01` đến `ETL_TC16`; tuân thủ chiến lược CI 2 lớp (`CI=true` cấm skip DB test).
