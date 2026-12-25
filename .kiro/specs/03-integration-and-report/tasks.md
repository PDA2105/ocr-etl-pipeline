# Implementation Plan: Integration and Report

## Overview

Mỗi task nhỏ, có thể giao riêng cho một agent code. Cuối mỗi task phải chạy `pytest` theo lệnh ghi trong task và toàn bộ test hiện có phải pass trước khi sang task kế tiếp. Ngôn ngữ: Python 3.11+. Tuân thủ `AGENTS.md`: không ghi vào `data/raw/` (trừ script sinh dữ liệu mẫu ở chế độ tạo mới), không dùng SQLite, domain không import thư viện cấm. Task có hậu tố `*` là tùy chọn nhưng nên làm vì chúng kiểm chứng property của thiết kế.

Điều kiện tiên quyết: các spec `01-b04-ocr-pipeline` và `02-c02-etl-pipeline` đã được triển khai (ít nhất `FileIO`, `ImagePreprocessor`, `ExtractInvoice`, `ReviewInvoice`, `EvaluateOcr`, `YamlContractLoader`, `FileSourceReader`, `RunEtlPipeline`, `GenerateQualityReport`, `EtlRepository`, `PostgresDb`, `PathGuard`, `scripts/generate_sample_data.py`, `scripts/generate_c02_sample_data.py`, `src/bootstrap.py`). Các task bên dưới sửa nhỏ một vài thành phần đó và ghi rõ tệp nào.

## Tasks

- [ ] 1. Chốt hợp đồng dữ liệu B04 sang C02
  - [ ] 1.1 Chốt `ocr_source.yaml` và hằng `INVOICE_CSV_COLUMNS`
    - Cập nhật `configs/schemas/ocr_source.yaml` theo bản chốt trong `design.md` (`encoding: utf-8-sig`, ánh xạ, hằng số, `required_columns` đủ 5 cột).
    - Thêm hằng `INVOICE_CSV_COLUMNS` vào `src/infrastructure/ocr/file_io.py`; `write_invoices_csv` dùng hằng này làm tiêu đề và sắp dòng theo `doc_id`.
    - Viết `tests/integration/test_handoff_contract.py`: `INVOICE_CSV_COLUMNS` bằng `required_columns` của `ocr_source.yaml` (cả thứ tự); nội dung ánh xạ và hằng số của hợp đồng; tệp ghi bằng `FileIO` đọc được qua `FileSourceReader` và cho ứng viên sạch; tệp có BOM đọc đúng tên cột; `vendor` có dấu phẩy, nháy kép và chữ có dấu; thiếu một cột thì `SourceSchemaError` nêu cột thiếu; đường dẫn hợp đồng nằm dưới `data/processed/`.
    - Chạy `pytest tests/integration/test_handoff_contract.py -q`.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8_
  - [ ]* 1.2 Property test cho hợp đồng B04 sang C02
    - **Property 1: Hóa đơn đi qua hợp đồng B04 sang C02 không đổi giá trị**
    - Tệp `tests/integration/test_handoff_contract_prop.py`, `max_examples=100`, dùng `tmp_path` cho mỗi ví dụ.
    - Chạy `pytest tests/integration/test_handoff_contract_prop.py -q`.
    - **Validates: Requirements 1.2, 1.5, 1.6**

- [ ] 2. PostgreSQL bằng Docker và schema hợp nhất
  - [ ] 2.1 Hợp nhất `src/infrastructure/persistence/schema.sql` thành 3 schema
    - Dùng nguyên văn DDL trong `design.md` của spec này. Nếu tệp đã có nội dung từ spec 01 và spec 02, đối chiếu và thay bằng bản chốt, không để trùng định nghĩa.
    - Viết `tests/integration/test_full_schema.py` (`skipif` thiếu `C02_TEST_DSN`): áp dụng hai lần không lỗi và không mất dữ liệu đã chèn; có đủ 3 schema và 9 bảng; `rejects.raw` và `staging_transactions.raw_payload` có kiểu `jsonb`; khóa chính `clean_transactions` là `(branch_id, txn_id)`; `run_log` `SUCCESS` không cân bằng bị từ chối; `images.split_set` sai bị từ chối; `labels.total_vnd` âm bị từ chối.
    - Thêm kiểm tra không dùng DB: tệp chứa `CREATE SCHEMA IF NOT EXISTS` cho cả 3 schema và không chứa `DROP`.
    - Chạy `pytest tests/integration/test_full_schema.py -q`.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_
  - [ ] 2.2 Tạo `docker-compose.yml`, `.env.example`, `.gitignore` và script khởi tạo
    - `docker-compose.yml` theo `design.md`; `docker/postgres/initdb/00_create_test_db.sql`; `.env.example`; thêm `.env` vào `.gitignore` (tạo tệp nếu chưa có, nếu có thì chỉ thêm dòng).
    - Viết `tests/unit/test_compose_file.py` (dùng `PyYAML`): ảnh `postgres:16`, có `healthcheck` dùng `pg_isready`, có volume có tên, mật khẩu lấy từ biến môi trường và không có chuỗi mật khẩu viết sẵn, cổng gắn `127.0.0.1`, `schema.sql` được gắn với hậu tố `:ro` vào `/docker-entrypoint-initdb.d/`, `.gitignore` chứa `.env`, `.env.example` có đủ `POSTGRES_PASSWORD`, `B04_DSN`, `C02_DSN`, `B04_TEST_DSN`, `C02_TEST_DSN`.
    - Chạy `pytest tests/unit/test_compose_file.py -q`.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
  - [ ] 2.3 Cài đặt `scripts/apply_schema.py`
    - `build_parser`, `main`: dùng `PostgresDb.apply_schema`; mặc định đọc DSN từ biến môi trường `C02_DSN`; in danh sách schema; mã thoát `0` hoặc `1`.
    - Viết `tests/unit/test_apply_schema_cli.py` (mô phỏng `PostgresDb` bằng bản giả): thành công in đủ 3 schema và mã `0`; lỗi kết nối cho mã `1` và in nguyên nhân; thiếu DSN cho mã `1`. Thêm một bài `skipif` thiếu DSN áp dụng schema thật hai lần.
    - Chạy `pytest tests/unit/test_apply_schema_cli.py -q`.
    - _Requirements: 2.7, 2.8_

- [ ] 3. Checkpoint: hợp đồng và cơ sở dữ liệu
  - Chạy `pytest tests/unit tests/integration -q`. Đảm bảo mọi test pass (test cần PostgreSQL được `skip` nếu thiếu), hỏi người dùng nếu có thắc mắc.

- [ ] 4. Đối soát B04 và C02
  - [ ] 4.1 Tạo `src/domain/integration/models.py` và `rules.py`
    - Các dataclass, hằng `OCR_CSV_NAME`, `OCR_SKU`, `PreflightResult.ready`, hàm `evaluate_preflight`, `check_handoff`, `decide_verdict`, `build_notes`, `build_report` theo `design.md`. Chỉ dùng thư viện chuẩn thuần.
    - Viết `tests/unit/test_integration_rules.py`: `NOT_RUN` khi `staged_count` là `None` hoặc `0`, `MATCH`, `MISMATCH`; `NO_RUN`; `PASS` khi `SUCCESS`, cân bằng, `MATCH`; `FAIL` khi `FAILED`, mất cân bằng hoặc `MISMATCH`; Preflight khi thiếu tệp, thiếu cột, thiếu SKU, tệp rỗng chỉ có cảnh báo `CSV_EMPTY`.
    - Chạy `pytest tests/unit/test_integration_rules.py -q`.
    - _Requirements: 1.9, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.9, 7.2_
  - [ ]* 4.2 Property test cho Handoff_Check và Verdict
    - **Property 2: Quy tắc Handoff_Check và Verdict**
    - Tệp `tests/unit/test_integration_prop_verdict.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_integration_prop_verdict.py -q`.
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**
  - [ ]* 4.3 Property test cho Preflight
    - **Property 3: Kết quả Preflight khớp tập cột và tập SKU**
    - Tệp `tests/unit/test_integration_prop_preflight.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_integration_prop_preflight.py -q`.
    - **Validates: Requirements 1.9, 5.9**
  - [ ] 4.4 Tách `EvaluateOcr.compute` khỏi `EvaluateOcr.run` (sửa spec 01)
    - Sửa `src/application/b04_ocr/evaluate_ocr.py`: `compute(split_set)` chỉ đọc DB và trả `EvaluationReport`; `run` gọi `compute` rồi ghi báo cáo như trước.
    - Cập nhật `tests/unit/test_evaluate_ocr.py`: `compute` không gọi `write_report`, `run` vẫn ghi báo cáo, hai hàm cho cùng `EvaluationReport`; các bài TC15 và TC16 hiện có vẫn pass.
    - Chạy `pytest tests/unit/test_evaluate_ocr.py -q`.
    - _Requirements: 5.11_
  - [ ] 4.5 Cài đặt `HandoffService.preflight`, `ports.py`, `services.py`
    - `src/application/integration/ports.py` (`IntegrationReportWriterPort`), `services.py` (`IntegrationServices`), `handoff_service.py` (`HandoffService.preflight`).
    - Viết `tests/unit/test_handoff_service.py` với bản giả của `ContractLoaderPort`, `SourceReaderPort`: CSV có đủ cột và SKU thì `ready`; CSV thiếu (`SourceFileError`) thì `CSV_MISSING`; thiếu cột; thiếu `OCR_INVOICE`.
    - Chạy `pytest tests/unit/test_handoff_service.py -q`.
    - _Requirements: 1.9, 5.9, 7.3_
  - [ ] 4.6 Cài đặt `HandoffService.reconcile`, `write_report` và `IntegrationReportWriter`
    - `reconcile`: dùng `quality.build`, `evaluate.compute`, đếm dòng CSV hiện tại và `staged_counts_by_source`, không ghi DB và không ghi tệp. `write_report` gọi `IntegrationReportWriter.write` (ghi `integration_<run_id>.json` và `.md` qua `PathGuard`, nội dung tất định).
    - Viết thêm vào `tests/unit/test_handoff_service.py` và `tests/unit/test_integration_report_writer.py`: `PASS` với `MATCH`; `FAIL` khi CSV xuất lại làm số dòng khác; `NO_RUN` khi chưa có lần chạy; `reconcile` không gọi bất kỳ phương thức ghi nào của bản giả; Exact Match đổi không làm đổi Verdict; tệp báo cáo có đủ khóa và hai lần ghi cho nội dung giống hệt; ghi vào `data/raw/` bị từ chối.
    - Chạy `pytest tests/unit/test_handoff_service.py tests/unit/test_integration_report_writer.py -q`.
    - _Requirements: 5.1, 5.5, 5.6, 5.7, 5.8, 5.10, 5.11, 7.5_

- [ ] 5. Lắp ghép và giao diện hợp nhất
  - [ ] 5.1 Thêm `build_integration_services` vào `src/bootstrap.py`
    - Dựng `IntegrationServices` từ `build_b04_services`, `build_c02_services` và `HandoffService` cùng `IntegrationReportWriter`.
    - Viết `tests/unit/test_bootstrap_integration.py` (DSN giả bằng `monkeypatch`, không kết nối thật): đối tượng dựng đủ ba phần.
    - Chạy `pytest tests/unit/test_bootstrap_integration.py -q`.
    - _Requirements: 4.10, 7.1_
  - [ ] 5.2 Thêm panel Preflight vào `src/presentation/ui/page_c02_etl.py` (sửa spec 02)
    - `render_etl_page(services, handoff=None)`: nếu có `handoff`, hiển thị cảnh báo theo `problems` và vô hiệu nút Chạy khi Invoice_CSV thiếu mà nguồn `ocr_source` được chọn. Bảng `rejects` gồm `source`, `row_no`, `reason`, `raw`, có bộ lọc theo `reason`.
    - Viết `tests/unit/test_page_c02_etl_handoff.py` bằng `AppTest` với `IntegrationServices` giả: cảnh báo hiển thị cho từng mã vấn đề, nút Chạy bị vô hiệu khi `CSV_MISSING`, bộ lọc `reason` chỉ giữ dòng đúng lý do. Các bài của `test_page_c02_etl.py` vẫn pass.
    - Chạy `pytest tests/unit/test_page_c02_etl_handoff.py tests/unit/test_page_c02_etl.py -q`.
    - _Requirements: 4.3, 4.4, 4.5_
  - [ ] 5.3 Cài đặt `src/presentation/ui/page_reconciliation.py`
    - `render_reconciliation_page(handoff)`: chọn tập `dev` hoặc `test`, hiển thị Verdict (`st.success`, `st.error`, `st.info` cho `NO_RUN`), Exact Match tách `clear` và `hard` cùng giới hạn, cân bằng dòng theo công thức, Handoff_Check, nút Ghi báo cáo.
    - Viết `tests/unit/test_page_reconciliation.py` bằng `AppTest` với `HandoffService` giả: `PASS` hiển thị thành công, mất cân bằng hiển thị lỗi và không có chữ `PASS`, `NO_RUN` hiển thị thông tin, nút Ghi báo cáo gọi `write_report`, use case ném lỗi thì `st.error` và trang vẫn dựng.
    - Chạy `pytest tests/unit/test_page_reconciliation.py -q`.
    - _Requirements: 4.6, 4.7, 4.8, 4.9, 4.11_
  - [ ] 5.4 Cài đặt `src/presentation/ui/app.py`
    - `get_services` (lấy từ `st.session_state["services"]`, nếu chưa có thì dựng bằng `bootstrap`; lỗi kết nối hiển thị `st.error` kèm hướng dẫn `docker compose up` rồi `st.stop()`), `main` với 3 tab đúng thứ tự `B04 Review`, `C02 ETL & Rejects`, `Báo cáo đối soát`; đầu tệp thêm thư mục gốc dự án vào `sys.path`.
    - Viết `tests/unit/test_app.py` bằng `AppTest.from_file` với `IntegrationServices` giả đặt trước trong `session_state`: đúng ba tab theo thứ tự, mỗi tab dựng không lỗi, lỗi dựng dịch vụ hiển thị thông báo thay vì ngoại lệ.
    - Mở rộng `tests/unit/test_architecture.py`: `app.py` và `page_reconciliation.py` không import `psycopg` hay `src.infrastructure`; `domain/integration` không import thư viện cấm và không gọi I/O; `application/integration` không chứa câu SQL và không import `streamlit`.
    - Chạy `pytest tests/unit/test_app.py tests/unit/test_architecture.py -q`.
    - _Requirements: 4.1, 4.2, 4.3, 4.6, 4.9, 4.10, 7.1, 7.2, 7.3, 7.4_

- [ ] 6. Checkpoint: giao diện và đối soát
  - Chạy `pytest tests/unit tests/integration -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

- [ ] 7. Kiểm thử đầu cuối
  - [ ] 7.1 Tạo fixture cho E2E trong `tests/e2e/conftest.py` và `tests/fakes/fake_ocr.py`
    - `pg_dsn` (skip nếu thiếu `C02_TEST_DSN` và `B04_TEST_DSN`), `clean_db` (`DROP SCHEMA IF EXISTS ... CASCADE` cho 3 schema rồi `apply_schema`), `workspace` (thư mục tạm với hợp đồng thật, 6 ảnh và nhãn sinh bằng `scripts/generate_sample_data.py`, `products.csv` có `OCR_INVOICE`, một ảnh trắng không nhãn, `snapshot_raw()` lưu mã băm), `ocr_engine` (tham số `fake` và `tesseract`; `tesseract` skip khi `TesseractClient.is_available()` sai), `services` (dựng bằng `bootstrap` trỏ vào `workspace`), `FakeOcrEngine`, `review_like_a_human`, `table_snapshot`.
    - Viết `tests/e2e/test_e2e_fixtures.py`: fixture dựng được, `clean_db` cho đủ 3 schema và bảng trống, `FakeOcrEngine` trả văn bản đúng nhãn và chuỗi rỗng cho ảnh trắng, `snapshot_raw` ổn định. Bỏ qua khi thiếu DSN.
    - Chạy `pytest tests/e2e/test_e2e_fixtures.py -q`.
    - _Requirements: 6.2, 6.10, 6.11_
  - [ ] 7.2 Viết `tests/e2e/test_ocr_to_etl_flow.py`: luồng chính
    - `test_e2e_image_to_clean_postgres`: ingest ảnh, trích xuất, `review_like_a_human`, xuất CSV, chạy ETL nguồn `ocr_source`; khẳng định `clean_transactions` có đúng một dòng `SRC_OCR` cho mỗi hóa đơn trong CSV với `txn_id`, `date`, `unit_vnd` khớp mô hình tham chiếu từ nhãn; `run_log` `SUCCESS` cân bằng; không có `rejects` từ nguồn OCR.
    - `test_e2e_incomplete_invoice_excluded`: ảnh trắng không có trong CSV và không có trong `clean_transactions`.
    - Chạy `pytest tests/e2e/test_ocr_to_etl_flow.py -q`.
    - _Requirements: 6.1, 6.3, 6.4, 6.5_
  - [ ] 7.3 Thêm kiểm thử chạy lại không nhân đôi
    - `test_e2e_rerun_is_idempotent`: xuất CSV lần hai giống byte, `Run_ID` giống, `table_snapshot` của `staging_transactions`, `rejects`, `clean_transactions`, `run_log` giống lần đầu.
    - Chạy `pytest tests/e2e/test_ocr_to_etl_flow.py -q`.
    - _Requirements: 6.6_
  - [ ] 7.4 Thêm kiểm thử xung đột sau hiệu chỉnh lại
    - `test_e2e_changed_correction_after_load_reports_conflict`: sau lần ETL đầu, hiệu chỉnh lại `total_vnd` của một hóa đơn, xuất lại CSV, chạy ETL: có đúng một dòng `rejects` `CONFLICT_KEY` cho hóa đơn đó, dòng `clean_transactions` cũ giữ nguyên, `run_log` mới cân bằng.
    - Chạy `pytest tests/e2e/test_ocr_to_etl_flow.py -q`.
    - _Requirements: 6.7_
  - [ ] 7.5 Thêm kiểm thử đối soát, vùng raw và nhiều nguồn
    - `test_e2e_reconciliation_pass` (Verdict `PASS`, Handoff_State `MATCH`, ghi báo cáo vào `data/reports/` và đọc lại đúng khóa); `test_e2e_raw_zone_untouched` (mã băm dưới `data/raw/` bằng `snapshot_raw()`); `test_e2e_full_run_with_branch_sources_balanced` (sinh dữ liệu chi nhánh bằng `scripts/generate_c02_sample_data.py`, chạy cả ba nguồn, `run_log` cân bằng).
    - Chạy `pytest tests/e2e/test_ocr_to_etl_flow.py -q`.
    - _Requirements: 6.5, 6.8, 6.9, 5.10_

- [ ] 8. Tài liệu hướng dẫn và bàn giao
  - Viết `README.md` hướng dẫn: tạo `.env` từ `.env.example`, `docker compose up -d`, áp dụng schema (`python scripts/apply_schema.py`), sinh dữ liệu mẫu (`scripts/generate_sample_data.py`, `scripts/generate_c02_sample_data.py`), chạy B04 (`run_b04_batch`), chạy ETL (`run_c02_pipeline`), mở ứng dụng (`streamlit run src/presentation/ui/app.py`) và chạy `pytest`. Chỉ dùng dữ liệu giả lập trong ví dụ.
  - Cập nhật `.ai-context.md`: đã làm gì, trạng thái từng task của spec `03-integration-and-report`, việc tiếp theo.
  - Chạy `pytest -q`.
  - _Requirements: 7.5, 7.6, 7.7, 7.8, 7.9_

- [ ] 9. Checkpoint cuối
  - Chạy `pytest -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

## Notes

- Task có hậu tố `*` là tùy chọn; bỏ qua được để ra MVP nhanh hơn.
- Test cần PostgreSQL dùng `skipif` (biến `C02_TEST_DSN` hoặc `B04_TEST_DSN`); biến thể E2E dùng Tesseract thật tự bỏ qua nếu thiếu Tesseract.
- Mỗi property test gắn đúng một Property trong `design.md` và dùng `hypothesis` với ít nhất 100 ví dụ.
- Kiểm tra `docker compose up` thật (khởi tạo tự động `schema.sql` và cơ sở dữ liệu `ocr_etl_test`) là kiểm tra thủ công, cần Docker; các bài tự động chỉ kiểm tra nội dung `docker-compose.yml` và áp dụng schema qua `apply_schema`.
- Cuối mỗi phiên làm việc, cập nhật `.ai-context.md` theo `AGENTS.md`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "2.2", "4.1", "4.4"] },
    { "id": 1, "tasks": ["1.2", "2.3", "4.2", "4.3", "4.5"] },
    { "id": 2, "tasks": ["3", "4.6"] },
    { "id": 3, "tasks": ["5.1"] },
    { "id": 4, "tasks": ["5.2", "5.3"] },
    { "id": 5, "tasks": ["5.4"] },
    { "id": 6, "tasks": ["6"] },
    { "id": 7, "tasks": ["7.1"] },
    { "id": 8, "tasks": ["7.2"] },
    { "id": 9, "tasks": ["7.3", "7.4", "7.5"] },
    { "id": 10, "tasks": ["8"] },
    { "id": 11, "tasks": ["9"] }
  ]
}
```
