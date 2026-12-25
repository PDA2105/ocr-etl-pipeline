# Requirements Document

## Introduction

Spec này nối hai phân hệ đã được đặc tả: B04 (`01-b04-ocr-pipeline`) và C02 (`02-c02-etl-pipeline`). Phạm vi gồm bốn phần:

1. Chốt hợp đồng dữ liệu (Handoff_Contract) giữa `data/processed/ocr_invoices.csv` do B04 xuất và nguồn `ocr_source` do C02 đọc, qua `configs/schemas/ocr_source.yaml`.
2. Khởi tạo PostgreSQL bằng `docker-compose.yml` cùng `src/infrastructure/persistence/schema.sql` đủ 3 schema `b04_ocr`, `c02_staging`, `c02_clean`.
3. Ứng dụng Streamlit hợp nhất `src/presentation/ui/app.py` gồm tab B04 Review, tab C02 ETL & Rejects và tab Báo cáo đối soát (Exact Match và cân bằng dòng).
4. Kịch bản kiểm thử đầu cuối `tests/e2e/test_ocr_to_etl_flow.py` chứng minh luồng ảnh hóa đơn, hiệu chỉnh, xuất CSV, ETL, PostgreSQL sạch và chạy lại lần hai không nhân đôi dữ liệu.

Nguồn: `docs/pttk_b04_c02_postgresql.md` (tên tệp trong yêu cầu có lỗi chính tả `postgressql`; tệp thật là `postgresql`) và `AGENTS.md`.

Điều kiện tiên quyết: code của spec 01 và spec 02 đã được triển khai (hoặc triển khai song song theo thứ tự task). Spec này sửa nhỏ các thành phần của hai spec đó và ghi rõ trong mục Design.

Giả định cần xác nhận:
- Tệp `ocr_invoices.csv` nằm ở `data/processed/`, không nằm trong `data/raw/`. "Vùng raw của C02" là vùng logic đầu vào của C02, không phải thư mục `data/raw/`, vì `data/raw/` bất biến và không được ghi.
- Cả B04 và C02 dùng chung một cơ sở dữ liệu PostgreSQL, ba schema nằm cạnh nhau.
- Mỗi hóa đơn xuất ra CSV có `invoice_no` duy nhất trong tập dữ liệu mẫu. Nếu hai hóa đơn trùng `invoice_no` nhưng khác nội dung thì ETL coi là `CONFLICT_KEY`.
- Tệp `.env` chứa mật khẩu không bao giờ được đưa vào repository; chỉ `.env.example` được tạo và theo dõi.
- Máy phát triển có Docker. Thiếu Docker hoặc Tesseract thì các bài e2e tương ứng được bỏ qua (`skip`), không báo lỗi.

## Glossary

- **Integration_System**: Toàn bộ phần nối B04 và C02 do spec này đặc tả.
- **Handoff_Contract**: Quy ước về cột, kiểu, mã hóa của `ocr_invoices.csv` và ánh xạ sang C02 trong `ocr_source.yaml`.
- **Invoice_CSV**: Tệp `data/processed/ocr_invoices.csv`.
- **CSV_Exporter**: Thành phần xuất Invoice_CSV của B04.
- **Source_Reader**: Thành phần đọc nguồn của C02.
- **Compose_File**: Tệp `docker-compose.yml` ở thư mục gốc.
- **Schema_File**: Tệp `src/infrastructure/persistence/schema.sql`.
- **Schema_Applier**: Script `scripts/apply_schema.py` áp dụng Schema_File lên cơ sở dữ liệu.
- **Unified_App**: Ứng dụng Streamlit `src/presentation/ui/app.py`.
- **Handoff_Service**: Use case ở tầng application kiểm tra điều kiện trước khi chạy ETL và lập báo cáo đối soát.
- **Preflight**: Phép kiểm tra Invoice_CSV, cột và SKU `OCR_INVOICE` trước khi chạy ETL.
- **Handoff_Check**: Phép so số hóa đơn trong Invoice_CSV với số dòng ETL đã đưa vào `staging` từ Invoice_CSV.
- **Handoff_State**: Một trong `NOT_RUN`, `MATCH`, `MISMATCH`.
- **Reconciliation_Report**: Báo cáo gồm Exact Match của B04, cân bằng dòng của C02, Handoff_Check và Verdict.
- **Verdict**: Một trong `PASS`, `FAIL`, `NO_RUN`.
- **Report_Writer**: Thành phần ghi Reconciliation_Report ra `data/reports/`.
- **E2E_Test**: Tệp `tests/e2e/test_ocr_to_etl_flow.py`.
- **Raw_Zone**: Thư mục `data/raw/`, gồm `data/raw/b04_images/` và `data/raw/c02_sources/`.
- **Path_Guard**: Thành phần chặn mọi thao tác ghi vào Raw_Zone.
- **Layer**: Một trong 4 tầng `domain`, `application`, `infrastructure`, `presentation` dưới `src/`.

## Requirements

### Requirement 1: Hợp đồng dữ liệu B04 sang C02

**User Story:** Là nhân viên dữ liệu, tôi muốn đầu ra của B04 khớp chính xác với đầu vào của C02, để ETL đọc được mọi hóa đơn đã duyệt mà không cần sửa tay.

#### Acceptance Criteria

1. THE CSV_Exporter SHALL ghi Invoice_CSV với dòng tiêu đề và đúng 5 cột theo thứ tự `doc_id`, `invoice_no`, `date`, `vendor`, `total_vnd`, mã hóa UTF-8.
2. THE CSV_Exporter SHALL ghi `date` theo định dạng `YYYY-MM-DD` và `total_vnd` là số nguyên không âm, không có dấu phân cách hàng nghìn.
3. THE Integration_System SHALL cung cấp `configs/schemas/ocr_source.yaml` ánh xạ `txn_id` từ `invoice_no`, `date` từ `date`, `unit_vnd` từ `total_vnd`, với các hằng số `branch_id = SRC_OCR`, `sku = OCR_INVOICE`, `qty = 1`, `date_formats = ["%Y-%m-%d"]` và `unit_scale = 1`.
4. THE Integration_System SHALL khai báo trong `ocr_source.yaml` danh sách `required_columns` bằng đúng 5 cột của Invoice_CSV.
5. WHERE Invoice_CSV bắt đầu bằng dấu BOM UTF-8, THE Source_Reader SHALL đọc đúng tên cột và giá trị.
6. WHEN Invoice_CSV chứa `vendor` có chữ tiếng Việt có dấu, dấu phẩy hoặc dấu nháy kép, THE Source_Reader SHALL đọc lại đúng giá trị `vendor` đã ghi.
7. IF Invoice_CSV thiếu một cột trong `required_columns`, THEN THE Source_Reader SHALL báo lỗi `SourceSchemaError` nêu các cột thiếu, và THE Integration_System SHALL không nạp bất kỳ dòng nào.
8. THE Integration_System SHALL đặt Invoice_CSV ở `data/processed/` và SHALL NOT ghi tệp đó vào Raw_Zone.
9. IF `products.csv` không chứa SKU `OCR_INVOICE`, THEN THE Handoff_Service SHALL báo trong kết quả Preflight rằng thiếu SKU `OCR_INVOICE`.

### Requirement 2: Khởi tạo PostgreSQL bằng Docker Compose

**User Story:** Là lập trình viên, tôi muốn một lệnh để có PostgreSQL với đủ schema, để chạy ứng dụng và kiểm thử trên cùng một môi trường.

#### Acceptance Criteria

1. THE Compose_File SHALL định nghĩa một dịch vụ PostgreSQL phiên bản 16 với kiểm tra sức khỏe bằng `pg_isready` và một volume có tên để lưu dữ liệu.
2. THE Compose_File SHALL lấy tên người dùng, mật khẩu, tên cơ sở dữ liệu và cổng từ biến môi trường, và SHALL NOT chứa mật khẩu viết sẵn.
3. THE Integration_System SHALL cung cấp `.env.example` liệt kê mọi biến môi trường cần thiết với giá trị minh họa, và SHALL liệt kê `.env` trong `.gitignore`.
4. THE Compose_File SHALL gắn cổng của PostgreSQL vào địa chỉ `127.0.0.1` của máy chủ.
5. WHEN container PostgreSQL khởi tạo lần đầu với volume trống, THE Compose_File SHALL áp dụng Schema_File tự động, gắn ở chế độ chỉ đọc.
6. WHEN container PostgreSQL khởi tạo lần đầu, THE Compose_File SHALL tạo thêm một cơ sở dữ liệu riêng cho kiểm thử tên `ocr_etl_test`.
7. WHEN Schema_Applier được chạy với DSN hợp lệ, THE Schema_Applier SHALL áp dụng Schema_File lên cơ sở dữ liệu đó và in danh sách schema đã có.
8. IF Schema_Applier không kết nối được cơ sở dữ liệu, THEN THE Schema_Applier SHALL thoát với mã khác `0` và in nguyên nhân.

### Requirement 3: Schema PostgreSQL đủ 3 schema

**User Story:** Là nhân viên dữ liệu, tôi muốn một tệp DDL duy nhất tạo cả ba vùng dữ liệu với đúng ràng buộc, để dữ liệu nhất quán giữa hai phân hệ.

#### Acceptance Criteria

1. THE Schema_File SHALL định nghĩa ba schema `b04_ocr`, `c02_staging` và `c02_clean`.
2. THE Schema_File SHALL định nghĩa 9 bảng: `b04_ocr.images`, `b04_ocr.labels`, `b04_ocr.extraction`, `b04_ocr.corrections`, `c02_staging.staging_transactions`, `c02_clean.products`, `c02_clean.clean_transactions`, `c02_clean.rejects`, `c02_clean.run_log`.
3. THE Schema_File SHALL khai báo cột `raw` của `c02_clean.rejects` và cột `raw_payload` của `c02_staging.staging_transactions` kiểu `JSONB`.
4. THE Schema_File SHALL khai báo khóa chính `(branch_id, txn_id)` cho `c02_clean.clean_transactions`.
5. THE Schema_File SHALL khai báo ràng buộc `CHECK` cân bằng cho `c02_clean.run_log` khi `status = 'SUCCESS'`.
6. WHEN Schema_File được áp dụng nhiều lần liên tiếp, THE Integration_System SHALL hoàn tất mỗi lần mà không báo lỗi và không làm mất hoặc đổi dữ liệu đã có.
7. THE Schema_File SHALL tạo các đối tượng theo thứ tự thỏa mọi khóa ngoại.
8. THE Integration_System SHALL NOT dùng SQLite.

### Requirement 4: Ứng dụng Streamlit hợp nhất

**User Story:** Là nhân viên vận hành, tôi muốn làm toàn bộ quy trình trong một ứng dụng web, để không phải chuyển giữa nhiều công cụ.

#### Acceptance Criteria

1. WHEN Unified_App khởi động, THE Unified_App SHALL hiển thị ba tab theo thứ tự `B04 Review`, `C02 ETL & Rejects` và `Báo cáo đối soát`.
2. WHEN người dùng mở tab `B04 Review`, THE Unified_App SHALL hiển thị trang hiệu chỉnh hóa đơn của B04.
3. WHEN người dùng mở tab `C02 ETL & Rejects`, THE Unified_App SHALL hiển thị kết quả Preflight, nút chạy ETL, bốn bộ đếm của lần chạy và bảng dòng bị cách ly.
4. IF Preflight báo Invoice_CSV chưa có, thiếu cột hoặc thiếu SKU `OCR_INVOICE`, THEN THE Unified_App SHALL hiển thị cảnh báo nêu nguyên nhân ngay trong tab `C02 ETL & Rejects`.
5. WHEN lần chạy ETL gần nhất có dòng bị cách ly, THE Unified_App SHALL hiển thị bảng gồm `source`, `row_no`, `reason` và nội dung `raw`, có thể lọc theo `reason`.
6. WHEN người dùng mở tab `Báo cáo đối soát`, THE Unified_App SHALL hiển thị Exact Match của B04 tách nhóm `clear` và `hard`, cân bằng dòng của C02, Handoff_Check và Verdict.
7. IF chưa có lần chạy ETL thành công nào, THEN THE Unified_App SHALL hiển thị thông báo chưa có dữ liệu thay vì lỗi, trong tab `Báo cáo đối soát`.
8. IF báo cáo cho thấy `input_count` khác `accepted + rejected + duplicates`, THEN THE Unified_App SHALL hiển thị trạng thái lỗi và không hiển thị Verdict `PASS`.
9. IF một use case trả lỗi nghiệp vụ, THEN THE Unified_App SHALL hiển thị thông báo lỗi và tiếp tục hoạt động.
10. THE Unified_App SHALL nhận mọi dữ liệu từ các đối tượng dịch vụ của tầng `application` và SHALL NOT truy vấn cơ sở dữ liệu hay xử lý logic làm sạch trực tiếp.
11. WHEN người dùng bấm nút ghi báo cáo trong tab `Báo cáo đối soát`, THE Unified_App SHALL gọi Handoff_Service ghi Reconciliation_Report vào `data/reports/`.

### Requirement 5: Quy tắc đối soát B04 và C02

**User Story:** Là quản lý, tôi muốn biết toàn bộ hóa đơn đã duyệt đều vào được cơ sở dữ liệu sạch, để nghiệm thu pipeline.

#### Acceptance Criteria

1. WHEN báo cáo được yêu cầu, THE Handoff_Service SHALL so số dòng của Invoice_CSV với số dòng `staging` của lần chạy ETL đang xét có `source_file = ocr_invoices.csv`.
2. IF hai số đó bằng nhau, THEN THE Handoff_Service SHALL đặt Handoff_State là `MATCH`.
3. IF hai số đó khác nhau, THEN THE Handoff_Service SHALL đặt Handoff_State là `MISMATCH` và ghi cả hai số trong báo cáo.
4. IF lần chạy ETL đang xét không có dòng `staging` nào từ Invoice_CSV, THEN THE Handoff_Service SHALL đặt Handoff_State là `NOT_RUN`.
5. IF chưa có lần chạy ETL thành công nào, THEN THE Handoff_Service SHALL đặt Verdict là `NO_RUN`.
6. WHEN lần chạy ETL có Run_Status `SUCCESS`, cân bằng dòng đúng và Handoff_State khác `MISMATCH`, THE Handoff_Service SHALL đặt Verdict là `PASS`.
7. IF lần chạy ETL có Run_Status `FAILED`, mất cân bằng dòng hoặc Handoff_State là `MISMATCH`, THEN THE Handoff_Service SHALL đặt Verdict là `FAIL`.
8. THE Handoff_Service SHALL báo Exact Match của B04 riêng với Verdict và SHALL NOT dùng Exact Match để quyết định Verdict.
9. WHEN Preflight được yêu cầu, THE Handoff_Service SHALL trả về trạng thái tồn tại của Invoice_CSV, số dòng, danh sách cột thiếu và việc có SKU `OCR_INVOICE` trong `products.csv`.
10. WHEN việc ghi báo cáo được yêu cầu, THE Report_Writer SHALL ghi tệp `JSON` và `Markdown` tên `integration_<run_id>` vào `data/reports/`.
11. WHEN báo cáo đối soát được lập, THE Handoff_Service SHALL không ghi vào cơ sở dữ liệu và không ghi tệp nào, trừ khi việc ghi báo cáo được yêu cầu.

### Requirement 6: Kịch bản kiểm thử đầu cuối

**User Story:** Là người nghiệm thu, tôi muốn một kịch bản tự động chạy toàn bộ luồng từ ảnh đến cơ sở dữ liệu sạch, để tin rằng hai phân hệ ghép đúng.

#### Acceptance Criteria

1. WHEN E2E_Test chạy, THE E2E_Test SHALL thực hiện đủ các bước: sinh ảnh hóa đơn giả lập, tiếp nhận ảnh, OCR và trích xuất, hiệu chỉnh trường sai, xuất Invoice_CSV, chạy ETL và đọc kết quả từ PostgreSQL.
2. THE E2E_Test SHALL dùng một cơ sở dữ liệu kiểm thử riêng và đưa cơ sở dữ liệu về trạng thái trống cùng schema đầy đủ trước mỗi bài.
3. WHEN các hóa đơn được hiệu chỉnh đủ 4 trường hợp lệ và ETL chạy xong, THE E2E_Test SHALL khẳng định `c02_clean.clean_transactions` có đúng một dòng `SRC_OCR` cho mỗi hóa đơn trong Invoice_CSV, với `txn_id`, `date` và `unit_vnd` khớp `invoice_no`, `date` và `total_vnd` của CSV.
4. WHEN một hóa đơn không đủ 4 trường hợp lệ, THE E2E_Test SHALL khẳng định hóa đơn đó không có trong Invoice_CSV và không có trong `c02_clean.clean_transactions`.
5. WHEN ETL chạy xong trên Invoice_CSV hợp lệ, THE E2E_Test SHALL khẳng định `run_log` có `status = 'SUCCESS'`, `input_count = accepted + rejected + duplicates` và không có dòng `rejects` nào từ Invoice_CSV.
6. WHEN quy trình xuất CSV và ETL được chạy lần hai trên cùng dữ liệu, THE E2E_Test SHALL khẳng định Invoice_CSV giống hệt về nội dung byte, Run_ID giống lần đầu, và số dòng cùng nội dung của `staging_transactions`, `rejects`, `clean_transactions`, `run_log` không đổi.
7. WHEN một giá trị `total_vnd` được hiệu chỉnh lại sau khi ETL đã nạp và Invoice_CSV được xuất lại, THE E2E_Test SHALL khẳng định lần ETL kế tiếp ghi một dòng `rejects` với `reason = 'CONFLICT_KEY'` cho hóa đơn đó và giữ nguyên dòng `clean_transactions` cũ.
8. THE E2E_Test SHALL khẳng định mã băm của mọi tệp dưới Raw_Zone không đổi trong suốt kịch bản, tính từ sau khi dữ liệu mẫu được tạo.
9. WHEN báo cáo đối soát được lập sau lần chạy ETL thành công, THE E2E_Test SHALL khẳng định Verdict là `PASS` và Handoff_State là `MATCH`.
10. IF Tesseract không có trên máy, THEN THE E2E_Test SHALL bỏ qua biến thể OCR thật và vẫn chạy biến thể dùng bộ OCR giả lập.
11. IF cơ sở dữ liệu kiểm thử không có (biến môi trường `C02_TEST_DSN` hoặc `B04_TEST_DSN` chưa đặt), THEN THE E2E_Test SHALL bỏ qua toàn bộ bài thay vì báo lỗi.

### Requirement 7: Kiến trúc, an toàn dữ liệu và bàn giao

**User Story:** Là lập trình viên, tôi muốn phần tích hợp tuân thủ các quy tắc của dự án, để không phá vỡ kiến trúc đã chốt.

#### Acceptance Criteria

1. THE Integration_System SHALL giữ hướng phụ thuộc `presentation` đến `application` đến `domain`, và `infrastructure` đến `domain`.
2. THE Integration_System SHALL giữ các mô-đun dưới `src/domain/integration/` không import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `streamlit` và không thực hiện I/O.
3. THE Integration_System SHALL giữ các mô-đun dưới `src/application/integration/` không chứa câu lệnh SQL và không import `streamlit`.
4. THE Integration_System SHALL giữ `src/presentation/ui/app.py` và các trang giao diện chỉ gọi `application/` và `bootstrap`, không import `psycopg` hay lớp trong `src/infrastructure/`.
5. THE Integration_System SHALL ghi mọi tệp đầu ra vào `data/processed/` hoặc `data/reports/`, và Path_Guard SHALL từ chối mọi thao tác ghi vào Raw_Zone.
6. THE Integration_System SHALL chỉ dùng dữ liệu giả lập trong ứng dụng mẫu, bài kiểm thử và tài liệu hướng dẫn.
7. WHEN một task thay đổi logic được hoàn tất, THE Integration_System SHALL có toàn bộ bài `pytest` đang tồn tại ở trạng thái pass.
8. WHEN một phiên làm việc kết thúc, THE Integration_System SHALL có `.ai-context.md` được cập nhật với việc đã làm, trạng thái và việc tiếp theo.
9. THE Integration_System SHALL có `README.md` hướng dẫn các bước: tạo `.env`, `docker compose up`, áp dụng schema, sinh dữ liệu mẫu, chạy B04, chạy ETL, mở Unified_App và chạy `pytest`.

## Ánh xạ yêu cầu và phạm vi

| Phạm vi trong đề bài | Yêu cầu | Kiểm chứng chính |
| :--- | :--- | :--- |
| Data Contract `ocr_invoices.csv` sang `ocr_source.yaml` | Requirement 1 | `tests/integration/test_handoff_contract.py` |
| `docker-compose.yml` và `schema.sql` đủ 3 schema | Requirement 2, 3 | `tests/unit/test_compose_file.py`, `tests/integration/test_full_schema.py` |
| Streamlit `app.py` 3 tab | Requirement 4, 5 | `tests/unit/test_app.py`, `tests/unit/test_page_reconciliation.py` |
| E2E ảnh, hiệu chỉnh, CSV, ETL, PostgreSQL, chạy lại | Requirement 6 | `tests/e2e/test_ocr_to_etl_flow.py` |
| Kiến trúc, an toàn dữ liệu, bàn giao | Requirement 7 | `tests/unit/test_architecture.py`, `.ai-context.md`, `README.md` |
