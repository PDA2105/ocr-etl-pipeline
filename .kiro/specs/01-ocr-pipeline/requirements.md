# Requirements Document — 01: OCR Pipeline

## Introduction

Phân hệ **OCR Pipeline** trích xuất 4 trường (`invoice_no`, `date`, `vendor`, `total_vnd`) từ ảnh hóa đơn giả lập bằng Tesseract OCR chạy cục bộ. Kết quả được kiểm tra bằng quy tắc nghiệp vụ thuần Python, lưu vào PostgreSQL schema `ocr`, cung cấp **RESTful API (FastAPI)** để ứng dụng **Streamlit Client (`ui/`)** đối chiếu ảnh & hiệu chỉnh (*Human-in-the-loop* lưu vết `before`/`after`), đồng thời xuất ra `data/processed/ocr_invoices.csv` để làm đầu vào cho phân hệ ETL và đo độ chính xác *Exact Match* trên tập `test` (tách riêng ảnh `clear` và `hard`).

Giả định chuẩn:
- Ngày trên ảnh có dạng `dd/mm/yyyy` (hoặc phân tách bằng `-`, `.`); chuẩn hóa sang ISO `YYYY-MM-DD`.
- Tổng tiền trên ảnh dùng dấu `.`, `,` hoặc khoảng trắng làm dấu phân cách hàng nghìn.
- Tệp nhãn `data/raw/ocr_labels.csv` có các cột `doc_id, file_name, template_id, split_set, quality_type, invoice_no, date, vendor, total_vnd`.
- Ngưỡng tối thiểu của tập `test` là 15 ảnh.

## Glossary

- **OCR_System**: Toàn bộ phân hệ OCR (Backend 4 tầng + UI Client tương ứng).
- **Ingest_Service**: Thành phần tiếp nhận ảnh, kiểm tra định dạng, kích thước và khả năng giải mã.
- **Preprocessor**: Thành phần tiền xử lý ảnh (xám, nhị phân hóa, xoay nhẹ) bằng OpenCV.
- **OCR_Engine**: Thành phần gọi Tesseract OCR cục bộ để lấy văn bản thô từ ảnh.
- **Field_Parser**: Thành phần dùng Regex tách 4 trường từ văn bản thô.
- **Validator**: Tập quy tắc nghiệp vụ kiểm tra giá trị từng trường trong `src/domain/ocr/rules.py`.
- **Extract_Service**: Use case điều phối tiền xử lý, OCR, tách trường, kiểm tra và lưu kết quả.
- **Review_Service**: Use case xem kết quả, nhận hiệu chỉnh, lưu vết `before`/`after` và xuất CSV.
- **Evaluator**: Use case tính *Exact Match* so với nhãn chuẩn.
- **OCR_API**: FastAPI router tại `src/presentation/api/routers/ocr.py` (`/api/v1/ocr/...`).
- **OCR_UI**: Trang giao diện Streamlit độc lập tại `ui/pages/ocr_review.py` gọi `OCR_API` qua HTTP (`httpx`).
- **Batch_CLI**: Lệnh `src/presentation/cli/run_ocr_batch.py` chạy hàng loạt từ dòng lệnh.
- **Repository**: Thành phần đọc/ghi PostgreSQL schema `ocr` bằng `psycopg` v3.
- **Path_Guard**: Thành phần chặn mọi thao tác ghi vào vùng `data/raw/`.
- **Raw_Zone**: Thư mục `data/raw/`, gồm `data/raw/ocr_images/`, `data/raw/ocr_labels.csv` và `data/raw/etl_sources/`.
- **Needs_Review**: Cờ boolean của một trường; `TRUE` khi giá trị rỗng hoặc sai định dạng.
- **Effective_Value**: Giá trị hiện hành của một trường (`after_val` mới nhất nếu có hiệu chỉnh, ngược lại là `normalized` từ OCR).
- **Complete_Invoice**: Chứng từ có đủ 4 trường với Effective_Value hợp lệ.
- **Watermark_Text**: Dòng chữ `MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN`.

## Requirements

### Requirement 1: Tiếp nhận ảnh (US01)

1. WHEN một đường dẫn ảnh PNG hoặc JPG hợp lệ được gửi, THE Ingest_Service SHALL đọc ảnh, trả về chiều rộng, chiều cao và định dạng, rồi lưu một bản ghi vào `ocr.images` (`OCR_TC01`).
2. IF tệp không giải mã được thành ảnh, THEN THE Ingest_Service SHALL báo lỗi `InvalidImageError` và không tạo bản ghi nào trong `ocr.images` (`OCR_TC02`).
3. IF phần mở rộng của tệp không phải `png`, `jpg` hoặc `jpeg`, THEN THE Ingest_Service SHALL từ chối tệp với `InvalidImageError`.
4. IF chiều rộng hoặc chiều cao của ảnh nhỏ hơn ngưỡng tối thiểu trong `configs/settings.yaml`, THEN THE Ingest_Service SHALL từ chối ảnh và không tạo bản ghi.
5. WHEN ảnh được tiếp nhận, THE Ingest_Service SHALL lưu `doc_id`, `path`, `template_id`, `split_set` và `quality_type`.

### Requirement 2: Tiền xử lý ảnh (US02)

1. WHEN một ảnh được yêu cầu tiền xử lý, THE Preprocessor SHALL tạo ảnh xám nhị phân hóa và ghi vào `data/processed/ocr_preprocessed/` dưới dạng tệp PNG mở xem được (`OCR_TC03`).
2. WHERE xoay nhẹ được bật trong cấu hình, WHEN ảnh nghiêng trong giới hạn góc cấu hình, THE Preprocessor SHALL xoay ảnh về thẳng trước khi nhị phân hóa (`OCR_TC03`).
3. WHEN tiền xử lý hoàn tất, THE Preprocessor SHALL lưu cấu hình đã dùng thành `<doc_id>.preprocess.json` cạnh ảnh đã xử lý.
4. WHEN tiền xử lý hoàn tất, THE Preprocessor SHALL giữ nguyên nội dung nhị phân, kích thước và mã băm SHA-256 của ảnh gốc (`OCR_TC04`).

### Requirement 3: OCR cục bộ (US03)

1. WHEN một ảnh đã tiền xử lý được gửi, THE OCR_Engine SHALL chạy Tesseract cục bộ và trả về văn bản nhận dạng được (`OCR_TC05`).
2. WHEN OCR hoàn tất, THE Extract_Service SHALL lưu văn bản thô vào `data/processed/ocr_text/<doc_id>.txt` (UTF-8).
3. IF ảnh trắng không có chữ, THEN THE OCR_Engine SHALL trả về chuỗi rỗng và THE Field_Parser SHALL trả về cả 4 trường là `None` (`OCR_TC06`).
4. IF Tesseract không khả dụng trên máy, THEN THE OCR_Engine SHALL ném `OcrEngineError` nêu rõ nguyên nhân.
5. THE OCR_Engine SHALL xử lý cục bộ 100%, không gửi dữ liệu qua mạng ngoài.

### Requirement 4: Trích xuất 4 trường (US04)

1. WHEN văn bản thô chứa dòng nhãn tổng tiền dạng `Tổng tiền: 1.250.000`, THE Field_Parser và Validator SHALL cho giá trị chuẩn hóa `1250000` cho `total_vnd` (`OCR_TC07`).
2. WHEN văn bản thô được phân tích, THE Field_Parser SHALL trả về chuỗi thô của từng trường trong `invoice_no`, `date`, `vendor`, `total_vnd` nếu tìm thấy.
3. IF văn bản thô không chứa trường `total_vnd`, THEN THE Extract_Service SHALL để `raw = None`, `normalized = None` và đặt `needs_review = TRUE` (`OCR_TC08`).
4. THE Extract_Service SHALL NOT tự điền hoặc suy đoán giá trị cho trường không tìm thấy.
5. WHEN trích xuất hoàn tất, THE Repository SHALL lưu đúng 4 dòng vào `ocr.extraction` cho chứng từ đó.

### Requirement 5: Kiểm tra dữ liệu (US05)

1. WHEN trường `date` có giá trị `12/01/2027`, THE Validator SHALL chấp nhận và chuẩn hóa thành `2027-01-12` (`OCR_TC09`).
2. IF trường `date` không phải ngày có thật trên lịch (ví dụ `31/02/2027`), THEN THE Validator SHALL đặt `needs_review = TRUE` (`OCR_TC10`).
3. IF `total_vnd` là số âm hoặc không phải số nguyên, THEN THE Validator SHALL đặt `needs_review = TRUE`.
4. IF `invoice_no` hoặc `vendor` rỗng, THEN THE Validator SHALL đặt `needs_review = TRUE`.
5. WHEN một trường hợp lệ, THE Validator SHALL đặt `needs_review = FALSE`.

### Requirement 6: Xem ảnh và hiệu chỉnh qua REST API & UI Client (US06)

1. WHEN `OCR_UI` mở một chứng từ, `OCR_UI` SHALL tải ảnh qua `GET /api/v1/ocr/documents/{doc_id}/image` và thông tin trường qua `GET /api/v1/ocr/documents/{doc_id}` để hiển thị đối chiếu.
2. WHEN nhân viên gửi hiệu chỉnh hợp lệ qua `POST /api/v1/ocr/documents/{doc_id}/corrections`, THE Review_Service SHALL lưu một dòng vào `ocr.corrections` gồm `doc_id`, `field`, `before_val`, `after_val`, `edited_at` (`OCR_TC11`).
3. IF `total_vnd` được sửa thành `-1`, THEN THE Review_Service SHALL ném `FieldValidationError`, `OCR_API` trả HTTP `422`, giữ nguyên Effective_Value và không tạo dòng mới trong `ocr.corrections` (`OCR_TC12`).
4. WHEN một hiệu chỉnh hợp lệ được lưu, Effective_Value của trường đó cập nhật sang `after_val` với `needs_review = FALSE`, đồng thời giữ nguyên dòng OCR gốc trong `ocr.extraction`.

### Requirement 7: Xuất CSV UTF-8 (US07)

1. WHEN việc xuất được gọi (qua CLI hoặc `POST /api/v1/ocr/export`), THE Review_Service SHALL ghi mỗi Complete_Invoice thành một dòng trong `data/processed/ocr_invoices.csv` với cột `doc_id, invoice_no, date, vendor, total_vnd`, mã hóa UTF-8 (`OCR_TC13`).
2. IF chứng từ thiếu hoặc có trường chưa hợp lệ (ví dụ thiếu `date`), THEN THE Review_Service SHALL bỏ qua chứng từ đó và liệt kê trong `skipped` kèm danh sách trường lỗi (`OCR_TC14`).
3. WHEN chạy xuất lại trên cùng dữ liệu, tệp `ocr_invoices.csv` được sinh ra có nội dung byte giống hệt lần trước.

### Requirement 8: Đánh giá Exact Match (US08)

1. WHEN đánh giá trên tập ảnh có nhãn, THE Evaluator SHALL tính `exact_match` từng chứng từ bằng số trường khớp nhãn chia 4 (`OCR_TC15`).
2. THE Evaluator SHALL báo cáo `exact_match` và độ chính xác từng trường tách riêng nhóm `clear` và `hard`.
3. IF tập đánh giá không có ảnh `hard`, báo cáo SHALL ghi giới hạn `NO_HARD_SAMPLES` và nhóm `hard = None` (`OCR_TC16`).
4. IF tập `test` có ít hơn 15 ảnh, báo cáo SHALL ghi giới hạn `TEST_SET_TOO_SMALL`.
5. THE Evaluator SHALL so sánh nhãn chuẩn với `ocr.extraction` gốc (không dùng giá trị đã hiệu chỉnh) và xuất báo cáo vào `data/reports/`.

### Requirement 9: Kiến trúc Client–Server & Backend 4 tầng

1. Backend `src/` giữ hướng phụ thuộc `presentation/{api,cli} -> application -> domain <- infrastructure`.
2. `src/domain/ocr/` chỉ dùng thư viện chuẩn Python, không I/O.
3. `src/application/ocr/` giao tiếp qua `Protocol` (`ports.py`), không chứa SQL, không import `fastapi` hay `streamlit`.
4. `src/presentation/api/` dùng FastAPI, chỉ gọi `application/`; không gọi DB trực tiếp và không import `streamlit`.
5. `ui/` là ứng dụng Streamlit độc lập nằm ngoài `src/`, chỉ gọi `OCR_API` qua `httpx`, không import bất kỳ mô-đun `src.*` nào.

### Requirement 10: An toàn dữ liệu gốc, PostgreSQL & CI

1. `Path_Guard` từ chối mọi thao tác ghi vào `data/raw/` bằng `RawDataProtectedError`.
2. Dữ liệu lưu trên PostgreSQL schema `ocr` (`images`, `labels`, `extraction`, `corrections`) qua `psycopg` v3 (`DATABASE_DSN` / `TEST_DATABASE_DSN`), bọc `TRANSACTION` / `ROLLBACK`. Cấm SQLite.
3. `tests/unit` chạy pass 100% không cần PostgreSQL/Tesseract; `tests/integration` và `tests/e2e` dùng `skipif` ở local nhưng bắt buộc chạy thật (cấm skip) khi `CI=true`.
4. Mỗi ca kiểm thử bắt buộc `OCR_TC01` đến `OCR_TC16` có ít nhất một bài `pytest` tự động mang mã tương ứng.
