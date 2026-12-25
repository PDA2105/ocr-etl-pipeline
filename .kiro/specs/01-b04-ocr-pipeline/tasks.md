# Implementation Plan: B04 OCR Pipeline

## Overview

Mỗi task nhỏ, có thể giao riêng cho một agent code. Cuối mỗi task phải chạy `pytest` theo lệnh ghi trong task và toàn bộ test hiện có phải pass trước khi sang task kế tiếp. Ngôn ngữ: Python 3.11+. Tuân thủ `AGENTS.md`: không ghi vào `data/raw/`, không dùng SQLite, domain không import thư viện cấm. Các task test có hậu tố `*` là tùy chọn, nhưng nên làm vì chúng kiểm chứng property của thiết kế.

## Tasks

- [ ] 1. Khung dự án
  - [ ] 1.1 Tạo khung thư mục, cấu hình công cụ và `configs/settings.yaml`
    - Tạo các gói có `__init__.py` theo mục "Cấu trúc thư mục triển khai" của `design.md`, gồm `tests/unit`, `tests/integration`, `tests/e2e` và `tests/fakes`.
    - Tạo `requirements.txt` (`opencv-python-headless`, `Pillow`, `pytesseract`, `psycopg[binary]`, `PyYAML`, `streamlit`, `pytest`, `hypothesis`) và `pytest.ini` (`pythonpath = .`, marker `integration`, `e2e`).
    - Tạo `configs/settings.yaml` với đường dẫn dữ liệu, ngưỡng kích thước ảnh, tham số Tesseract, `preprocess`, `field_labels`. DSN lấy từ biến môi trường `B04_DSN`, không ghi vào YAML.
    - Thêm `tests/unit/test_smoke_imports.py` kiểm tra import được các gói rỗng.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 9.1, 10.3, 11.7, 12.4_
  - [ ] 1.2 Tạo `src/domain/b04_ocr/models.py`
    - Cài đặt các ngoại lệ (`InvalidImageError`, `RawDataProtectedError`, `OcrEngineError`, `FieldValidationError`), hằng `FIELD_NAMES` và các dataclass bất biến theo `design.md`.
    - Viết `tests/unit/test_models.py` kiểm tra tính bất biến (`frozen`) và `FIELD_NAMES` đủ 4 trường.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 4.2, 6.2, 9.2_

- [ ] 2. Quy tắc nghiệp vụ trong domain
  - [ ] 2.1 Cài đặt hàm chuẩn hóa trong `src/domain/b04_ocr/rules.py`
    - `normalize_text`, `normalize_amount`, `parse_date`, `to_iso`. Chỉ dùng `re`, `datetime`, `dataclasses`.
    - Viết `tests/unit/test_rules_normalize.py` gồm TC07: `'Tổng tiền: 1.250.000'` cho `1250000` (ở mức `normalize_amount('1.250.000')`).
    - Chạy `pytest tests/unit/test_rules_normalize.py -q`.
    - _Requirements: 4.1, 5.1_
  - [ ] 2.2 Cài đặt bộ kiểm tra trường và `build_extracted_field`
    - `validate_invoice_no`, `validate_date`, `validate_vendor`, `validate_total`, `validate_field`, `build_extracted_field`.
    - Viết `tests/unit/test_rules_validation.py` gồm TC09 (`12/01/2027` hợp lệ, chuẩn hóa `2027-01-12`), TC10 (`31/02/2027` cần kiểm tra), TC08 ở mức domain (rỗng thì `needs_review = True`), số âm và chuỗi rỗng.
    - Chạy `pytest tests/unit/test_rules_validation.py -q`.
    - _Requirements: 4.3, 5.1, 5.2, 5.3, 5.4, 5.5, 5.6_
  - [ ]* 2.3 Property test cho chuẩn hóa tiền
    - **Property 1: Chuẩn hóa tiền khứ hồi**
    - Tệp `tests/unit/test_prop_amount.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_amount.py -q`.
    - **Validates: Requirements 4.1**
  - [ ]* 2.4 Property test cho ngày
    - **Property 2: Phân tích ngày khứ hồi và tính hợp lệ theo lịch**
    - Tệp `tests/unit/test_prop_date.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_date.py -q`.
    - **Validates: Requirements 5.1, 5.2**
  - [ ]* 2.5 Property test cho bất biến kiểm tra trường
    - **Property 3: Bất biến kiểm tra trường**
    - Tệp `tests/unit/test_prop_field_validation.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_field_validation.py -q`.
    - **Validates: Requirements 4.3, 5.3, 5.4, 5.5, 5.6**
  - [ ] 2.6 Cài đặt `resolve_effective_fields`, `is_complete`, `missing_or_invalid`
    - Viết `tests/unit/test_rules_effective.py` với các ca: không hiệu chỉnh, một hiệu chỉnh, nhiều hiệu chỉnh cùng trường, chứng từ thiếu `date` (TC14 ở mức domain).
    - Chạy `pytest tests/unit/test_rules_effective.py -q`.
    - _Requirements: 6.5, 7.2_
  - [ ]* 2.7 Property test cho giá trị hiệu lực
    - **Property 6: Giá trị hiệu lực lấy hiệu chỉnh mới nhất**
    - Tệp `tests/unit/test_prop_effective.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_effective.py -q`.
    - **Validates: Requirements 6.5**
  - [ ] 2.8 Cài đặt chấm điểm Exact Match
    - `fields_equal`, `score_document`, `aggregate_scores`, `overall_score`, `evaluation_limitations`.
    - Viết `tests/unit/test_rules_scoring.py` gồm TC15 (3/4 trường đúng cho `0.75`) và TC16 (không có ảnh `hard` thì có giới hạn `NO_HARD_SAMPLES`, nhóm `hard` là `None`), cùng ca dưới 15 ảnh (`TEST_SET_TOO_SMALL`).
    - Chạy `pytest tests/unit/test_rules_scoring.py -q`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4_
  - [ ]* 2.9 Property test cho điểm Exact Match
    - **Property 9: Exact Match bằng số trường đúng chia 4**
    - Tệp `tests/unit/test_prop_score.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_score.py -q`.
    - **Validates: Requirements 8.1**
  - [ ]* 2.10 Property test cho gộp điểm theo nhóm
    - **Property 10: Gộp điểm theo nhóm chất lượng**
    - Tệp `tests/unit/test_prop_aggregate.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_aggregate.py -q`.
    - **Validates: Requirements 8.2**

- [ ] 3. Checkpoint: domain hoàn chỉnh
  - Chạy `pytest tests/unit -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

- [ ] 4. Kiểm tra kiến trúc và bảo vệ dữ liệu gốc
  - [ ] 4.1 Tạo `tests/unit/test_architecture.py`
    - Dùng `ast` quét `src/`: `domain/b04_ocr` không import `cv2, PIL, pytesseract, pandas, psycopg, sqlalchemy, streamlit` và không gọi `open`, `Path.read_*`, `Path.write_*`; `application/b04_ocr` không import `streamlit`, `psycopg`, `cv2` và không chứa chuỗi SQL (`SELECT `, `INSERT `, `UPDATE `, `DELETE `); `presentation` chỉ import `src.application`, `src.domain.b04_ocr.models` và `src.bootstrap`; không đâu import `sqlite3`.
    - Chạy `pytest tests/unit/test_architecture.py -q`.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 11.7_
  - [ ] 4.2 Cài đặt `src/infrastructure/storage/path_guard.py`
    - `PathGuard.is_protected` và `ensure_writable` (dùng `Path.resolve()`, so sánh không phân biệt hoa/thường).
    - Viết `tests/unit/test_path_guard.py` với ca ghi vào `data/raw/b04_images/x.png`, `data/raw/c02_sources/`, đường dẫn có `..`, và đường dẫn hợp lệ dưới `data/processed/`.
    - Chạy `pytest tests/unit/test_path_guard.py -q`.
    - _Requirements: 10.1, 10.2, 10.3_
  - [ ]* 4.3 Property test cho Path_Guard
    - **Property 11: Path_Guard chặn mọi đường dẫn trong Raw_Zone**
    - Tệp `tests/unit/test_prop_path_guard.py`, dùng `tmp_path` làm gốc, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_path_guard.py -q`.
    - **Validates: Requirements 10.1, 10.2**

- [ ] 5. Tiếp nhận và tiền xử lý ảnh
  - [ ] 5.1 Cài đặt `ImagePreprocessor.inspect` trong `src/infrastructure/ocr/image_preprocessor.py`
    - Gồm `PreprocessConfig`. Kiểm tra đuôi tệp, giải mã bằng `cv2.imdecode`, ngưỡng kích thước; lỗi thì ném `InvalidImageError`.
    - Viết `tests/integration/test_ingest.py` (sinh ảnh bằng Pillow trong `tmp_path`): TC01 (PNG hợp lệ trả `ImageInfo`), TC02 (tệp hỏng), đuôi `.gif`, ảnh quá nhỏ.
    - Chạy `pytest tests/integration/test_ingest.py -q`.
    - _Requirements: 1.1, 1.2, 1.3, 1.4_
  - [ ] 5.2 Cài đặt `ImagePreprocessor.preprocess` và các hàm ảnh
    - `to_grayscale`, `binarize`, `estimate_skew_degrees`, `rotate`. Ghi `<doc_id>.png` và `<doc_id>.preprocess.json` qua `PathGuard`. Đọc ảnh gốc chỉ đọc.
    - Viết `tests/integration/test_preprocess.py`: TC03 (ảnh nghiêng 3 độ tạo ra ảnh mở được), TC04 (mã SHA-256, kích thước và `mtime` của ảnh gốc không đổi), đích nằm trong `data/raw/` bị từ chối.
    - Chạy `pytest tests/integration/test_preprocess.py -q`.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 10.1, 10.3_

- [ ] 6. OCR cục bộ
  - [ ] 6.1 Cài đặt `src/infrastructure/ocr/tesseract_client.py`
    - `TesseractClient.is_available` và `image_to_text`; thiếu Tesseract hoặc ngôn ngữ thì ném `OcrEngineError`.
    - Viết `tests/integration/test_tesseract.py` có `skipif` khi không có Tesseract: TC05 (ảnh sinh bằng Pillow chứa `INV-001` cho văn bản chứa `INV-001`), TC06 (ảnh trắng cho văn bản rỗng sau `strip`). Thêm test `OcrEngineError` khi `tesseract_cmd` sai (không cần Tesseract).
    - Chạy `pytest tests/integration/test_tesseract.py -q`.
    - _Requirements: 3.1, 3.3, 3.4, 3.5_

- [ ] 7. Tách trường bằng Regex
  - [ ] 7.1 Cài đặt `src/infrastructure/ocr/regex_parser.py`
    - `RegexFieldParser.parse_fields`, `DEFAULT_FIELD_LABELS`, `build_pattern`. Luôn trả đủ 4 khóa, không suy đoán.
    - Viết `tests/unit/test_regex_parser.py`: TC07 (`Tổng tiền: 1.250.000` cho chuỗi thô và chuẩn hóa `1250000`), TC08 (thiếu dòng tổng tiền cho `None`), nhãn không dấu, văn bản rỗng cho 4 trường `None` (TC06 ở mức parser).
    - Chạy `pytest tests/unit/test_regex_parser.py -q`.
    - _Requirements: 3.3, 4.1, 4.2, 4.3, 4.4_
  - [ ]* 7.2 Property test cho parser khứ hồi
    - **Property 4: Parser khứ hồi trên văn bản có nhiễu**
    - Tệp `tests/unit/test_prop_parser_roundtrip.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_parser_roundtrip.py -q`.
    - **Validates: Requirements 4.2**
  - [ ]* 7.3 Property test cho trường vắng mặt
    - **Property 5: Trường vắng mặt không bao giờ được điền**
    - Tệp `tests/unit/test_prop_parser_missing.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_parser_missing.py -q`.
    - **Validates: Requirements 4.3, 4.4**

- [ ] 8. Tệp đầu ra
  - [ ] 8.1 Cài đặt `src/infrastructure/ocr/file_io.py`
    - `write_ocr_text`, `write_invoices_csv` (ghi qua tệp tạm rồi đổi tên), `read_invoices_csv`, `read_labels_csv`, `write_report`. Mọi thao tác ghi đi qua `PathGuard`.
    - Viết `tests/unit/test_file_io.py`: TC13 (một chứng từ đủ cho đúng 1 dòng dữ liệu cộng header, UTF-8), ghi vào `data/raw/` bị từ chối, đọc nhãn mẫu từ CSV giả lập.
    - Chạy `pytest tests/unit/test_file_io.py -q`.
    - _Requirements: 3.2, 7.1, 7.3, 8.7, 10.1, 10.3_
  - [ ]* 8.2 Property test cho CSV khứ hồi
    - **Property 8: Ghi và đọc CSV khứ hồi**
    - Tệp `tests/unit/test_prop_csv_roundtrip.py`, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_csv_roundtrip.py -q`.
    - **Validates: Requirements 7.1, 7.3**

- [ ] 9. Cấu hình
  - [ ] 9.1 Cài đặt `src/infrastructure/config/settings_loader.py`
    - `B04Settings` và `load_settings`; DSN từ biến môi trường `B04_DSN`, thiếu thì báo lỗi rõ ràng.
    - Viết `tests/unit/test_settings_loader.py` (dùng YAML trong `tmp_path` và `monkeypatch`).
    - Chạy `pytest tests/unit/test_settings_loader.py -q`.
    - _Requirements: 1.4, 3.4, 10.3, 10.4_
  - [ ] 9.2 Cài đặt `scripts/generate_sample_data.py`
    - `build_specs`, `render_invoice`, `write_dataset`, `main` theo `design.md`. Mọi ảnh phải in `WATERMARK_TEXT` (`MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN`). Tạo tệp ở chế độ tạo mới, tệp đã có thì báo lỗi, không ghi đè.
    - Viết `tests/unit/test_generate_sample_data.py` (ghi vào `tmp_path`): đủ 40 ảnh, 2 mẫu, `test` có ít nhất 15 ảnh gồm `clear` và `hard`, chạy lần hai báo lỗi và tệp cũ giữ nguyên mã băm, ảnh chứa watermark (kiểm tra bằng Tesseract nếu có, ngược lại kiểm tra `render_invoice` gọi vẽ đúng chuỗi).
    - Chạy `pytest tests/unit/test_generate_sample_data.py -q`.
    - _Requirements: 12.4, 12.5, 12.6, 12.7_

- [ ] 10. Checkpoint: hạ tầng không cần cơ sở dữ liệu
  - Chạy `pytest tests/unit tests/integration -q -m "not e2e"`. Đảm bảo mọi test pass (test cần Tesseract được `skip` nếu thiếu), hỏi người dùng nếu có thắc mắc.

- [ ] 11. Lưu trữ PostgreSQL
  - [ ] 11.1 Tạo `schema.sql` và `postgres_db.py` trong `src/infrastructure/persistence/`
    - `schema.sql` chỉ chứa schema `b04_ocr` (4 bảng, `IF NOT EXISTS`, `UNIQUE (doc_id, field)` cho `extraction`). `PostgresDb.transaction` và `apply_schema`.
    - Tạo `docker-compose.yml` khởi động PostgreSQL cho kiểm thử (nếu chưa có).
    - Viết `tests/integration/test_schema.py` (`skipif` thiếu `B04_TEST_DSN`): áp dụng schema hai lần không lỗi, các ràng buộc `CHECK` từ chối `split_set` sai và `total_vnd` âm, `ROLLBACK` khi lỗi giữa giao dịch.
    - Chạy `pytest tests/integration/test_schema.py -q`.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.7_
  - [ ] 11.2 Cài đặt `src/infrastructure/persistence/ocr_repository.py`
    - Các phương thức theo `design.md`; truy vấn tham số hóa; `replace_extraction` chạy `DELETE` rồi `INSERT` trong một giao dịch.
    - Viết `tests/integration/test_ocr_repository.py` (`skipif` thiếu DSN): TC11 (`before_val` và `after_val` được lưu đủ), TC12 (giá trị `-1` không tạo dòng nào do tầng ứng dụng chặn, repository giữ nguyên), thay thế `extraction` hai lần không tạo dòng trùng, hiệu chỉnh không làm đổi dòng `extraction`.
    - Chạy `pytest tests/integration/test_ocr_repository.py -q`.
    - _Requirements: 4.5, 6.2, 6.6, 11.1, 11.4, 11.5, 11.6_

- [ ] 12. Use case ở tầng application
  - [ ] 12.1 Tạo `ports.py`, `services.py` và các bản giả trong bộ nhớ
    - `src/application/b04_ocr/ports.py` (Protocol), `services.py` (`B04Services`).
    - `tests/fakes/memory_repository.py` cài đặt `OcrRepositoryPort` trong bộ nhớ; `tests/fakes/fake_ocr.py`, `fake_files.py` cho các cổng còn lại.
    - Chạy `pytest tests/unit -q`.
    - _Requirements: 9.1, 9.3_
  - [ ] 12.2 Cài đặt `ExtractInvoice.ingest` trong `src/application/b04_ocr/extract_invoice.py`
    - Gọi `inspect` trước; lỗi thì không gọi repository.
    - Viết `tests/unit/test_extract_invoice_ingest.py` với `ImagePreprocessor` thật và repository giả: TC01, TC02 (không có bản ghi), lưu đủ `template_id`, `split_set`, `quality_type`.
    - Chạy `pytest tests/unit/test_extract_invoice_ingest.py -q`.
    - _Requirements: 1.1, 1.2, 1.5_
  - [ ] 12.3 Cài đặt `ExtractInvoice.run`
    - Trình tự: tiền xử lý, OCR, lưu văn bản thô, parse, `build_extracted_field` cho 4 trường, `replace_extraction`.
    - Viết `tests/unit/test_extract_invoice.py` với OCR giả: TC07 (end-to-end ở mức use case), TC08 (thiếu tổng tiền cho `needs_review = True`, không tự điền), TC06 (văn bản rỗng cho 4 trường rỗng), chạy lại không tạo dòng trùng, đủ 4 dòng được lưu.
    - Chạy `pytest tests/unit/test_extract_invoice.py -q`.
    - _Requirements: 3.2, 3.3, 4.1, 4.3, 4.4, 4.5, 11.6_
  - [ ] 12.4 Cài đặt `ReviewInvoice.get_review_item`, `list_pending`, `apply_correction`
    - Sai quy tắc thì ném `FieldValidationError` và không ghi.
    - Viết `tests/unit/test_review_invoice.py`: TC11 (sửa `vendor` lưu đủ `before_val`/`after_val`), TC12 (`total_vnd = -1` bị từ chối, không có dòng mới, giá trị hiệu lực không đổi), ngày không hợp lệ bị từ chối kèm lý do, `needs_review` của trường đã sửa là `False`, `extraction` không đổi.
    - Chạy `pytest tests/unit/test_review_invoice.py -q`.
    - _Requirements: 6.2, 6.3, 6.4, 6.5, 6.6_
  - [ ] 12.5 Cài đặt `ReviewInvoice.export_csv`
    - Chỉ xuất chứng từ đủ (`is_complete`), trả `ExportResult` có `skipped`.
    - Viết `tests/unit/test_export_csv.py`: TC13 (đúng 1 dòng), TC14 (thiếu ngày thì không xuất và có trong `skipped`), chạy hai lần cho tệp giống hệt.
    - Chạy `pytest tests/unit/test_export_csv.py -q`.
    - _Requirements: 7.1, 7.2, 7.3, 7.4_
  - [ ]* 12.6 Property test cho xuất CSV
    - **Property 7: Xuất CSV chỉ gồm chứng từ đủ và là phép lũy đẳng**
    - Tệp `tests/unit/test_prop_export.py` dùng repository giả, `max_examples=100`.
    - Chạy `pytest tests/unit/test_prop_export.py -q`.
    - **Validates: Requirements 7.1, 7.2, 7.4**
  - [ ] 12.7 Cài đặt `EvaluateOcr.load_labels` và `EvaluateOcr.run`
    - So sánh nhãn với `extraction` gốc (không dùng hiệu chỉnh), tách nhóm `clear` và `hard`, ghi báo cáo vào `data/reports/`.
    - Viết `tests/unit/test_evaluate_ocr.py`: TC15 (3/4 trường đúng cho `75%`), TC16 (tập không có ảnh `hard` thì có `NO_HARD_SAMPLES`), dưới 15 ảnh có `TEST_SET_TOO_SMALL`, ảnh không nhãn vào `skipped_unlabeled`, hiệu chỉnh không làm đổi điểm.
    - Chạy `pytest tests/unit/test_evaluate_ocr.py -q`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7_

- [ ] 13. Checkpoint: tầng application hoàn chỉnh
  - Chạy `pytest tests/unit tests/integration -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

- [ ] 14. Lắp ghép và giao diện
  - [ ] 14.1 Tạo `src/bootstrap.py`
    - `build_b04_services(settings)` nối `ImagePreprocessor`, `TesseractClient`, `RegexFieldParser`, `FileIO`, `OcrRepository` vào `ExtractInvoice`, `ReviewInvoice`, `EvaluateOcr`.
    - Viết `tests/unit/test_bootstrap.py` kiểm tra đối tượng được dựng đủ (dùng DSN giả với `monkeypatch`, không kết nối thật).
    - Chạy `pytest tests/unit/test_bootstrap.py -q`.
    - _Requirements: 9.1, 9.5_
  - [ ] 14.2 Cài đặt `src/presentation/cli/run_b04_batch.py`
    - Tham số `--config`, `--split`, `--import-labels`, `--evaluate`, `--export`. Mã thoát 0, 1 hoặc 2 theo `design.md`. Ảnh lỗi không dừng cả lô.
    - Viết `tests/unit/test_cli_run_b04_batch.py` với `B04Services` giả: thư mục có 1 ảnh hỏng và 2 ảnh tốt cho mã thoát `1`, ghi nhận 2 ảnh thành công.
    - Chạy `pytest tests/unit/test_cli_run_b04_batch.py -q`.
    - _Requirements: 1.2, 9.5, 10.4_
  - [ ] 14.3 Cài đặt `src/presentation/ui/page_b04_review.py`
    - `render_review_page(services)`: ảnh gốc, 4 ô nhập, cờ `needs_review`, nút Lưu và Xuất CSV; hiển thị `FieldValidationError` bằng `st.error`. Không chứa logic làm sạch hay truy vấn DB.
    - Viết `tests/unit/test_page_b04_review.py` dùng `streamlit.testing.v1.AppTest` với `B04Services` giả: hiển thị đủ 4 trường, sửa `total_vnd` thành `-1` cho thông báo lỗi.
    - Chạy `pytest tests/unit/test_page_b04_review.py tests/unit/test_architecture.py -q`.
    - _Requirements: 6.1, 6.3, 9.5_

- [ ] 15. Kiểm thử đầu cuối và bàn giao
  - [ ] 15.1 Viết `tests/e2e/test_b04_end_to_end.py`
    - Trên 3 ảnh giả lập sinh bằng Pillow: ingest, extract, hiệu chỉnh một trường, xuất CSV, đánh giá. `skipif` thiếu Tesseract hoặc `B04_TEST_DSN`. Khẳng định thư mục `data/raw/` không đổi (so sánh danh sách tệp và mã băm trước và sau).
    - Chạy `pytest tests/e2e -q`.
    - _Requirements: 1.1, 3.1, 6.2, 7.1, 8.1, 10.1, 12.1_
  - [ ] 15.2 Kiểm tra độ phủ TC và cập nhật `.ai-context.md`
    - Thêm `tests/unit/test_tc_coverage.py` thu thập tên test bằng `pytest --collect-only` hoặc `ast` và khẳng định mỗi TC01 đến TC16 xuất hiện trong ít nhất một tên hàm test.
    - Tạo hoặc cập nhật `.ai-context.md`: đã làm gì, trạng thái từng task, việc tiếp theo.
    - Chạy `pytest -q`.
    - _Requirements: 12.1, 12.2, 12.3_

- [ ] 16. Checkpoint cuối
  - Chạy `pytest -q`. Đảm bảo mọi test pass, hỏi người dùng nếu có thắc mắc.

## Notes

- Task có hậu tố `*` là tùy chọn; bỏ qua được để ra MVP nhanh hơn.
- Test cần Tesseract hoặc PostgreSQL dùng `skipif` (biến `B04_TEST_DSN`), nên `pytest` vẫn pass khi máy thiếu hai thành phần này.
- Mỗi property test gắn đúng một Property trong `design.md` và dùng `hypothesis` với ít nhất 100 ví dụ.
- Cuối mỗi phiên làm việc, cập nhật `.ai-context.md` theo `AGENTS.md`.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "4.1"] },
    { "id": 2, "tasks": ["2.1", "4.2", "5.1", "6.1", "7.1"] },
    { "id": 3, "tasks": ["2.2", "2.3", "4.3", "5.2", "7.3", "8.1"] },
    { "id": 4, "tasks": ["2.4", "2.5", "2.6", "2.8", "7.2", "8.2", "9.1"] },
    { "id": 5, "tasks": ["2.7", "2.9", "2.10", "9.2"] },
    { "id": 6, "tasks": ["3"] },
    { "id": 7, "tasks": ["10"] },
    { "id": 8, "tasks": ["11.1", "12.1"] },
    { "id": 9, "tasks": ["11.2", "12.2", "12.4", "12.7"] },
    { "id": 10, "tasks": ["12.3", "12.5"] },
    { "id": 11, "tasks": ["12.6"] },
    { "id": 12, "tasks": ["13"] },
    { "id": 13, "tasks": ["14.1"] },
    { "id": 14, "tasks": ["14.2", "14.3"] },
    { "id": 15, "tasks": ["15.1"] },
    { "id": 16, "tasks": ["15.2"] },
    { "id": 17, "tasks": ["16"] }
  ]
}
```
