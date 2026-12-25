# Requirements Document

## Introduction

Phân hệ B04 trích xuất 4 trường (`invoice_no`, `date`, `vendor`, `total_vnd`) từ ảnh hóa đơn giả lập bằng Tesseract OCR chạy cục bộ. Kết quả được kiểm tra, cho nhân viên hiệu chỉnh (lưu vết `before`/`after`), lưu vào schema PostgreSQL `b04_ocr` và xuất ra `data/processed/ocr_invoices.csv` để làm đầu vào cho phân hệ C02. Phân hệ cũng đo độ chính xác *Exact Match* trên tập `test`, tách ảnh rõ và ảnh khó.

Nguồn: `docs/pttk_b04_c02_postgresql.md` (mục 7.1) và `AGENTS.md`. Các yêu cầu 1 đến 8 tương ứng US01 đến US08. Yêu cầu 9 đến 12 là ràng buộc xuyên suốt (kiến trúc, an toàn dữ liệu, lưu trữ, kiểm thử).

Giả định cần xác nhận:
- Ngày trên ảnh có dạng `dd/mm/yyyy`; chuẩn hóa sang ISO `YYYY-MM-DD`.
- Tổng tiền trên ảnh dùng dấu `.` hoặc `,` làm dấu phân cách hàng nghìn.
- Tệp nhãn `data/raw/b04_labels.csv` có các cột `doc_id, file_name, template_id, split_set, quality_type, invoice_no, date, vendor, total_vnd`.
- Ngưỡng tối thiểu của tập `test` là 15 ảnh (theo tài liệu thiết kế).

## Glossary

- **B04_System**: Toàn bộ phân hệ B04 (OCR và trích xuất hóa đơn).
- **Ingest_Service**: Thành phần tiếp nhận ảnh, kiểm tra định dạng, kích thước và khả năng đọc.
- **Preprocessor**: Thành phần tiền xử lý ảnh (xám, nhị phân hóa, xoay nhẹ) bằng OpenCV/Pillow.
- **OCR_Engine**: Thành phần gọi Tesseract OCR cục bộ để lấy văn bản thô từ ảnh.
- **Field_Parser**: Thành phần dùng Regex tách 4 trường từ văn bản thô.
- **Validator**: Tập quy tắc nghiệp vụ kiểm tra giá trị từng trường.
- **Extract_Service**: Use case điều phối tiền xử lý, OCR, tách trường, kiểm tra và lưu kết quả.
- **Review_Service**: Use case xem kết quả, nhận hiệu chỉnh và lưu vết `before`/`after`.
- **Review_UI**: Giao diện Streamlit cho nhân viên nhập liệu.
- **CSV_Exporter**: Thành phần xuất `ocr_invoices.csv` (UTF-8).
- **Evaluator**: Use case tính *Exact Match* so với nhãn chuẩn.
- **Repository**: Thành phần đọc/ghi PostgreSQL schema `b04_ocr`.
- **Path_Guard**: Thành phần chặn mọi thao tác ghi vào vùng `data/raw/`.
- **Batch_CLI**: Lệnh `run_b04_batch` chạy hàng loạt từ dòng lệnh.
- **Raw_Zone**: Thư mục `data/raw/`, gồm `data/raw/b04_images/` và `data/raw/c02_sources/`.
- **Needs_Review**: Cờ boolean của một trường; `TRUE` khi giá trị rỗng hoặc sai định dạng.
- **Effective_Value**: Giá trị hiện hành của một trường. Là `after_val` của hiệu chỉnh mới nhất nếu có, ngược lại là giá trị `normalized` do OCR trích xuất.
- **Complete_Invoice**: Chứng từ có đủ 4 trường, mỗi trường có Effective_Value hợp lệ.
- **Exact_Match**: Tỷ lệ trường được trích xuất trùng hoàn toàn với nhãn chuẩn (sau khi chuẩn hóa khoảng trắng).
- **Sample_Generator**: Script `scripts/generate_sample_data.py` sinh ảnh hóa đơn giả lập và tệp nhãn.
- **Watermark_Text**: Dòng chữ `MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN`.
- **Layer**: Một trong 4 tầng `domain`, `application`, `infrastructure`, `presentation` dưới `src/`.

## Requirements

### Requirement 1: Tiếp nhận ảnh (US01)

**User Story:** Là nhân viên nhập liệu, tôi muốn tải ảnh PNG/JPG vào hệ thống và được báo ngay nếu ảnh hỏng, để không có bản ghi sai.

#### Acceptance Criteria

1. WHEN một đường dẫn ảnh PNG hoặc JPG hợp lệ được gửi, THE Ingest_Service SHALL đọc ảnh, trả về chiều rộng, chiều cao và định dạng, rồi lưu một bản ghi vào `b04_ocr.images` (TC01).
2. IF tệp không giải mã được thành ảnh, THEN THE Ingest_Service SHALL báo lỗi `InvalidImageError` và không tạo bản ghi nào trong `b04_ocr.images` (TC02).
3. IF phần mở rộng của tệp không phải `png`, `jpg` hoặc `jpeg`, THEN THE Ingest_Service SHALL từ chối tệp với lý do định dạng không hỗ trợ.
4. IF chiều rộng hoặc chiều cao của ảnh nhỏ hơn ngưỡng tối thiểu cấu hình trong `configs/settings.yaml`, THEN THE Ingest_Service SHALL từ chối ảnh và không tạo bản ghi.
5. WHEN ảnh được tiếp nhận, THE Ingest_Service SHALL lưu `doc_id`, `path`, `template_id`, `split_set` và `quality_type` của ảnh.

### Requirement 2: Tiền xử lý ảnh (US02)

**User Story:** Là nhân viên nhập liệu, tôi muốn ảnh được làm sạch trước khi OCR để tăng độ chính xác, mà không làm mất ảnh gốc.

#### Acceptance Criteria

1. WHEN một ảnh được yêu cầu tiền xử lý, THE Preprocessor SHALL tạo ảnh xám nhị phân hóa và ghi vào `data/processed/b04_preprocessed/` dưới dạng tệp ảnh mở xem được (TC03).
2. WHERE xoay nhẹ được bật trong cấu hình, WHEN ảnh nghiêng trong giới hạn góc cấu hình, THE Preprocessor SHALL xoay ảnh về thẳng trước khi nhị phân hóa (TC03).
3. WHEN tiền xử lý hoàn tất, THE Preprocessor SHALL lưu cấu hình đã dùng thành tệp `<doc_id>.preprocess.json` cạnh ảnh đã xử lý.
4. WHEN tiền xử lý hoàn tất, THE Preprocessor SHALL giữ nguyên nội dung nhị phân của ảnh gốc, kể cả tên tệp, kích thước và mã băm (TC04).

### Requirement 3: OCR cục bộ (US03)

**User Story:** Là nhân viên dữ liệu, tôi muốn OCR chạy hoàn toàn cục bộ và lưu văn bản thô, để kết quả tái lập và có thể kiểm chứng.

#### Acceptance Criteria

1. WHEN một ảnh đã tiền xử lý được gửi, THE OCR_Engine SHALL chạy Tesseract cục bộ và trả về văn bản nhận dạng được (TC05).
2. WHEN OCR hoàn tất, THE Extract_Service SHALL lưu văn bản thô vào `data/processed/b04_ocr_text/<doc_id>.txt` (UTF-8).
3. IF ảnh không có chữ, THEN THE OCR_Engine SHALL trả về chuỗi rỗng và THE Field_Parser SHALL trả về cả 4 trường không có giá trị (TC06).
4. IF Tesseract không khả dụng trên máy, THEN THE OCR_Engine SHALL báo lỗi `OcrEngineError` nêu rõ nguyên nhân.
5. THE OCR_Engine SHALL xử lý ảnh mà không gửi dữ liệu qua mạng.

### Requirement 4: Trích xuất 4 trường (US04)

**User Story:** Là nhân viên nhập liệu, tôi muốn hệ thống tự tách số hóa đơn, ngày, đơn vị và tổng tiền, để giảm gõ tay.

#### Acceptance Criteria

1. WHEN văn bản thô chứa dòng nhãn tổng tiền dạng `Tổng tiền: 1.250.000`, THE Field_Parser SHALL trả về giá trị chuẩn hóa `1250000` cho `total_vnd` (TC07).
2. WHEN văn bản thô được phân tích, THE Field_Parser SHALL trả về chuỗi thô của từng trường trong `invoice_no`, `date`, `vendor`, `total_vnd` nếu tìm thấy.
3. IF văn bản thô không chứa trường `total_vnd`, THEN THE Extract_Service SHALL để giá trị thô và giá trị chuẩn hóa của trường đó rỗng và đặt Needs_Review bằng `TRUE` (TC08).
4. THE Extract_Service SHALL NOT tự điền hoặc suy đoán giá trị cho trường không tìm thấy.
5. WHEN việc trích xuất hoàn tất, THE Repository SHALL lưu đúng 4 dòng vào `b04_ocr.extraction`, mỗi trường một dòng, gồm `raw`, `normalized` và `needs_review`.

### Requirement 5: Kiểm tra dữ liệu (US05)

**User Story:** Là nhân viên nhập liệu, tôi muốn hệ thống đánh dấu trường sai định dạng, để tôi biết chỗ cần kiểm tra.

#### Acceptance Criteria

1. WHEN trường `date` có giá trị `12/01/2027`, THE Validator SHALL chấp nhận giá trị và chuẩn hóa thành `2027-01-12` (TC09).
2. IF trường `date` không phải ngày hợp lệ theo lịch, ví dụ `31/02/2027`, THEN THE Validator SHALL đặt Needs_Review bằng `TRUE` cho trường đó (TC10).
3. IF `total_vnd` là số âm hoặc không phải số nguyên, THEN THE Validator SHALL đặt Needs_Review bằng `TRUE`.
4. IF `invoice_no` rỗng, THEN THE Validator SHALL đặt Needs_Review bằng `TRUE`.
5. IF `vendor` rỗng, THEN THE Validator SHALL đặt Needs_Review bằng `TRUE`.
6. WHEN một trường vượt qua kiểm tra, THE Validator SHALL đặt Needs_Review bằng `FALSE` cho trường đó.

### Requirement 6: Xem ảnh và hiệu chỉnh (US06)

**User Story:** Là nhân viên nhập liệu, tôi muốn đối chiếu ảnh với kết quả OCR và sửa lỗi, để dữ liệu cuối cùng đúng và có lưu vết.

#### Acceptance Criteria

1. WHEN nhân viên mở một chứng từ, THE Review_UI SHALL hiển thị ảnh gốc cạnh Effective_Value và cờ Needs_Review của 4 trường.
2. WHEN nhân viên lưu một hiệu chỉnh hợp lệ, THE Review_Service SHALL lưu một dòng vào `b04_ocr.corrections` gồm `doc_id`, `field`, `before_val`, `after_val` và `edited_at` (TC11).
3. IF giá trị `total_vnd` được sửa thành `-1`, THEN THE Review_Service SHALL từ chối lưu, giữ nguyên Effective_Value và không tạo dòng nào trong `b04_ocr.corrections` (TC12).
4. IF giá trị hiệu chỉnh của một trường không vượt qua Validator, THEN THE Review_Service SHALL từ chối lưu và trả về lý do.
5. WHEN một hiệu chỉnh hợp lệ được lưu, THE Review_Service SHALL coi Needs_Review của trường đó là `FALSE`.
6. THE Review_Service SHALL giữ nguyên các dòng OCR trong `b04_ocr.extraction` khi lưu hiệu chỉnh.

### Requirement 7: Xuất CSV UTF-8 (US07)

**User Story:** Là nhân viên dữ liệu, tôi muốn xuất các chứng từ đã đủ và hợp lệ ra CSV, để phân hệ C02 đọc tiếp.

#### Acceptance Criteria

1. WHEN việc xuất được yêu cầu, THE CSV_Exporter SHALL ghi mỗi Complete_Invoice thành một dòng trong `data/processed/ocr_invoices.csv` với các cột `doc_id, invoice_no, date, vendor, total_vnd`, mã hóa UTF-8 (TC13).
2. IF một chứng từ thiếu hoặc có trường không hợp lệ, ví dụ thiếu `date`, THEN THE CSV_Exporter SHALL không ghi chứng từ đó và liệt kê nó trong danh sách bỏ qua kèm lý do (TC14).
3. THE CSV_Exporter SHALL ghi `date` theo định dạng ISO `YYYY-MM-DD` và `total_vnd` là số nguyên.
4. WHEN việc xuất được chạy lại trên cùng dữ liệu, THE CSV_Exporter SHALL tạo tệp có nội dung giống hệt lần trước.

### Requirement 8: Đánh giá Exact Match (US08)

**User Story:** Là quản lý, tôi muốn có báo cáo Exact Match tách ảnh rõ và ảnh khó, để đánh giá đúng độ tin cậy của OCR.

#### Acceptance Criteria

1. WHEN việc đánh giá được yêu cầu trên một tập ảnh có nhãn, THE Evaluator SHALL tính Exact_Match của từng chứng từ bằng số trường đúng chia 4 (TC15).
2. WHEN việc đánh giá hoàn tất, THE Evaluator SHALL báo cáo Exact_Match và độ chính xác từng trường riêng cho nhóm `clear` và nhóm `hard`.
3. IF tập được đánh giá không chứa ảnh `hard`, THEN THE Evaluator SHALL ghi cảnh báo giới hạn trong báo cáo và không đưa ra kết luận về độ bền với ảnh khó (TC16).
4. IF tập `test` được đánh giá có ít hơn 15 ảnh, THEN THE Evaluator SHALL ghi cảnh báo giới hạn kích thước mẫu trong báo cáo.
5. THE Evaluator SHALL so sánh nhãn chuẩn với kết quả OCR gốc trong `b04_ocr.extraction`, không dùng giá trị đã hiệu chỉnh.
6. IF một ảnh không có nhãn chuẩn, THEN THE Evaluator SHALL bỏ ảnh đó khỏi phép tính và liệt kê trong báo cáo.
7. WHEN việc đánh giá hoàn tất, THE Evaluator SHALL ghi báo cáo vào thư mục `data/reports/`.

### Requirement 9: Kiến trúc 4 tầng

**User Story:** Là lập trình viên, tôi muốn ranh giới tầng được giữ chặt, để logic nghiệp vụ dễ kiểm thử và thay thế công nghệ.

#### Acceptance Criteria

1. THE B04_System SHALL giữ hướng phụ thuộc `presentation` đến `application` đến `domain`, và `infrastructure` đến `domain`.
2. THE B04_System SHALL giữ các mô-đun dưới `src/domain/b04_ocr/` không import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `streamlit` và không thực hiện I/O.
3. THE B04_System SHALL giữ các mô-đun dưới `src/application/b04_ocr/` không chứa câu lệnh SQL và không import `streamlit`.
4. THE B04_System SHALL giới hạn việc đọc/ghi tệp, gọi OpenCV, gọi Tesseract, đọc YAML và truy vấn PostgreSQL trong `src/infrastructure/`.
5. THE B04_System SHALL giữ các mô-đun dưới `src/presentation/` chỉ nhận input và gọi `application/`, không tự xử lý logic làm sạch và không gọi cơ sở dữ liệu trực tiếp.

### Requirement 10: An toàn dữ liệu gốc và chạy cục bộ

**User Story:** Là quản lý, tôi muốn ảnh gốc luôn bất biến và hệ thống không phụ thuộc dịch vụ ngoài, để kết quả tái lập được.

#### Acceptance Criteria

1. THE Path_Guard SHALL từ chối mọi thao tác ghi, ghi đè, đổi tên hoặc xóa trên đường dẫn nằm trong Raw_Zone, kể cả đường dẫn chứa `..` hoặc dùng chữ hoa/thường khác nhau.
2. IF đích ghi của một thành phần nằm trong Raw_Zone, THEN THE Path_Guard SHALL báo lỗi `RawDataProtectedError` trước khi thực hiện bất kỳ I/O nào.
3. THE B04_System SHALL ghi mọi tệp đầu ra vào `data/processed/` hoặc `data/reports/`.
4. THE B04_System SHALL chạy toàn bộ luồng OCR mà không gọi API trả phí hoặc dịch vụ từ xa.

### Requirement 11: Lưu trữ PostgreSQL schema `b04_ocr`

**User Story:** Là nhân viên dữ liệu, tôi muốn kết quả lưu trong PostgreSQL có ràng buộc rõ ràng, để truy vấn và đối soát được.

#### Acceptance Criteria

1. THE Repository SHALL lưu dữ liệu vào các bảng `images`, `labels`, `extraction` và `corrections` của schema `b04_ocr` trên PostgreSQL.
2. THE B04_System SHALL định nghĩa DDL của schema `b04_ocr` trong `src/infrastructure/persistence/schema.sql` với đúng kiểu dữ liệu và ràng buộc `CHECK`, `FOREIGN KEY` theo từ điển dữ liệu.
3. WHEN schema được áp dụng nhiều lần, THE B04_System SHALL hoàn tất mà không báo lỗi và không mất dữ liệu đã có.
4. WHEN một thao tác ghi gồm nhiều câu lệnh, THE Repository SHALL thực hiện trong một `TRANSACTION`.
5. IF một câu lệnh trong `TRANSACTION` thất bại, THEN THE Repository SHALL `ROLLBACK` toàn bộ thao tác và không để dữ liệu dở dang.
6. WHEN một chứng từ được trích xuất lại, THE Repository SHALL thay thế các dòng `extraction` cũ của chứng từ đó và không tạo dòng trùng.
7. THE B04_System SHALL NOT dùng SQLite.

### Requirement 12: Kiểm thử và bàn giao

**User Story:** Là lập trình viên, tôi muốn mỗi ca kiểm thử bắt buộc có một bài `pytest` tự động, để biết ngay khi có hồi quy.

#### Acceptance Criteria

1. THE B04_System SHALL có ít nhất một bài `pytest` tự động cho mỗi ca kiểm thử TC01 đến TC16, đặt tên chứa mã ca tương ứng.
2. WHEN một task thay đổi logic được hoàn tất, THE B04_System SHALL có toàn bộ bài `pytest` đang tồn tại ở trạng thái pass.
3. WHEN một phiên làm việc kết thúc, THE B04_System SHALL có `.ai-context.md` được cập nhật với việc đã làm, trạng thái và việc tiếp theo.
4. THE B04_System SHALL dùng ảnh và dữ liệu giả lập trong mọi bài kiểm thử.
5. WHEN Sample_Generator được chạy, THE Sample_Generator SHALL tạo 40 ảnh PNG theo hai mẫu `TPL1` và `TPL2`, chia hai tập `dev` và `test` (tập `test` có ít nhất 15 ảnh và có cả ảnh `clear` lẫn `hard`), cùng tệp nhãn `data/raw/b04_labels.csv`.
6. THE Sample_Generator SHALL in Watermark_Text lên mọi ảnh được tạo.
7. IF tệp đích của Sample_Generator đã tồn tại, THEN THE Sample_Generator SHALL báo lỗi và không ghi đè tệp đó.

## Ánh xạ User Story và ca kiểm thử

| US | Yêu cầu | TC | Tiêu chí liên quan |
| :--- | :--- | :--- | :--- |
| US01 | Requirement 1 | TC01 | 1.1 |
| US01 | Requirement 1 | TC02 | 1.2 |
| US02 | Requirement 2 | TC03 | 2.1, 2.2 |
| US02 | Requirement 2 | TC04 | 2.4 |
| US03 | Requirement 3 | TC05 | 3.1 |
| US03 | Requirement 3 | TC06 | 3.3 |
| US04 | Requirement 4 | TC07 | 4.1 |
| US04 | Requirement 4 | TC08 | 4.3 |
| US05 | Requirement 5 | TC09 | 5.1 |
| US05 | Requirement 5 | TC10 | 5.2 |
| US06 | Requirement 6 | TC11 | 6.2 |
| US06 | Requirement 6 | TC12 | 6.3 |
| US07 | Requirement 7 | TC13 | 7.1 |
| US07 | Requirement 7 | TC14 | 7.2 |
| US08 | Requirement 8 | TC15 | 8.1 |
| US08 | Requirement 8 | TC16 | 8.3 |
