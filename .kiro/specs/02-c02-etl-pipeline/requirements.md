# Requirements Document

## Introduction

Phân hệ C02 đọc dữ liệu giao dịch từ nhiều nguồn (`ocr_invoices.csv` do B04 xuất, tệp `CSV`/`XLSX` của các chi nhánh) theo hợp đồng dữ liệu YAML, chuẩn hóa về schema chung, kiểm tra chất lượng, phân biệt trùng chính xác với xung đột khóa, rồi nạp nguyên tử vào PostgreSQL (schema `c02_staging` và `c02_clean`). Dòng lỗi được cách ly vào bảng `rejects` (cột `raw` kiểu `JSONB`). Chạy lại trên cùng đầu vào và cấu hình cho kết quả giống hệt. Mỗi lần chạy phải thỏa `input_count = accepted + rejected + duplicates`.

Nguồn: `docs/pttk_b04_c02_postgresql.md` (mục 6.2, 6.3, 7.2) và `AGENTS.md`. Yêu cầu 1 đến 8 tương ứng US01 đến US08. Yêu cầu 9 đến 13 là ràng buộc xuyên suốt (kiến trúc, an toàn dữ liệu, lưu trữ, giao diện dòng lệnh và web, kiểm thử).

Điều kiện tiên quyết: spec `01-b04-ocr-pipeline` cung cấp `PostgresDb`, `PathGuard` và `schema.sql` (phần `b04_ocr`). Spec này dùng lại các thành phần đó.

Giả định cần xác nhận:
- Mỗi giao dịch là một dòng. Khóa `(branch_id, txn_id)` xác định duy nhất một dòng.
- `branch_id` của nguồn chi nhánh lấy từ hằng số trong hợp đồng (`SRC_A`, `SRC_B`); của B04 là `SRC_OCR`.
- Dòng `ocr_invoices.csv` ánh xạ thành giao dịch: `txn_id` là `invoice_no`, `unit_vnd` là `total_vnd`, `qty` là hằng `1`, `sku` là hằng `OCR_INVOICE`. Tệp `products.csv` phải chứa SKU `OCR_INVOICE`.
- `products.csv` có hai cột `sku`, `name` và nằm ở `data/raw/c02_sources/products.csv`.
- Tên cột nguồn theo đề: `branch_a.csv` có `txn, day, sku, qty, unit_vnd`; `branch_b.xlsx` có `id, date, item, quantity, price`. Các tên này được khai báo trong `branch_a.yaml` và `branch_b.yaml`.
- `row_no` đánh số dòng dữ liệu từ 1, không tính dòng tiêu đề.

## Glossary

- **ETL_System**: Toàn bộ phân hệ C02.
- **Data_Contract**: Tệp YAML trong `configs/schemas/` mô tả một nguồn: đường dẫn, định dạng, cột bắt buộc, ánh xạ cột, hằng số, định dạng ngày và hệ số giá.
- **Contract_Loader**: Thành phần nạp và kiểm tra các Data_Contract.
- **Source_Reader**: Thành phần đọc tệp `CSV`/`XLSX` và `products.csv` ở chế độ chỉ đọc.
- **Schema_Mapper**: Thành phần ánh xạ cột nguồn sang các trường chuẩn `branch_id`, `txn_id`, `date`, `sku`, `qty`, `unit_vnd`.
- **Validator**: Tập quy tắc kiểm tra một dòng đã ánh xạ.
- **Deduplicator**: Thành phần phân loại dòng hợp lệ thành chấp nhận, trùng chính xác hoặc xung đột khóa.
- **Loader**: Thành phần ghi dữ liệu vào PostgreSQL trong một `TRANSACTION`.
- **Reconciler**: Thành phần kiểm tra cân bằng số dòng và xác định trạng thái lần chạy.
- **Report_Generator**: Thành phần tạo báo cáo chất lượng.
- **Repository**: Thành phần truy vấn PostgreSQL của C02.
- **Path_Guard**: Thành phần chặn mọi thao tác ghi vào `data/raw/`.
- **ETL_CLI**: Lệnh `run_c02_pipeline`.
- **ETL_UI**: Trang Streamlit `page_c02_etl`.
- **Sample_Generator**: Script `scripts/generate_c02_sample_data.py` sinh dữ liệu nguồn giả lập.
- **Source_Row**: Một dòng dữ liệu đọc từ tệp nguồn, gồm `row_no` và toàn bộ giá trị gốc dạng chuỗi.
- **Staging_Row**: Source_Row đã ánh xạ sang các trường chuẩn dạng chuỗi thô, kèm bản gốc `raw_payload`.
- **Transaction_Key**: Cặp `(branch_id, txn_id)`.
- **Row_Content**: Bộ `(date, sku, qty, unit_vnd)` đã chuẩn hóa của một dòng hợp lệ.
- **Exact_Duplicate**: Dòng hợp lệ có cùng Transaction_Key và cùng Row_Content với một dòng khác.
- **Key_Conflict**: Tình huống các dòng hợp lệ có cùng Transaction_Key nhưng Row_Content khác nhau.
- **Reject**: Bản ghi cách ly gồm nguồn, `row_no`, mã lỗi và dòng gốc dạng `JSONB`.
- **Reason_Code**: Một trong `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `INVALID_PRICE`, `UNKNOWN_SKU`, `CONFLICT_KEY`.
- **Run_ID**: Mã định danh lần chạy, suy ra xác định từ dấu vân tay của đầu vào và cấu hình.
- **Run_Status**: `SUCCESS` hoặc `FAILED`.
- **Balanced**: Trạng thái `input_count = accepted + rejected + duplicates`.
- **Raw_Zone**: Thư mục `data/raw/`, gồm `data/raw/b04_images/` và `data/raw/c02_sources/`.
- **Layer**: Một trong 4 tầng `domain`, `application`, `infrastructure`, `presentation` dưới `src/`.

## Requirements

### Requirement 1: Đọc đa nguồn theo hợp đồng dữ liệu (US01)

**User Story:** Là nhân viên dữ liệu, tôi muốn hệ thống đọc nhiều nguồn theo hợp đồng YAML và báo lỗi nguồn sai schema, để không nạp dữ liệu sai.

#### Acceptance Criteria

1. WHEN một lần chạy bắt đầu, THE Contract_Loader SHALL nạp mọi tệp `configs/schemas/*.yaml` thành các Data_Contract.
2. IF một Data_Contract thiếu khóa bắt buộc hoặc có giá trị không hợp lệ, THEN THE Contract_Loader SHALL báo lỗi `ContractError` nêu tên tệp và tên khóa.
3. WHEN tệp nguồn có đủ các cột bắt buộc của Data_Contract, THE Source_Reader SHALL đọc mọi dòng dữ liệu của tệp `CSV` hoặc `XLSX` dưới dạng chuỗi và gán `row_no` từ 1 (TC01).
4. IF tệp nguồn thiếu một cột bắt buộc, THEN THE ETL_System SHALL dừng lần chạy với lỗi `SourceSchemaError` nêu tên nguồn và các cột thiếu, và không nạp bất kỳ dòng nào (TC02).
5. IF tệp nguồn khai báo trong Data_Contract không tồn tại, THEN THE Source_Reader SHALL báo lỗi `SourceFileError` và THE ETL_System SHALL không nạp bất kỳ dòng nào.
6. WHEN `ocr_source.yaml` được nạp, THE Source_Reader SHALL đọc `data/processed/ocr_invoices.csv` như một nguồn có `branch_id` là `SRC_OCR`.
7. THE Source_Reader SHALL mở tệp nguồn ở chế độ chỉ đọc và giữ nguyên nội dung tệp.

### Requirement 2: Chuẩn hóa schema, kiểu và ngày ISO (US02)

**User Story:** Là nhân viên dữ liệu, tôi muốn mọi nguồn được đưa về một schema chung với ngày ISO, để so sánh và hợp nhất được.

#### Acceptance Criteria

1. WHEN một Source_Row được đọc, THE Schema_Mapper SHALL tạo Staging_Row có các trường `branch_id`, `txn_id`, `date_raw`, `sku`, `qty_raw`, `unit_vnd_raw` theo ánh xạ cột và hằng số của Data_Contract, và giữ nguyên Source_Row gốc trong `raw_payload`.
2. WHEN `date_raw` khớp một định dạng trong `date_formats` của Data_Contract và là ngày có thật trên lịch, THE Validator SHALL chuẩn hóa thành `YYYY-MM-DD`, ví dụ `12/01/2027` thành `2027-01-12` (TC03).
3. IF `date_raw` rỗng, không khớp định dạng nào trong `date_formats` hoặc không phải ngày có thật, THEN THE Validator SHALL cách ly dòng với Reason_Code `BAD_DATE` (TC04).
4. WHERE Data_Contract khai báo `unit_scale`, THE Validator SHALL nhân giá trị `unit_vnd` đã phân tích với `unit_scale`.
5. WHEN một lần chạy hoàn tất việc nạp, THE Loader SHALL lưu mọi Staging_Row của lần chạy (kể cả dòng bị cách ly) vào `c02_staging.staging_transactions`.

### Requirement 3: Kiểm tra chất lượng dòng (US03)

**User Story:** Là nhân viên dữ liệu, tôi muốn dòng sai miền bị cách ly với lý do rõ ràng, để phản hồi lại nguồn.

#### Acceptance Criteria

1. WHEN một dòng có `branch_id` và `txn_id` không rỗng, ngày hợp lệ, `qty` là số nguyên lớn hơn 0, `unit_vnd` là số nguyên không âm và `sku` có trong `products`, THE Validator SHALL chấp nhận dòng làm ứng viên sạch (TC05).
2. IF `branch_id` hoặc `txn_id` rỗng, THEN THE Validator SHALL cách ly dòng với Reason_Code `MISSING_KEY`.
3. IF `qty` rỗng, không phải số nguyên hoặc nhỏ hơn hoặc bằng 0, THEN THE Validator SHALL cách ly dòng với Reason_Code `INVALID_QTY`.
4. IF `unit_vnd` rỗng, không phải số nguyên hoặc âm, THEN THE Validator SHALL cách ly dòng với Reason_Code `INVALID_PRICE`.
5. IF `sku` rỗng hoặc không có trong `products`, THEN THE Validator SHALL cách ly dòng với Reason_Code `UNKNOWN_SKU` (TC06).
6. IF một dòng vi phạm nhiều quy tắc, THEN THE Validator SHALL ghi đúng một Reason_Code theo thứ tự ưu tiên `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `INVALID_PRICE`, `UNKNOWN_SKU`.
7. WHEN một lần chạy bắt đầu, THE ETL_System SHALL đọc `data/raw/c02_sources/products.csv` và nạp vào `c02_clean.products` theo kiểu thêm mới hoặc cập nhật theo `sku`.

### Requirement 4: Trùng chính xác và xung đột khóa (US04)

**User Story:** Là nhân viên dữ liệu, tôi muốn dòng trùng bị loại có đếm và dòng xung đột bị cách ly, để hệ thống không tự chọn dữ liệu sai.

#### Acceptance Criteria

1. WHEN nhiều dòng hợp lệ trong cùng lần chạy có cùng Transaction_Key và cùng Row_Content, THE Deduplicator SHALL chấp nhận dòng đầu tiên và tính các dòng còn lại là `duplicates` (TC07).
2. IF các dòng hợp lệ trong cùng lần chạy có cùng Transaction_Key nhưng Row_Content khác nhau, THEN THE Deduplicator SHALL cách ly mọi dòng của khóa đó với Reason_Code `CONFLICT_KEY` và không chọn dòng nào (TC08).
3. WHEN một dòng hợp lệ có Transaction_Key đã tồn tại trong `c02_clean.clean_transactions` với cùng Row_Content, THE Deduplicator SHALL tính dòng đó là `duplicates` và không chèn thêm.
4. IF một dòng hợp lệ có Transaction_Key đã tồn tại trong `c02_clean.clean_transactions` nhưng Row_Content khác, THEN THE Deduplicator SHALL cách ly dòng đó với Reason_Code `CONFLICT_KEY` và giữ nguyên bản ghi đã có (TC14).
5. THE Deduplicator SHALL so sánh Row_Content chỉ theo `date`, `sku`, `qty`, `unit_vnd`, không xét `source_file`, `row_no` hay `run_id`.
6. THE Deduplicator SHALL gán cho mỗi dòng đầu vào đúng một kết quả trong ba kết quả: chấp nhận, trùng chính xác, cách ly.

### Requirement 5: Tích hợp và nạp nguyên tử (US05)

**User Story:** Là nhân viên dữ liệu, tôi muốn việc nạp thành công trọn vẹn hoặc không để lại gì, để dữ liệu không bị dở dang.

#### Acceptance Criteria

1. WHEN hai dòng hợp lệ có cùng `txn_id` nhưng khác `branch_id`, THE Loader SHALL giữ cả hai bản ghi trong `c02_clean.clean_transactions` (TC09).
2. THE Loader SHALL thực hiện mọi thao tác ghi của một lần chạy trong một `TRANSACTION` duy nhất.
3. IF một thao tác ghi thất bại trong lúc nạp, THEN THE Loader SHALL `ROLLBACK` toàn bộ lần nạp và không để lại dữ liệu dở dang (TC10).
4. WHEN một dòng được chấp nhận, THE Loader SHALL ghi vào `c02_clean.clean_transactions` kèm `source_file` và `run_id` của lần chạy.
5. IF một lần chạy thất bại, THEN THE Loader SHALL ghi một dòng `run_log` có `status = 'FAILED'` dưới một `run_id` khác Run_ID của lần chạy thành công trước đó, và không làm thay đổi các dòng `run_log` có `status = 'SUCCESS'`.
6. WHILE một lần nạp đang chạy, THE Loader SHALL ngăn các lần nạp khác ghi đồng thời bằng khóa tư vấn của PostgreSQL.

### Requirement 6: Cách ly dòng lỗi dạng JSONB (US06)

**User Story:** Là nhân viên dữ liệu, tôi muốn xem dòng lỗi gốc và lý do, để gửi phản hồi cho người cung cấp dữ liệu.

#### Acceptance Criteria

1. WHEN một dòng bị cách ly, THE Loader SHALL chèn một bản ghi vào `c02_clean.rejects` gồm `run_id`, `source` là tên tệp nguồn, `row_no`, `reason` và `raw` kiểu `JSONB` (TC11).
2. IF `unit_vnd` của một dòng là `-1`, THEN THE Validator SHALL gán Reason_Code `INVALID_PRICE` cho dòng đó (TC11).
3. THE Loader SHALL không chèn dòng bị cách ly vào `c02_clean.clean_transactions` (TC12).
4. THE Loader SHALL lưu trong `raw` đúng các cặp tên cột nguồn và giá trị gốc dạng chuỗi của Source_Row.
5. THE Repository SHALL chỉ chấp nhận `reason` thuộc tập Reason_Code.

### Requirement 7: Lũy đẳng khi chạy lại (US07)

**User Story:** Là nhân viên dữ liệu, tôi muốn chạy lại cùng tệp không nhân đôi dữ liệu, để thao tác lặp lại an toàn.

#### Acceptance Criteria

1. THE ETL_System SHALL suy ra Run_ID một cách xác định từ mã băm nội dung của các tệp nguồn được chọn, của `products.csv` và của các Data_Contract tương ứng.
2. WHEN một lần chạy dùng Run_ID đã tồn tại, THE Loader SHALL xóa các bản ghi `staging_transactions`, `rejects` và `clean_transactions` đã lưu của Run_ID đó rồi nạp lại trong cùng `TRANSACTION`.
3. WHEN cùng một bộ tệp nguồn và cấu hình được chạy hai lần, THE ETL_System SHALL để lại các bảng `staging_transactions`, `rejects`, `clean_transactions` và `run_log` với nội dung và số dòng giống hệt sau lần chạy thứ nhất (TC13).
4. IF nội dung một tệp nguồn thay đổi, THEN THE ETL_System SHALL suy ra một Run_ID khác với lần chạy trước.
5. WHEN một dòng của lần chạy mới có Transaction_Key trùng với bản ghi đã có nhưng nội dung khác, THE ETL_System SHALL báo xung đột theo tiêu chí 4.4 (TC14).

### Requirement 8: Báo cáo chất lượng và cân bằng dòng (US08)

**User Story:** Là quản lý, tôi muốn báo cáo cân bằng số dòng và thống kê lỗi theo nguồn, để đối soát độc lập.

#### Acceptance Criteria

1. WHEN việc phân loại dòng hoàn tất, THE Reconciler SHALL tính `input_count` là tổng số Source_Row đã đọc, cùng `accepted`, `rejected` và `duplicates`.
2. WHEN `input_count = accepted + rejected + duplicates`, THE Reconciler SHALL đặt Run_Status là `SUCCESS` (TC15).
3. IF `input_count` khác `accepted + rejected + duplicates`, THEN THE Reconciler SHALL hủy lần nạp bằng `ROLLBACK`, ghi Run_Status `FAILED` và báo lỗi mất cân bằng, không xác nhận lần chạy đạt (TC16).
4. WHEN việc nạp hoàn tất trước khi `COMMIT`, THE Loader SHALL xác minh số dòng `clean_transactions` của Run_ID bằng `accepted` và số dòng `rejects` của Run_ID bằng `rejected`, và `ROLLBACK` nếu không khớp.
5. WHEN báo cáo được yêu cầu cho một Run_ID, THE Report_Generator SHALL tạo báo cáo gồm Run_Status, `input_count`, `accepted`, `rejected`, `duplicates`, thống kê theo từng tệp nguồn và số dòng lỗi theo từng Reason_Code.
6. WHEN báo cáo được tạo, THE Report_Generator SHALL ghi tệp `JSON` và `Markdown` vào thư mục `data/reports/`.
7. THE Repository SHALL từ chối ghi `run_log` có `status = 'SUCCESS'` khi `input_count` khác `accepted + rejected + duplicates`.

### Requirement 9: Kiến trúc 4 tầng

**User Story:** Là lập trình viên, tôi muốn ranh giới tầng được giữ chặt, để logic ETL dễ kiểm thử và thay công nghệ.

#### Acceptance Criteria

1. THE ETL_System SHALL giữ hướng phụ thuộc `presentation` đến `application` đến `domain`, và `infrastructure` đến `domain`.
2. THE ETL_System SHALL giữ các mô-đun dưới `src/domain/c02_etl/` không import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `streamlit` và không thực hiện I/O.
3. THE ETL_System SHALL giữ các mô-đun dưới `src/application/c02_etl/` không chứa câu lệnh SQL và không import `streamlit`.
4. THE ETL_System SHALL giới hạn việc đọc/ghi tệp, đọc YAML, đọc `CSV`/`XLSX` và truy vấn PostgreSQL trong `src/infrastructure/`.
5. THE ETL_System SHALL giữ các mô-đun dưới `src/presentation/` chỉ nhận input và gọi `application/`, không tự xử lý logic làm sạch và không gọi cơ sở dữ liệu trực tiếp.

### Requirement 10: An toàn dữ liệu gốc

**User Story:** Là quản lý, tôi muốn dữ liệu nguồn luôn bất biến và chỉ dùng dữ liệu giả lập, để kết quả tái lập và không lộ dữ liệu thật.

#### Acceptance Criteria

1. THE Path_Guard SHALL từ chối mọi thao tác ghi, ghi đè, đổi tên hoặc xóa trên đường dẫn nằm trong Raw_Zone.
2. THE ETL_System SHALL ghi mọi tệp đầu ra vào `data/processed/` hoặc `data/reports/`.
3. THE ETL_System SHALL chỉ xử lý dữ liệu giả lập trong mọi bài kiểm thử và dữ liệu mẫu.
4. THE ETL_System SHALL chạy toàn bộ luồng mà không gọi API trả phí hoặc dịch vụ từ xa.

### Requirement 11: Lưu trữ PostgreSQL

**User Story:** Là nhân viên dữ liệu, tôi muốn dữ liệu nằm trong PostgreSQL có ràng buộc rõ ràng, để truy vấn và đối soát được.

#### Acceptance Criteria

1. THE Repository SHALL lưu dữ liệu vào bảng `c02_staging.staging_transactions` và các bảng `products`, `clean_transactions`, `rejects`, `run_log` của schema `c02_clean` trên PostgreSQL.
2. THE ETL_System SHALL định nghĩa DDL của hai schema `c02_staging` và `c02_clean` trong `src/infrastructure/persistence/schema.sql` với đúng kiểu dữ liệu và ràng buộc `PRIMARY KEY`, `FOREIGN KEY`, `CHECK` theo từ điển dữ liệu.
3. WHEN schema được áp dụng nhiều lần, THE ETL_System SHALL hoàn tất mà không báo lỗi và không mất dữ liệu đã có.
4. THE Repository SHALL thực hiện mọi truy vấn bằng câu lệnh tham số hóa.
5. THE ETL_System SHALL NOT dùng SQLite.

### Requirement 12: Giao diện dòng lệnh và web

**User Story:** Là nhân viên dữ liệu, tôi muốn kích hoạt pipeline bằng lệnh hoặc giao diện web và xem kết quả ngay, để theo dõi `run_log` và `rejects`.

#### Acceptance Criteria

1. WHEN người dùng chạy `run_c02_pipeline`, THE ETL_CLI SHALL gọi use case chạy pipeline, in tóm tắt `input_count`, `accepted`, `rejected`, `duplicates` và Run_Status.
2. IF lần chạy thành công, THEN THE ETL_CLI SHALL thoát với mã `0`.
3. IF lần chạy thất bại do mất cân bằng hoặc lỗi cơ sở dữ liệu, THEN THE ETL_CLI SHALL thoát với mã `1`.
4. IF lần chạy dừng do lỗi hợp đồng, lỗi schema nguồn hoặc thiếu tệp nguồn, THEN THE ETL_CLI SHALL thoát với mã `2` và in nguyên nhân.
5. WHEN người dùng bấm nút chạy trên ETL_UI, THE ETL_UI SHALL gọi use case chạy pipeline và hiển thị Run_Status, bốn bộ đếm và bảng số dòng lỗi theo Reason_Code.

### Requirement 13: Kiểm thử, dữ liệu mẫu và bàn giao

**User Story:** Là lập trình viên, tôi muốn mỗi ca kiểm thử bắt buộc có một bài `pytest` tự động và có dữ liệu nguồn giả lập, để biết ngay khi có hồi quy.

#### Acceptance Criteria

1. THE ETL_System SHALL có ít nhất một bài `pytest` tự động cho mỗi ca kiểm thử TC01 đến TC16 của C02, đặt tên chứa mã `C02_TCxx` tương ứng.
2. WHEN một task thay đổi logic được hoàn tất, THE ETL_System SHALL có toàn bộ bài `pytest` đang tồn tại ở trạng thái pass.
3. WHEN một phiên làm việc kết thúc, THE ETL_System SHALL có `.ai-context.md` được cập nhật với việc đã làm, trạng thái và việc tiếp theo.
4. WHEN Sample_Generator được chạy, THE Sample_Generator SHALL tạo `data/raw/c02_sources/branch_a.csv`, `branch_b.xlsx` và `products.csv` chứa dữ liệu giả lập, trong đó có dòng hợp lệ, dòng trùng chính xác, dòng xung đột khóa, ngày sai, giá âm và SKU lạ.
5. IF tệp đích của Sample_Generator đã tồn tại, THEN THE Sample_Generator SHALL báo lỗi và không ghi đè tệp đó.

## Ánh xạ User Story và ca kiểm thử

| US | Yêu cầu | TC | Điều kiện đầu vào | Tiêu chí liên quan |
| :--- | :--- | :--- | :--- | :--- |
| US01 | Requirement 1 | TC01 | `A, B` đúng schema, đọc đủ dòng | 1.3 |
| US01 | Requirement 1 | TC02 | Thiếu cột bắt buộc, báo lỗi nguồn, không nạp | 1.4 |
| US02 | Requirement 2 | TC03 | Nguồn A ngày `12/01/2027` thành `2027-01-12` | 2.2 |
| US02 | Requirement 2 | TC04 | Ngày không theo hợp đồng, cách ly | 2.3 |
| US03 | Requirement 3 | TC05 | `P01` hợp lệ, giữ lại | 3.1 |
| US03 | Requirement 3 | TC06 | SKU không có trong `products`, cách ly | 3.5 |
| US04 | Requirement 4 | TC07 | Hai dòng giống hệt, 1 sạch và 1 trùng | 4.1 |
| US04 | Requirement 4 | TC08 | Cùng khóa khác giá, `CONFLICT_KEY` | 4.2 |
| US05 | Requirement 5 | TC09 | `A,T01` và `B,T01`, giữ đủ 2 bản ghi | 5.1 |
| US05 | Requirement 5 | TC10 | Lỗi giữa lô nạp, `ROLLBACK` | 5.3 |
| US06 | Requirement 6 | TC11 | Giá `-1`, lý do `INVALID_PRICE` | 6.1, 6.2 |
| US06 | Requirement 6 | TC12 | Dòng lỗi không nằm trong `clean_transactions` | 6.3 |
| US07 | Requirement 7 | TC13 | Chạy 2 lần cùng tệp, kết quả giống nhau | 7.3 |
| US07 | Requirement 7 | TC14 | Đổi nội dung cùng khóa, báo xung đột | 4.4, 7.5 |
| US08 | Requirement 8 | TC15 | 100 vào, 90 sạch, 8 lỗi, 2 trùng, cân bằng `SUCCESS` | 8.2 |
| US08 | Requirement 8 | TC16 | Không cân bằng, `FAILED`, không xác nhận đạt | 8.3 |
