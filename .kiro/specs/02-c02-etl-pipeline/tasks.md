# Implementation Plan: C02 ETL Pipeline

## Overview

Mỗi task nhỏ, có thể giao riêng cho một agent code. Cuối mỗi task phải chạy `pytest` theo lệnh ghi trong task và toàn bộ test hiện có phải pass trước khi sang task kế tiếp. Ngôn ngữ: Python 3.11+. Tuân thủ `AGENTS.md`: không ghi vào `data/raw/` (ngoại trừ script sinh dữ liệu mẫu ở chế độ tạo mới), không dùng SQLite, domain không import thư viện cấm. Tên hàm test chứa mã `C02_TCxx` cho từng ca kiểm thử bắt buộc. Task có hậu tố `*` là tùy chọn nhưng nên làm vì chúng kiểm chứng property của thiết kế.

Điều kiện tiên quyết: spec `01-b04-ocr-pipeline` đã có `PostgresDb` (`src/infrastructure/persistence/postgres_db.py`), `PathGuard` (`src/infrastructure/storage/path_guard.py`) và phần `b04_ocr` của `schema.sql`. Nếu chưa có, hoàn thành các task 4.2 và 11.1 của spec đó trước. `src/bootstrap.py` và `configs/settings.yaml` có thể đã tồn tại, khi đó chỉ bổ sung, không ghi đè.

## Tasks

- [ ] 1. Khung dự án C02
  - [ ] 1.1 Tạo khung thư mục, hợp đồng dữ liệu mẫu và cấu hình
    - Tạo các gói có `__init__.py`: `src/domain/c02_etl`, `src/application/c02_etl`, `src/infrastructure/etl`, và thư mục `tests/fakes` nếu chưa có.
    - Thêm `openpyxl` vào `requirements.txt`.
    - Tạo `configs/schemas/ocr_source.yaml`, `branch_a.yaml`, `branch_b.yaml` theo mẫu trong `design.md`. `branch_a.yaml` dùng cột `txn, day, sku, qty, unit_vnd`; `branch_b.yaml` dùng `format: xlsx`, một `sheet` và cột `id, date, item, quantity, price`.
    - Thêm mục `c02` vào `configs/settings.yaml` (`schemas_dir`, `products_csv`, `reports_dir`). DSN lấy từ biến môi trường `C02_DSN`.
    - Thêm `tests/unit/test_c02_smoke_imports.py` kiểm tra import được các gói rỗng.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 1.1, 9.1, 10.2, 11.5, 13.2_
  - [ ] 1.2 Tạo `src/domain/c02_etl/models.py`
    - Cài đặt các ngoại lệ (`ContractError`, `SourceFileError`, `SourceSchemaError`, `ReconciliationError`, `EtlLoadError`), hằng `CANONICAL_FIELDS`, `REASON_PRIORITY` và các dataclass bất biến theo `design.md`, gồm thuộc tính `RunSummary.balanced`.
    - Viết `tests/unit/test_c02_models.py` kiểm tra tính bất biến (`frozen`), `balanced` đúng và sai, và `REASON_PRIORITY` đủ 5 mã.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 3.6, 8.2, 9.2_

- [ ] 2. Quy tắc nghiệp vụ trong domain
  - [ ] 2.1 Cài đặt hàm phân tích trong `src/domain/c02_etl/rules.py`
    - `clean_cell`, `parse_date_by_formats`, `to_iso`, `parse_qty`, `parse_unit_vnd`, `missing_required_columns`. Chỉ dùng thư viện chuẩn thuần, không I/O.
    - Viết `tests/unit/test_c02_rules_parse.py`: `test_C02_TC03_date_dd_mm_yyyy_to_iso` (`12/01/2027` thành `2027-01-12`), `test_C02_TC04_date_outside_contract_is_none` (`2027-01-12` với định dạng `%d/%m/%Y`, `31/02/2027`), `qty` và giá hợp lệ, âm, không phải số, và `test_C02_TC02_missing_required_columns` (cột thiếu được liệt kê đúng).
    - Chạy `pytest tests/unit/test_c02_rules_parse.py -q`.
    - _Requirements: 1.4, 2.2, 2.3, 2.4_
  - [ ]* 2.2 Property test cho phân tích ngày
    - **Property 1: Phân tích ngày khứ hồi theo định dạng hợp đồng**
    - Tệp `tests/unit/test_c02_prop_date.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_date.py -q`.
    - **Validates: Requirements 2.2, 2.3**
  - [ ]* 2.3 Property test cho phân tích giá
    - **Property 2: Phân tích giá khứ hồi có hệ số**
    - Tệp `tests/unit/test_c02_prop_price.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_price.py -q`.
    - **Validates: Requirements 2.4, 3.4**
  - [ ] 2.4 Cài đặt `map_row` và `validate_staging_row`
    - Thứ tự ưu tiên `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `INVALID_PRICE`, `UNKNOWN_SKU`; dòng lỗi mang `raw` bằng dòng gốc.
    - Viết `tests/unit/test_c02_rules_validate.py`: `test_C02_TC05_valid_p01_kept`, `test_C02_TC06_unknown_sku_rejected`, `test_C02_TC11_price_minus_one_invalid_price`, `test_C02_TC04_bad_date_rejected`, `qty = 0` và `qty` chữ, khóa rỗng, nhiều lỗi cùng lúc chọn đúng lý do ưu tiên, hằng số hợp đồng (`branch_id` và `sku` của nguồn OCR) được áp dụng.
    - Chạy `pytest tests/unit/test_c02_rules_validate.py -q`.
    - _Requirements: 2.1, 2.3, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 6.2, 6.4_
  - [ ]* 2.5 Property test cho ánh xạ không mất dữ liệu
    - **Property 3: Ánh xạ dòng không làm mất dữ liệu gốc**
    - Tệp `tests/unit/test_c02_prop_mapping.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_mapping.py -q`.
    - **Validates: Requirements 2.1, 6.4**
  - [ ]* 2.6 Property test cho lý do cách ly
    - **Property 4: Lý do cách ly đúng và theo thứ tự ưu tiên**
    - Tệp `tests/unit/test_c02_prop_reasons.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_reasons.py -q`.
    - **Validates: Requirements 2.3, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 6.2**
  - [ ] 2.7 Cài đặt `classify_batch`, `conflict_reject`, `to_clean_transaction`
    - Theo quy tắc nhóm khóa trong `design.md`: xung đột thì cách ly mọi dòng của khóa, không tự chọn.
    - Viết `tests/unit/test_c02_rules_classify.py`: `test_C02_TC07_exact_duplicate_counted` (1 accepted, 1 duplicate), `test_C02_TC08_same_key_different_price_conflict` (cả hai dòng `CONFLICT_KEY`), `test_C02_TC09_same_txn_different_branch_both_kept`, `test_C02_TC14_existing_key_different_content_conflict` (bản ghi cũ không bị đổi), khóa có sẵn cùng nội dung là `duplicates`, nhóm gồm hai dòng giống nhau và một dòng khác cho cả ba dòng `conflicts`.
    - Chạy `pytest tests/unit/test_c02_rules_classify.py -q`.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 5.1_
  - [ ]* 2.8 Property test cho bất biến phân loại
    - **Property 5: Bất biến phân loại trùng và xung đột**
    - Tệp `tests/unit/test_c02_prop_classify.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_classify.py -q`.
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 6.3**
  - [ ]* 2.9 Property test cho nhân bản dòng
    - **Property 7: Nhân bản dòng chỉ tăng số dòng trùng**
    - Tệp `tests/unit/test_c02_prop_duplicate_metamorphic.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_duplicate_metamorphic.py -q`.
    - **Validates: Requirements 4.1**
  - [ ]* 2.10 Property test cho bất biến thứ tự
    - **Property 8: Kết quả không phụ thuộc thứ tự dòng**
    - Tệp `tests/unit/test_c02_prop_order.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_order.py -q`.
    - **Validates: Requirements 4.1, 4.2, 4.6**
  - [ ]* 2.11 Property test cho chạy lại ở mức phân loại
    - **Property 9: Chạy lại trên kết quả cũ không nhận thêm dòng**
    - Tệp `tests/unit/test_c02_prop_reclassify.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_reclassify.py -q`.
    - **Validates: Requirements 7.3**
  - [ ] 2.12 Cài đặt `build_summary`, `check_balance`, `contract_digest`, `compute_run_id`, `failed_run_id`, `derive_source_stats`
    - Viết `tests/unit/test_c02_rules_balance.py`: `test_C02_TC15_balanced_100_90_8_2_success`, `test_C02_TC16_unbalanced_failed_and_raises`, `compute_run_id` bắt đầu bằng `RUN-`, `failed_run_id` có tiền tố `FAILED-`, `derive_source_stats` cho `duplicates = staged - accepted - rejected`.
    - Chạy `pytest tests/unit/test_c02_rules_balance.py -q`.
    - _Requirements: 7.1, 7.4, 8.1, 8.2, 8.3, 5.5_
  - [ ]* 2.13 Property test cho phân hoạch và cân bằng
    - **Property 6: Mỗi dòng đầu vào có đúng một kết quả và số dòng cân bằng**
    - Tệp `tests/unit/test_c02_prop_balance.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_balance.py -q`.
    - **Validates: Requirements 4.6, 8.1, 8.2, 8.3**
  - [ ]* 2.14 Property test cho Run_ID
    - **Property 10: Run_ID xác định theo nội dung đầu vào**
    - Tệp `tests/unit/test_c02_prop_run_id.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_c02_prop_run_id.py -q`.
    - **Validates: Requirements 7.1, 7.4**

- [ ] 3. Checkpoint: domain C02 hoàn chỉnh
  - Chạy `pytest tests/unit -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

- [ ] 4. Kiến trúc, hợp đồng và cấu hình
  - [ ] 4.1 Mở rộng `tests/unit/test_architecture.py` cho C02
    - Dùng `ast` quét: `domain/c02_etl` không import `cv2, PIL, pytesseract, pandas, psycopg, sqlalchemy, streamlit` và không gọi `open`, `Path.read_*`, `Path.write_*`; `application/c02_etl` không import `streamlit`, `psycopg`, `pandas` và không chứa chuỗi SQL (`SELECT `, `INSERT `, `UPDATE `, `DELETE `, `CREATE `); `presentation` chỉ import `src.application`, mô hình miền dạng `models` và `src.bootstrap`; không đâu import `sqlite3`.
    - Chạy `pytest tests/unit/test_architecture.py -q`.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 11.5_
  - [ ] 4.2 Cài đặt `src/infrastructure/etl/schema_mapper.py`
    - `parse_contract`, `load_contracts`, `YamlContractLoader`. Kiểm tra khóa bắt buộc, `date_formats` không rỗng, `unit_scale >= 1`, mỗi trường chuẩn có trong `columns` hoặc `constants`, mọi cột trong `columns` có trong `required_columns`; lỗi thì ném `ContractError` nêu tên tệp và khóa.
    - Viết `tests/unit/test_schema_mapper.py`: nạp đúng ba hợp đồng mẫu trong `configs/schemas/`, thiếu khóa, `date_formats` rỗng, trường chuẩn không có nguồn.
    - Chạy `pytest tests/unit/test_schema_mapper.py -q`.
    - _Requirements: 1.1, 1.2, 1.6_
  - [ ] 4.3 Cài đặt `src/infrastructure/config/c02_settings_loader.py`
    - `C02Settings` và `load_c02_settings`; DSN từ biến môi trường `C02_DSN`, thiếu thì báo lỗi rõ ràng.
    - Viết `tests/unit/test_c02_settings_loader.py` (YAML trong `tmp_path` và `monkeypatch`).
    - Chạy `pytest tests/unit/test_c02_settings_loader.py -q`.
    - _Requirements: 10.2, 10.4_

- [ ] 5. Đọc nguồn và ghi báo cáo
  - [ ] 5.1 Cài đặt `FileSourceReader.read` cho `CSV` trong `src/infrastructure/etl/file_readers.py`
    - Đọc bằng `pandas` với `dtype=str` và `keep_default_na=False`; `strip` ô, ô rỗng thành `None`; `row_no` từ 1; thiếu tệp thì `SourceFileError`; mở chỉ đọc.
    - Viết `tests/unit/test_file_readers.py`: `test_C02_TC01_read_all_rows_csv` (đủ dòng, `row_no` từ 1, giữ nguyên chuỗi như `0012`), thiếu tệp, tệp nguồn không đổi mã băm sau khi đọc, đọc `ocr_invoices.csv` UTF-8 có chữ tiếng Việt.
    - Chạy `pytest tests/unit/test_file_readers.py -q`.
    - _Requirements: 1.3, 1.5, 1.6, 1.7_
  - [ ] 5.2 Bổ sung `XLSX`, `read_products`, `file_digest`, `products_digest`
    - `XLSX` đọc theo `sheet` của hợp đồng; `products.csv` thiếu cột `sku` hoặc `name` thì `SourceSchemaError('products', ...)`; digest là SHA-256 nội dung tệp.
    - Viết thêm vào `tests/unit/test_file_readers.py` (sinh `XLSX` bằng `openpyxl` trong `tmp_path`): `test_C02_TC01_read_all_rows_xlsx`, `read_products` đúng, digest ổn định và đổi khi nội dung đổi.
    - Chạy `pytest tests/unit/test_file_readers.py -q`.
    - _Requirements: 1.3, 1.4, 3.7, 7.1_
  - [ ] 5.3 Cài đặt `src/infrastructure/etl/report_writer.py`
    - `ReportWriter.write` ghi `c02_quality_<run_id>.json` và `.md` vào `data/reports/` qua `PathGuard`.
    - Viết `tests/unit/test_c02_report_writer.py`: nội dung có Run_Status, bốn bộ đếm, thống kê theo nguồn, số dòng lỗi theo lý do; ghi vào `data/raw/` bị từ chối.
    - Chạy `pytest tests/unit/test_c02_report_writer.py -q`.
    - _Requirements: 8.5, 8.6, 10.1, 10.2_

- [ ] 6. Checkpoint: hạ tầng không cần cơ sở dữ liệu
  - Chạy `pytest tests/unit -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

- [ ] 7. Lưu trữ PostgreSQL
  - [ ] 7.1 Thêm DDL C02 vào `src/infrastructure/persistence/schema.sql`
    - Thêm nguyên văn phần DDL trong `design.md` (hai schema, năm bảng, `CHECK run_log_balanced_when_success`, `UNIQUE (run_id, source_file, row_no)`, chỉ mục) sau phần `b04_ocr`. Dùng `IF NOT EXISTS` ở mọi nơi.
    - Viết `tests/integration/test_c02_schema.py` (`skipif` thiếu `C02_TEST_DSN`): áp dụng schema hai lần không lỗi, `qty = 0` và `unit_vnd = -1` bị từ chối, `reason` ngoài tập bị từ chối, `run_log` `SUCCESS` không cân bằng bị từ chối, `FAILED` không cân bằng được chấp nhận, `raw` là `JSONB`, khóa chính `(branch_id, txn_id)`.
    - Chạy `pytest tests/integration/test_c02_schema.py -q`.
    - _Requirements: 8.7, 11.1, 11.2, 11.3, 6.5_
  - [ ] 7.2 Cài đặt `EtlRepository` và `PgEtlTransaction` trong `src/infrastructure/persistence/etl_repository.py`
    - `transaction`, `lock`, `purge_run`, `upsert_products`, `fetch_existing`, `upsert_run_log`, `insert_staging`, `insert_rejects`, `insert_clean`, `count_by_run`, `record_failed_run`. Truy vấn tham số hóa; `ROLLBACK` khi khối `with` ném ngoại lệ.
    - Viết `tests/integration/test_etl_repository.py` (`skipif` thiếu DSN): `test_C02_TC09_two_branches_same_txn_kept`, `test_C02_TC10_rollback_leaves_no_partial_data` (gây lỗi sau khi chèn một phần), `test_C02_TC12_rejected_row_not_in_clean` và `raw` JSONB đọc lại bằng đúng nội dung, `purge_run` rồi nạp lại không nhân đôi, `fetch_existing` trả đúng nội dung, `upsert_products` hai lần không nhân đôi, `record_failed_run` không đổi dòng `SUCCESS`.
    - Chạy `pytest tests/integration/test_etl_repository.py -q`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 6.1, 6.3, 7.2, 11.4_
  - [ ] 7.3 Bổ sung các truy vấn báo cáo vào `EtlRepository`
    - `get_run`, `latest_run_id`, `staged_counts_by_source`, `accepted_counts_by_source`, `reject_counts_by_source`, `reject_counts_by_reason`, `list_rejects`.
    - Viết thêm vào `tests/integration/test_etl_repository.py`: các số đếm khớp dữ liệu đã nạp, `latest_run_id` chọn lần `SUCCESS` mới nhất.
    - Chạy `pytest tests/integration/test_etl_repository.py -q`.
    - _Requirements: 8.5, 12.5_

- [ ] 8. Use case ở tầng application
  - [ ] 8.1 Tạo `ports.py`, `services.py` và `MemoryEtlRepository`
    - `src/application/c02_etl/ports.py` (Protocol), `services.py` (`C02Services`).
    - `tests/fakes/memory_etl_repository.py`: cài đặt `EtlRepositoryPort` trong bộ nhớ, có giao dịch sao chép trạng thái và `ROLLBACK` khi lỗi, có thể chèn lỗi giả lập ở bước thứ N; `tests/fakes/fake_source_reader.py` và `fake_contract_loader.py` cho các cổng còn lại.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 9.1, 9.3_
  - [ ] 8.2 Cài đặt `RunEtlPipeline.run` cho đường chạy thành công
    - Trình tự: nạp hợp đồng, đọc nguồn và `products`, kiểm tra cột, ánh xạ và kiểm tra, tính `Run_ID`, mở giao dịch, `purge_run`, `upsert_products`, `fetch_existing`, `classify_batch`, `check_balance`, ghi `run_log`, `staging`, `rejects`, `clean`, xác minh số dòng.
    - Viết `tests/unit/test_run_pipeline_flows.py` với bản giả: `test_C02_TC01_pipeline_reads_all_rows_from_a_and_b`, `test_C02_TC05_valid_row_loaded_with_run_id_and_source_file`, `test_C02_TC09_same_txn_two_branches_two_rows`, `test_C02_TC15_hundred_rows_balanced_success` (100 vào, 90 sạch, 8 lỗi, 2 trùng), mọi dòng vào `staging` kể cả dòng lỗi.
    - Chạy `pytest tests/unit/test_run_pipeline_flows.py -q`.
    - _Requirements: 1.1, 1.3, 2.5, 3.1, 5.1, 5.4, 8.1, 8.2, 8.4_
  - [ ] 8.3 Cài đặt đường chạy thất bại
    - `SourceSchemaError` trước khi nạp; `ReconciliationError` và `EtlLoadError` thì `ROLLBACK`, ghi `run_log` `FAILED` dưới `failed_run_id`, rồi ném lại ngoại lệ gốc. Lỗi khi ghi `FAILED` chỉ ghi cảnh báo.
    - Viết `tests/unit/test_run_pipeline_failures.py`: `test_C02_TC02_missing_column_aborts_without_loading` (không có dòng `clean`, `staging`, `rejects`), `test_C02_TC10_failure_mid_load_rolls_back_everything` (chèn lỗi sau `insert_rejects`), `test_C02_TC16_unbalanced_run_failed_not_confirmed` (cố ý bơm bộ đếm sai), `run_log` `FAILED` mang `run_id` khác và không đổi dòng `SUCCESS` cũ, thiếu tệp nguồn.
    - Chạy `pytest tests/unit/test_run_pipeline_failures.py -q`.
    - _Requirements: 1.4, 1.5, 5.3, 5.5, 8.3_
  - [ ] 8.4 Kiểm tra các luồng cách ly và trùng ở mức use case
    - Viết `tests/unit/test_run_pipeline_rejects.py`: `test_C02_TC04_bad_date_goes_to_rejects`, `test_C02_TC06_unknown_sku_rejected`, `test_C02_TC07_exact_duplicate_one_clean_one_duplicate`, `test_C02_TC08_conflict_key_both_rows_rejected`, `test_C02_TC11_negative_price_reason_invalid_price`, `test_C02_TC12_rejected_rows_absent_from_clean`, nội dung `raw` bằng dòng gốc.
    - Chạy `pytest tests/unit/test_run_pipeline_rejects.py -q`.
    - _Requirements: 2.3, 3.5, 4.1, 4.2, 6.1, 6.2, 6.3, 6.4_
  - [ ] 8.5 Kiểm tra lũy đẳng ở mức use case
    - Viết `tests/unit/test_run_pipeline_idempotence.py`: `test_C02_TC13_run_twice_same_state` (so sánh sao chép bảng và `run_log` sau lần 1 và lần 2), `test_C02_TC14_changed_price_same_key_reports_conflict` (lần hai có `Run_ID` khác, dòng đã đổi giá bị `CONFLICT_KEY`, bản ghi lần một giữ nguyên), `Run_ID` đổi khi nội dung tệp đổi.
    - Chạy `pytest tests/unit/test_run_pipeline_idempotence.py -q`.
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 4.4_
  - [ ]* 8.6 Property test cho lũy đẳng của pipeline
    - **Property 11: Pipeline lũy đẳng so với mô hình tham chiếu**
    - Tệp `tests/unit/test_run_pipeline_prop_idempotence.py` dùng `MemoryEtlRepository` và nguồn giả lập sinh ngẫu nhiên, `max_examples=100`.
    - Chạy `pytest tests/unit/test_run_pipeline_prop_idempotence.py -q`.
    - **Validates: Requirements 5.1, 7.2, 7.3, 8.2**
  - [ ] 8.7 Cài đặt `GenerateQualityReport`
    - `build` (dùng các truy vấn báo cáo và `derive_source_stats`) và `run` (gọi `ReportWriterPort`). `run_id` rỗng thì lấy `latest_run_id`.
    - Viết `tests/unit/test_generate_quality_report.py` với repository giả: đủ bộ đếm, `by_source` có `duplicates` suy ra đúng, `rejects_by_reason` đúng, `balanced` đúng, chưa có lần chạy nào thì báo lỗi rõ ràng.
    - Chạy `pytest tests/unit/test_generate_quality_report.py -q`.
    - _Requirements: 8.5, 8.6_

- [ ] 9. Checkpoint: tầng application hoàn chỉnh
  - Chạy `pytest tests/unit tests/integration -q`. Đảm bảo mọi test pass (test cần PostgreSQL được `skip` nếu thiếu), hỏi người dùng nếu có thắc mắc.

- [ ] 10. Lắp ghép, dòng lệnh và giao diện
  - [ ] 10.1 Thêm `build_c02_services` vào `src/bootstrap.py`
    - Nối `YamlContractLoader`, `FileSourceReader`, `EtlRepository`, `ReportWriter` vào `RunEtlPipeline` và `GenerateQualityReport`. Tạo `bootstrap.py` nếu chưa có, ngược lại chỉ bổ sung.
    - Viết `tests/unit/test_bootstrap_c02.py` kiểm tra đối tượng được dựng đủ (DSN giả với `monkeypatch`, không kết nối thật).
    - Chạy `pytest tests/unit/test_bootstrap_c02.py -q`.
    - _Requirements: 9.1, 9.5_
  - [ ] 10.2 Cài đặt `src/presentation/cli/run_c02_pipeline.py`
    - Tham số `--config`, `--source` (lặp lại được), `--no-report`. In tóm tắt bốn bộ đếm và Run_Status. Mã thoát `0`, `1`, `2` theo `design.md`.
    - Viết `tests/unit/test_cli_run_c02_pipeline.py` với `C02Services` giả: thành công cho mã `0`, `ReconciliationError` và `EtlLoadError` cho mã `1`, `ContractError`, `SourceSchemaError`, `SourceFileError` cho mã `2` kèm nguyên nhân.
    - Chạy `pytest tests/unit/test_cli_run_c02_pipeline.py -q`.
    - _Requirements: 12.1, 12.2, 12.3, 12.4_
  - [ ] 10.3 Cài đặt `src/presentation/ui/page_c02_etl.py`
    - `render_etl_page(services)`: chọn nguồn, nút Chạy, bốn bộ đếm cùng trạng thái, bảng lỗi theo lý do; lỗi nghiệp vụ hiển thị bằng `st.error`. Không chứa logic làm sạch hay truy vấn DB.
    - Viết `tests/unit/test_page_c02_etl.py` dùng `streamlit.testing.v1.AppTest` với `C02Services` giả: bấm nút hiển thị bốn bộ đếm và bảng lỗi, lỗi mất cân bằng hiển thị `st.error`.
    - Chạy `pytest tests/unit/test_page_c02_etl.py tests/unit/test_architecture.py -q`.
    - _Requirements: 12.5, 9.5_

- [ ] 11. Script sinh dữ liệu mẫu `scripts/generate_c02_sample_data.py`
  - Cài đặt `build_products`, `build_branch_a_rows`, `build_branch_b_rows`, `write_sources`, `main` theo `design.md`. Tệp `branch_a.csv` có cột `txn, day, sku, qty, unit_vnd` và `branch_b.xlsx` có cột `id, date, item, quantity, price`. Dữ liệu có dòng hợp lệ, trùng chính xác, xung đột khóa, ngày sai, giá âm, SKU lạ, và `txn_id` trùng giữa hai chi nhánh. `products.csv` có SKU `OCR_INVOICE`. Chỉ tạo mới tệp (chế độ `"x"`), tệp đã có thì báo lỗi, không ghi đè.
  - Viết `tests/unit/test_generate_c02_sample_data.py` (ghi vào `tmp_path`): đủ ba tệp, `XLSX` đọc được, có đủ các loại dòng lỗi mong muốn khi chạy qua `validate_staging_row`, chạy lần hai báo lỗi và mã băm tệp cũ không đổi.
  - Chạy `pytest tests/unit/test_generate_c02_sample_data.py -q`.
  - _Requirements: 10.3, 13.4, 13.5_

- [ ] 12. Kiểm thử đầu cuối trên PostgreSQL thật
  - Viết `tests/e2e/test_c02_end_to_end.py` (`skipif` thiếu `C02_TEST_DSN`): sinh dữ liệu mẫu vào thư mục tạm, chạy pipeline qua `bootstrap` hai lần: `test_C02_TC13_e2e_rerun_does_not_duplicate` (số dòng các bảng và `run_log` không đổi), `test_C02_TC10_e2e_rollback_on_injected_failure`, `test_C02_TC14_e2e_changed_source_reports_conflict` (sửa giá một dòng ở bản sao tệp nguồn), `test_C02_TC15_e2e_balanced`. Khẳng định các tệp nguồn không đổi mã băm và cân bằng `input_count = accepted + rejected + duplicates`.
  - Chạy `pytest tests/e2e/test_c02_end_to_end.py -q`.
  - _Requirements: 5.2, 5.3, 7.3, 8.2, 8.5, 10.1, 11.1_

- [ ] 13. Kiểm tra độ phủ TC và cập nhật `.ai-context.md`
  - Thêm `tests/unit/test_c02_tc_coverage.py` thu thập tên hàm test bằng `ast` và khẳng định mỗi `C02_TC01` đến `C02_TC16` xuất hiện trong ít nhất một tên hàm test.
  - Tạo hoặc cập nhật `.ai-context.md`: đã làm gì, trạng thái từng task của spec `02-c02-etl-pipeline`, việc tiếp theo.
  - Chạy `pytest -q`.
  - _Requirements: 13.1, 13.2, 13.3_

- [ ] 14. Checkpoint cuối
  - Chạy `pytest -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

## Notes

- Task có hậu tố `*` là tùy chọn; bỏ qua được để ra MVP nhanh hơn.
- Test cần PostgreSQL dùng `skipif` (biến `C02_TEST_DSN`), nên `pytest` vẫn pass khi máy thiếu DB.
- Mỗi property test gắn đúng một Property trong `design.md` và dùng `hypothesis` với ít nhất 100 ví dụ.
- Khi triển khai `classify_batch`, nhớ rằng khóa có từ hai nội dung khác nhau thì cách ly mọi dòng của khóa đó, kể cả dòng trùng chính xác nằm cùng nhóm.
- Cuối mỗi phiên làm việc, cập nhật `.ai-context.md` theo `AGENTS.md`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "4.1", "4.3"] },
    { "id": 2, "tasks": ["2.1", "2.7", "2.12", "4.2", "5.1", "5.3"] },
    { "id": 3, "tasks": ["2.2", "2.3", "2.4", "2.8", "2.9", "2.10", "2.11", "2.13", "2.14", "5.2"] },
    { "id": 4, "tasks": ["2.5", "2.6"] },
    { "id": 5, "tasks": ["3"] },
    { "id": 6, "tasks": ["6"] },
    { "id": 7, "tasks": ["7.1", "8.1"] },
    { "id": 8, "tasks": ["7.2", "8.2", "8.7"] },
    { "id": 9, "tasks": ["7.3", "8.3", "8.4", "8.5"] },
    { "id": 10, "tasks": ["8.6"] },
    { "id": 11, "tasks": ["9"] },
    { "id": 12, "tasks": ["10.1"] },
    { "id": 13, "tasks": ["10.2", "10.3", "11"] },
    { "id": 14, "tasks": ["12"] },
    { "id": 15, "tasks": ["13"] },
    { "id": 16, "tasks": ["14"] }
  ]
}
```
