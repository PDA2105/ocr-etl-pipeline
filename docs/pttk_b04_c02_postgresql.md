# TÀI LIỆU PHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG (SRS & SDD)
**Tên đề tài:** Xây dựng hệ thống tự động hóa trích xuất thông tin hóa đơn bằng OCR và quy trình làm sạch, tích hợp dữ liệu (ETL) đa nguồn  
**Tên tiếng Anh:** *Automated Invoice Information Extraction Using OCR and Multi-Source Data Integration Pipeline*  
**Tên repository:** `ocr-etl-pipeline`  
**Quy mô:** 2 sinh viên | **Thời gian:** 4 tuần (20 ngày làm việc)  
**Công nghệ lõi:** Python, OpenCV/Pillow, Tesseract OCR (local), pandas, PostgreSQL (Docker), Streamlit, pytest, Git  

---

## 1. Mục đích & Mục tiêu dự án

### 1.1. Bối cảnh và vấn đề cần giải quyết
Doanh nghiệp bán lẻ tiếp nhận dữ liệu chứng từ và giao dịch từ nhiều nguồn (ảnh hóa đơn giấy/chứng từ nhập hàng và các tệp `CSV`/`XLSX` từ nhiều chi nhánh hoặc nhiều kênh bán hàng như quầy POS, file Excel kế toán, kênh online):
* **Nỗi đau ở khâu chứng từ ảnh (B04):** Nhân viên phải đọc ảnh và gõ tay 4 trường (`Số hóa đơn`, `Ngày`, `Tên đơn vị`, `Tổng tiền VND`), tốn thời gian và dễ nhầm chữ số.
* **Nỗi đau ở khâu tổng hợp dữ liệu (C02):** Các nguồn gửi về đặt tên cột, định dạng ngày và quy ước giá khác nhau; phát sinh dòng thiếu, giá âm, mã sản phẩm lạ, trùng lặp hoặc xung đột cùng khóa giao dịch.

### 1.2. Mục đích cốt lõi
Xây dựng **pipeline tự động hóa end-to-end (OCR-to-ETL Pipeline)** chạy **local 100% (không phụ thuộc API trả phí, đảm bảo tái lập kết quả)** nhằm chuyển đổi dữ liệu thô đa nguồn thành cơ sở dữ liệu PostgreSQL sạch, chuẩn hóa, có thể kiểm chứng và đối soát độc lập.

### 1.3. Mục tiêu đo lường được
1. **Số hóa chứng từ có kiểm duyệt (B04):** Tiền xử lý ảnh, chạy Tesseract OCR cục bộ, bóc tách 4 trường bằng Regex và cung cấp giao diện *Human-in-the-loop* để nhân viên kiểm tra, sửa lỗi (lưu vết `before`/`after`).
2. **Làm sạch & hợp nhất đa nguồn (C02):** Ánh xạ schema qua hợp đồng dữ liệu (*YAML data contract*), chuẩn hóa ngày về ISO `YYYY-MM-DD`, cách ly toàn bộ dòng lỗi vào bảng `rejects` (lưu dòng gốc dạng `JSONB`).
3. **Toàn vẹn dữ liệu & Lũy đẳng (Idempotency):** Nạp nguyên tử bằng PostgreSQL `TRANSACTION`, khóa ghép `(branch_id, txn_id)`. Chạy lặp lại pipeline trên cùng bộ tệp và cấu hình cho ra kết quả giống hệt, không nhân đôi dữ liệu.
4. **Đánh giá & Đối soát minh bạch:** Báo cáo *Exact Match* từng trường tách riêng ảnh rõ/khó (B04) và kiểm tra cân bằng số dòng ở C02:
$$\text{input\_count} = \text{accepted} + \text{rejected} + \text{duplicates}$$

---

## 2. Phạm vi dự án (Project Scope)

### 2.1. Trong phạm vi (In-Scope)
* **Phân hệ B04 – OCR Hóa đơn:**
  * Tiếp nhận ảnh `PNG`/`JPG`, kiểm tra lỗi tệp hỏng, lưu ảnh gốc bất biến trong `data/raw/b04_images/`.
  * Tiền xử lý ảnh (xám, nhị phân hóa, xoay nhẹ), lưu cấu hình, không ghi đè ảnh gốc.
  * Chạy Tesseract OCR lưu văn bản thô; trích xuất 4 trường: `invoice_no`, `date`, `vendor`, `total_vnd`.
  * Kiểm tra định dạng (ngày hợp lệ, tiền nguyên $\ge 0$, mã HĐ không rỗng); không tự điền giá trị thiếu.
  * Giao diện Streamlit xem ảnh đối chiếu, hiệu chỉnh, lưu vết `before`/`after` và xuất `ocr_invoices.csv` (UTF-8).
  * Đánh giá *Exact Match* trên tập ảnh `test` đã khóa (ít nhất 15 ảnh không trùng bản gốc với tập `dev`).
* **Phân hệ C02 – ETL Pipeline:**
  * Đọc đa nguồn: `ocr_invoices.csv` từ B04 + các tệp `CSV`/`XLSX` từ các chi nhánh/kênh khác theo `configs/schemas/*.yaml`.
  * Tách 3 vùng dữ liệu rõ ràng: `raw` (bất biến), `staging` (chuẩn hóa schema & ngày ISO), `clean` (bảng sạch hợp nhất).
  * Kiểm tra ràng buộc: khóa `(branch_id, txn_id)`, số lượng $> 0$, đơn giá $\ge 0$, mã sản phẩm tồn tại trong `products`.
  * Phân loại trùng lặp: loại bỏ trùng chính xác; cách ly dòng cùng khóa nhưng khác nội dung (`CONFLICT_KEY`).
  * Nạp nguyên tử vào PostgreSQL, đảm bảo chạy lại không nhân đôi.
  * Báo cáo thống kê chất lượng, lỗi theo nguồn và đối soát cân bằng đầu vào/đầu ra.

### 2.2. Ngoài phạm vi (Out-of-Scope)
* Không sử dụng hóa đơn thật, dữ liệu khách hàng thật hoặc thông tin bí mật chưa được phép. Chỉ dùng bộ 40 ảnh giả lập có chữ *"MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN"*.
* Không xác thực thuế, giá trị pháp lý hóa đơn, chữ viết tay hay đa mẫu tùy ý ngoài 2 mẫu quy định.
* Không huấn luyện Deep Learning từ đầu, không triển khai Cloud, Airflow, Spark hay xử lý *real-time streaming*.

---

## 3. Đối tượng sử dụng (Actors)

| Đối tượng | Vai trò | Tác vụ chính |
| :--- | :--- | :--- |
| **Nhân viên nhập liệu** | Vận hành B04 | Tải ảnh hóa đơn, xem kết quả OCR, hiệu chỉnh trường lỗi, xác nhận xuất CSV. |
| **Người cung cấp dữ liệu** | Nguồn đầu vào C02 | Gửi tệp giao dịch (`CSV`/`XLSX`) theo đúng hợp đồng schema. |
| **Nhân viên dữ liệu** | Vận hành C02 | Kích hoạt ETL pipeline, theo dõi `run_log`, xem `rejects` để phản hồi lỗi. |
| **Quản lý / Người hướng dẫn** | Kiểm soát & nghiệm thu | Xem báo cáo *Exact Match* (B04), cân bằng dòng (C02) và đối soát kết quả. |

---

## 4. Kiến trúc hệ thống (Layered Architecture & End-to-End Flow)

### 4.1. Sơ đồ luồng tổng thể (End-to-End Pipeline)

```mermaid
flowchart TB
    subgraph INPUT["1. ĐẦU VÀO BẤT BIẾN (data/raw/)"]
        A1[("40 Ảnh hóa đơn mẫu<br/>PNG / JPG")]
        A2[("Tệp bán hàng chi nhánh<br/>branch_a.csv / branch_b.xlsx")]
        A3[("Danh mục chuẩn<br/>products.csv")]
    end

    subgraph B04["2. PHÂN HỆ B04: OCR & TRÍCH XUẤT"]
        P1["Tiền xử lý ảnh<br/>(OpenCV / Pillow)"]
        P2["Tesseract OCR<br/>(Lưu raw text)"]
        P3["Regex Parser<br/>(4 trường chuẩn)"]
        P4["Domain Rules Validator"]
        UI1["Streamlit Review UI<br/>(Human-in-the-loop)"]
        OUT_B04[("data/processed/<br/>ocr_invoices.csv")]
    end

    subgraph C02["3. PHÂN HỆ C02: ETL PIPELINE"]
        RAW["Vùng RAW<br/>(Đếm dòng, check schema)"]
        STG["Vùng STAGING<br/>(YAML map, ISO YYYY-MM-DD)"]
        VAL["Data Quality Rules<br/>(Check qty, price, SKU)"]
        DEDUP["Dedup & Conflict<br/>(Exact dup vs CONFLICT_KEY)"]
        LOAD["Atomic Loader<br/>(PostgreSQL Transaction)"]
    end

    subgraph PG["4. POSTGRESQL (3 SCHEMAS)"]
        S1[("Schema: b04_ocr<br/>images, labels,<br/>extraction, corrections")]
        S2[("Schema: c02_staging<br/>staging_transactions")]
        S3[("Schema: c02_clean<br/>products, clean_transactions,<br/>rejects (JSONB), run_log")]
    end

    A1 --> P1 --> P2 --> P3 --> P4 --> UI1
    UI1 --> S1
    UI1 --> OUT_B04

    OUT_B04 --> RAW
    A2 --> RAW
    A3 --> VAL

    RAW --> STG --> S2 --> VAL --> DEDUP
    DEDUP -- "Hợp lệ" --> LOAD --> S3
    DEDUP -- "Xung đột" --> S3
    VAL -- "Sai miền / Thiếu SKU" --> S3
```

### 4.2. Cấu trúc thư mục chuẩn 4 tầng (Clean / Layered Architecture)
Luồng phụ thuộc đi **một chiều**: `presentation/` $\rightarrow$ `application/` $\rightarrow$ `domain/` $\leftarrow$ `infrastructure/`.

```text
ocr-etl-pipeline/
├── .agent/rules/                      # Quy tắc chung cho Antigravity & Kiro
├── .kiro/specs/                       # 3 bộ Spec trong Kiro IDE
│   ├── 01-b04-ocr-pipeline/
│   ├── 02-c02-etl-pipeline/
│   └── 03-integration-and-report/
├── docs/                              # Tài liệu SRS/SDD, kế hoạch, báo cáo
├── configs/
│   ├── settings.yaml                  # Đường dẫn data, tham số tiền xử lý ảnh
│   └── schemas/                       # YAML Data Contract cho từng nguồn C02
│       ├── ocr_source.yaml
│       ├── branch_a.yaml
│       └── branch_b.yaml
├── data/
│   ├── raw/                           # BẤT BIẾN — Cấm ghi đè
│   │   ├── b04_images/                # Ảnh gốc (dev/ và test/)
│   │   ├── b04_labels.csv             # Nhãn chuẩn
│   │   └── c02_sources/               # branch_a.csv, branch_b.xlsx, products.csv
│   ├── processed/
│   │   ├── b04_preprocessed/          # Ảnh sau xử lý
│   │   └── ocr_invoices.csv           # Điểm nối B04 -> C02
│   └── reports/                       # Báo cáo Exact Match & cân bằng dòng
├── src/
│   ├── domain/                        # TẦNG 1: Nghiệp vụ thuần (không import DB/UI/OpenCV)
│   │   ├── b04_ocr/
│   │   │   ├── models.py
│   │   │   └── rules.py
│   │   └── c02_etl/
│   │       ├── models.py
│   │       └── rules.py
│   ├── application/                   # TẦNG 2: Điều phối Use Cases / Pipeline
│   │   ├── b04_ocr/
│   │   │   ├── extract_invoice.py
│   │   │   ├── review_invoice.py
│   │   │   └── evaluate_ocr.py
│   │   └── c02_etl/
│   │       ├── run_etl_pipeline.py
│   │       └── generate_quality_report.py
│   ├── infrastructure/                # TẦNG 3: Kỹ thuật chi tiết (OCR, File I/O, PostgreSQL)
│   │   ├── ocr/
│   │   │   ├── image_preprocessor.py
│   │   │   ├── tesseract_client.py
│   │   │   └── regex_parser.py
│   │   ├── etl/
│   │   │   ├── file_readers.py
│   │   │   └── schema_mapper.py
│   │   └── persistence/
│   │       ├── schema.sql             # DDL PostgreSQL (3 schemas)
│   │       ├── postgres_db.py         # psycopg v3 / SQLAlchemy 2.0 + Transaction
│   │       ├── ocr_repository.py
│   │       └── etl_repository.py
│   └── presentation/                  # TẦNG 4: Giao diện & CLI
│       ├── ui/
│       │   ├── app.py
│       │   ├── page_b04_review.py
│       │   └── page_c02_etl.py
│       └── cli/
│           ├── run_b04_batch.py
│           └── run_c02_pipeline.py
├── scripts/                           # Script sinh dữ liệu mẫu
├── tests/
│   ├── unit/
│   ├── integration/                   # TC01–TC16 của B04 & TC01–TC16 của C02
│   └── e2e/
├── docker-compose.yml                 # Khởi tạo PostgreSQL
├── AGENTS.md                          # Tệp quy tắc gốc đồng bộ cho AI Agents
├── .ai-context.md                     # Bàn giao ngữ cảnh giữa Kiro & Antigravity
├── requirements.txt
└── README.md
```

---

## 5. Thiết kế Cơ sở dữ liệu (PostgreSQL – 3 Schemas)

Sử dụng **PostgreSQL** thay vì SQLite để hỗ trợ ghi đồng thời (MVCC), lưu vết dữ liệu lỗi dạng `JSONB`, phân tách rõ vùng dữ liệu bằng `SCHEMA`, và dễ dàng scale (Table Partitioning theo tháng/năm khi dữ liệu lớn).

```mermaid
erDiagram
    IMAGES ||--o| LABELS : "có nhãn chuẩn"
    IMAGES ||--o{ EXTRACTION : "sinh kết quả"
    IMAGES ||--o{ CORRECTIONS : "lưu vết sửa"
    PRODUCTS ||--o{ CLEAN_TRANSACTIONS : "tham chiếu SKU"
    RUN_LOG ||--o{ CLEAN_TRANSACTIONS : "nạp bởi"
    RUN_LOG ||--o{ REJECTS : "ghi nhận lỗi ở"
    RUN_LOG ||--o{ STAGING_TRANSACTIONS : "tạm lưu ở"
```

---

## 6. Từ điển Dữ liệu (Data Dictionary)

### 6.1. Schema `b04_ocr` (Phân hệ OCR Hóa đơn)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`b04_ocr.images`** | `doc_id` | `TEXT` | `PK, NOT NULL` | Mã định danh duy nhất cho mỗi ảnh chứng từ (VD: `INV-001`) |
| | `path` | `TEXT` | `NOT NULL` | Đường dẫn ảnh gốc trong thư mục bất biến `data/raw/b04_images/` |
| | `template_id` | `TEXT` | `NOT NULL` | Mẫu hóa đơn (`TPL1`, `TPL2`) |
| | `split_set` | `TEXT` | `CHECK IN ('dev','test')` | Tập dữ liệu phát triển hoặc kiểm thử |
| | `quality_type` | `TEXT` | `CHECK IN ('clear','hard')` | Phân loại ảnh rõ hay ảnh khó (nghiêng/mờ nhẹ) |
| **`b04_ocr.labels`** | `doc_id` | `TEXT` | `PK, FK` | Tham chiếu `b04_ocr.images(doc_id)` |
| | `invoice_no` | `TEXT` | `NOT NULL` | Số hóa đơn chuẩn để đo Exact Match |
| | `date` | `DATE` | `NOT NULL` | Ngày chuẩn ISO `YYYY-MM-DD` |
| | `vendor` | `TEXT` | `NOT NULL` | Tên đơn vị phát hành |
| | `total_vnd` | `BIGINT` | `CHECK (total_vnd >= 0)` | Tổng tiền nguyên không âm (VND) |
| **`b04_ocr.extraction`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `doc_id` | `TEXT` | `FK, NOT NULL` | Tham chiếu `b04_ocr.images(doc_id)` |
| | `field` | `TEXT` | `CHECK IN ('invoice_no','date','vendor','total_vnd')` | Tên trường trích xuất |
| | `raw` | `TEXT` | `NULL` | Chuỗi văn bản thô từ Tesseract OCR |
| | `normalized` | `TEXT` | `NULL` | Giá trị sau chuẩn hóa |
| | `needs_review` | `BOOLEAN` | `NOT NULL` | `TRUE` nếu rỗng/lỗi định dạng, `FALSE` nếu đạt |
| **`b04_ocr.corrections`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `doc_id` | `TEXT` | `FK, NOT NULL` | Tham chiếu `b04_ocr.images(doc_id)` |
| | `field` | `TEXT` | `NOT NULL` | Tên trường được nhân viên chỉnh sửa |
| | `before_val` | `TEXT` | `NULL` | Giá trị cũ trước khi sửa |
| | `after_val` | `TEXT` | `NOT NULL` | Giá trị mới sau khi xác nhận |
| | `edited_at` | `TIMESTAMPTZ` | `DEFAULT NOW()` | Thời điểm chỉnh sửa |

### 6.2. Schema `c02_staging` (Vùng trung gian ETL)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`c02_staging.staging_transactions`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `run_id` | `TEXT` | `NOT NULL` | Mã lần chạy pipeline |
| | `source_file` | `TEXT` | `NOT NULL` | Tên tệp nguồn |
| | `row_no` | `INT` | `NOT NULL` | Số thứ tự dòng trong tệp nguồn |
| | `branch_id` | `TEXT` | `NULL` | Mã chi nhánh / nguồn sau ánh xạ |
| | `txn_id` | `TEXT` | `NULL` | Mã giao dịch sau ánh xạ |
| | `date_raw` | `TEXT` | `NULL` | Chuỗi ngày trước khi chuyển đổi ISO |
| | `sku` | `TEXT` | `NULL` | Mã sản phẩm |
| | `qty_raw` | `TEXT` | `NULL` | Số lượng dạng thô |
| | `unit_vnd_raw` | `TEXT` | `NULL` | Đơn giá dạng thô |
| | `raw_payload` | `JSONB` | `NOT NULL` | Toàn bộ nội dung dòng gốc từ tệp nguồn |

### 6.3. Schema `c02_clean` (Vùng dữ liệu sạch, cách ly & nhật ký)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`c02_clean.products`** | `sku` | `TEXT` | `PK, NOT NULL` | Mã sản phẩm chuẩn |
| | `name` | `TEXT` | `NOT NULL` | Tên sản phẩm |
| **`c02_clean.clean_transactions`** | `branch_id` | `TEXT` | `PK (1/2), NOT NULL` | Mã chi nhánh hoặc nguồn (`SRC_A`, `SRC_B`, `SRC_OCR`) |
| | `txn_id` | `TEXT` | `PK (2/2), NOT NULL` | Mã giao dịch (kết hợp `branch_id` thành khóa duy nhất) |
| | `date` | `DATE` | `NOT NULL` | Ngày chuẩn ISO `YYYY-MM-DD` |
| | `sku` | `TEXT` | `FK, NOT NULL` | Tham chiếu `c02_clean.products(sku)` |
| | `qty` | `INT` | `CHECK (qty > 0)` | Số lượng nguyên dương |
| | `unit_vnd` | `BIGINT` | `CHECK (unit_vnd >= 0)` | Đơn giá VND nguyên không âm |
| | `source_file` | `TEXT` | `NOT NULL` | Tên tệp nguồn lưu vết |
| | `run_id` | `TEXT` | `FK, NOT NULL` | Tham chiếu `c02_clean.run_log(run_id)` |
| **`c02_clean.rejects`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `run_id` | `TEXT` | `FK, NOT NULL` | Tham chiếu `c02_clean.run_log(run_id)` |
| | `source` | `TEXT` | `NOT NULL` | Tên tệp nguồn phát sinh lỗi |
| | `row_no` | `INT` | `NOT NULL` | Số thứ tự dòng lỗi |
| | `reason` | `TEXT` | `NOT NULL` | Mã lỗi (`INVALID_PRICE`, `BAD_DATE`, `UNKNOWN_SKU`, `CONFLICT_KEY`...) |
| | `raw` | `JSONB` | `NOT NULL` | Nội dung dòng gốc dạng JSONB để dễ truy vấn/phản hồi nguồn |
| **`c02_clean.run_log`** | `run_id` | `TEXT` | `PK, NOT NULL` | Định danh duy nhất cho lần chạy pipeline |
| | `started_at` | `TIMESTAMPTZ` | `DEFAULT NOW()` | Thời điểm bắt đầu chạy |
| | `input_count` | `INT` | `NOT NULL` | Tổng số dòng đầu vào |
| | `accepted` | `INT` | `NOT NULL` | Số dòng hợp lệ nạp vào `clean_transactions` |
| | `rejected` | `INT` | `NOT NULL` | Số dòng bị cách ly vào `rejects` |
| | `duplicates` | `INT` | `NOT NULL` | Số dòng trùng lặp chính xác bị loại |
| | `status` | `TEXT` | `CHECK IN ('SUCCESS','FAILED')` | Trạng thái kết thúc lần chạy |

---

## 7. Yêu cầu chức năng & Danh mục kiểm thử bắt buộc

### 7.1. Phân hệ B04 – OCR & Trích xuất hóa đơn (`US01–US08` & `TC01–TC16`)

| Mã US | Yêu cầu chức năng | Ca kiểm thử (TC) | Điều kiện đầu vào | Kết quả mong đợi |
| :--- | :--- | :--- | :--- | :--- |
| **US01** | Tiếp nhận ảnh `PNG`/`JPG`, kiểm tra kích thước & lỗi đọc | `TC01` | Ảnh mẫu PNG hợp lệ | Đọc được |
| | | `TC02` | Tệp hỏng | Thông báo lỗi, không tạo bản ghi giả |
| **US02** | Tiền xử lý ảnh (xám/nhị phân/xoay nhẹ), lưu cấu hình | `TC03` | Ảnh nghiêng nhẹ | Tạo ảnh xử lý có thể xem |
| | | `TC04` | Ảnh gốc | Không bị ghi đè |
| **US03** | Chạy Tesseract OCR cục bộ, lưu văn bản thô | `TC05` | Ảnh rõ có `INV-001` | Văn bản chứa mã `INV-001` |
| | | `TC06` | Ảnh trắng | Không bịa nội dung |
| **US04** | Trích xuất 4 trường theo nhãn/Regex | `TC07` | Mẫu có `'Tổng tiền: 1.250.000'` | `1250000` |
| | | `TC08` | Thiếu tổng tiền | Giá trị rỗng, `needs_review = TRUE` |
| **US05** | Kiểm tra dữ liệu (ngày hợp lệ, tiền $\ge 0$, mã không rỗng) | `TC09` | `12/01/2027` | Hợp lệ |
| | | `TC10` | `31/02/2027` | Đánh dấu cần kiểm tra |
| **US06** | Xem ảnh, hiệu chỉnh thủ công, lưu vết `before`/`after` | `TC11` | Sửa `vendor` theo ảnh | Lưu đủ `before_val` và `after_val` |
| | | `TC12` | Sửa tiền thành `-1` | Từ chối lưu |
| **US07** | Xuất dữ liệu `CSV UTF-8` | `TC13` | Chứng từ đủ 4 trường hợp lệ | Xuất đúng 1 dòng |
| | | `TC14` | Thiếu ngày | Không đánh dấu hoàn tất |
| **US08** | Đánh giá *Exact Match* tách ảnh rõ và khó | `TC15` | 3/4 trường đúng | `75%` cho ảnh đó |
| | | `TC16` | Tập test không có mẫu khó | Báo giới hạn, không tuyên bố độ bền |

### 7.2. Phân hệ C02 – ETL Làm sạch & Tích hợp dữ liệu (`US01–US08` & `TC01–TC16`)

| Mã US | Yêu cầu chức năng | Ca kiểm thử (TC) | Điều kiện đầu vào | Kết quả mong đợi |
| :--- | :--- | :--- | :--- | :--- |
| **US01** | Đọc đa nguồn `CSV`/`XLSX` theo YAML contract | `TC01` | `A, B` đúng schema | Đọc đủ dòng |
| | | `TC02` | Thiếu cột bắt buộc | Báo lỗi nguồn, không nạp sai |
| **US02** | Chuẩn hóa schema, kiểu, ngày ISO `YYYY-MM-DD` | `TC03` | Nguồn A ngày `12/01/2027` | `2027-01-12` |
| | | `TC04` | Ngày không theo hợp đồng | Cách ly vào `rejects` |
| **US03** | Kiểm tra dữ liệu (khóa, `qty > 0`, `unit_vnd >= 0`, SKU) | `TC05` | `P01` hợp lệ | Giữ lại |
| | | `TC06` | SKU không có trong `products` | Cách ly |
| **US04** | Xử lý trùng chính xác và xung đột khóa | `TC07` | Hai dòng giống hệt | 1 dòng sạch, 1 dòng trùng |
| | | `TC08` | Cùng khóa khác giá | Cách ly xung đột (`CONFLICT_KEY`), không tự chọn |
| **US05** | Tích hợp & nạp nguyên tử vào PostgreSQL | `TC09` | `A,T01` và `B,T01` | Giữ đủ 2 bản ghi |
| | | `TC10` | Lỗi giữa lô nạp | `ROLLBACK`, không để dữ liệu dở dang |
| **US06** | Hồ sơ dữ liệu lỗi (`rejects` lưu `JSONB`) | `TC11` | Giá `-1` | Có lý do `INVALID_PRICE` |
| | | `TC12` | Dòng lỗi | Không nằm trong `clean_transactions` |
| **US07** | Kiểm tra chạy lại (Idempotency) | `TC13` | Chạy 2 lần cùng tệp | Kết quả giống nhau |
| | | `TC14` | Thay đổi nội dung cùng khóa | Báo xung đột theo quy tắc |
| **US08** | Báo cáo chất lượng & cân bằng dòng | `TC15` | 100 vào, 90 sạch, 8 lỗi, 2 trùng | Cân bằng (`SUCCESS`) |
| | | `TC16` | Không cân bằng | Cảnh báo (`FAILED`), không xác nhận đạt |