# TÀI LIỆU PHÂN TÍCH VÀ THIẾT KẾ HỆ THỐNG (SRS & SDD)
**Tên đề tài:** Xây dựng hệ thống tự động hóa trích xuất thông tin hóa đơn bằng OCR và quy trình làm sạch, tích hợp dữ liệu (ETL) đa nguồn  
**Tên tiếng Anh:** *Automated Invoice Information Extraction Using OCR and Multi-Source Data Integration Pipeline*  
**Tên repository:** `ocr-etl-pipeline`  
**Quy mô:** 2 sinh viên | **Thời gian:** 4 tuần (20 ngày làm việc)  
**Công nghệ lõi:** Python 3.11+, OpenCV/Pillow, Tesseract OCR (local), pandas/openpyxl, PyYAML, PostgreSQL 16 (`psycopg` v3, Docker), FastAPI/Uvicorn, Streamlit + `httpx` (Decoupled UI Client), pytest/Hypothesis, Git/GitHub Actions  

---

## 1. Mục đích & Mục tiêu dự án

### 1.1. Bối cảnh và vấn đề cần giải quyết
Doanh nghiệp bán lẻ tiếp nhận dữ liệu chứng từ và giao dịch từ nhiều nguồn (ảnh hóa đơn giấy/chứng từ nhập hàng và các tệp `CSV`/`XLSX` từ nhiều chi nhánh hoặc nhiều kênh bán hàng như quầy POS, tệp Excel kế toán, kênh online):
* **Nỗi đau ở khâu chứng từ ảnh (Phân hệ OCR):** Nhân viên phải đọc ảnh và gõ tay 4 trường (`Số hóa đơn`, `Ngày`, `Tên đơn vị`, `Tổng tiền VND`), tốn thời gian và dễ nhầm chữ số.
* **Nỗi đau ở khâu tổng hợp dữ liệu (Phân hệ ETL):** Các nguồn gửi về đặt tên cột, định dạng ngày và quy ước giá khác nhau; phát sinh dòng thiếu khóa, giá âm, mã sản phẩm lạ, trùng lặp hoặc xung đột cùng khóa giao dịch.

### 1.2. Mục đích cốt lõi
Xây dựng **pipeline tự động hóa end-to-end (OCR-to-ETL Pipeline)** theo kiến trúc **Client–Server & Backend 4 tầng**, chạy **local 100% (không phụ thuộc API trả phí, đảm bảo tái lập kết quả)** nhằm chuyển đổi dữ liệu thô đa nguồn thành cơ sở dữ liệu PostgreSQL sạch, chuẩn hóa, có thể kiểm chứng và đối soát độc lập.

### 1.3. Mục tiêu đo lường được
1. **Số hóa chứng từ có kiểm duyệt (Phân hệ OCR):** Tiền xử lý ảnh, chạy Tesseract OCR cục bộ, bóc tách 4 trường bằng Regex và cung cấp giao diện *Human-in-the-loop* (qua RESTful API & Streamlit Client) để nhân viên đối chiếu, hiệu chỉnh lỗi (lưu vết `before`/`after`, không ghi đè kết quả OCR gốc).
2. **Làm sạch & hợp nhất đa nguồn (Phân hệ ETL):** Ánh xạ schema qua hợp đồng dữ liệu (*YAML data contract*), chuẩn hóa ngày về ISO `YYYY-MM-DD`, cách ly toàn bộ dòng lỗi vào bảng `clean.rejects` (lưu dòng gốc dạng `JSONB`).
3. **Bất biến vùng Raw, Toàn vẹn dữ liệu & Lũy đẳng (Idempotency):** Bảo vệ tuyệt đối thư mục `data/raw/` qua `PathGuard`; nạp nguyên tử bằng PostgreSQL `TRANSACTION` (`ROLLBACK` khi lỗi) với khóa duy nhất `(branch_id, txn_id)`. Chạy lặp lại pipeline trên cùng bộ tệp và cấu hình cho ra kết quả giống hệt, không nhân đôi dữ liệu.
4. **Đánh giá & Đối soát minh bạch:** Báo cáo *Exact Match* từng trường tách riêng ảnh rõ/khó (`clear`/`hard`) ở phân hệ OCR và kiểm tra phương trình cân bằng số dòng ở phân hệ ETL:

$$
\text{input\_count} = \text{accepted} + \text{rejected} + \text{duplicates}
$$

---

## 2. Phạm vi dự án (Project Scope)

### 2.1. Trong phạm vi (In-Scope)
* **Phân hệ OCR – Số hóa & Trích xuất hóa đơn:**
  * Tiếp nhận ảnh `PNG`/`JPG`/`JPEG`, kiểm tra định dạng, kích thước tối thiểu và khả năng giải mã; lưu ảnh gốc bất biến trong `data/raw/ocr_images/` (`dev/` và `test/`).
  * Tiền xử lý ảnh (chuyển xám, xoay thẳng `deskew`, nhị phân hóa Otsu/Adaptive), lưu ảnh vào `data/processed/ocr_preprocessed/` kèm cấu hình `<doc_id>.preprocess.json` qua `PathGuard`, tuyệt đối không ghi đè ảnh gốc.
  * Chạy Tesseract OCR cục bộ lưu văn bản thô vào `data/processed/ocr_text/<doc_id>.txt`; trích xuất 4 trường: `invoice_no`, `date`, `vendor`, `total_vnd`.
  * Kiểm tra định dạng bằng quy tắc nghiệp vụ thuần Python (ngày có thật trên lịch chuẩn hóa về ISO `YYYY-MM-DD`, tiền nguyên `>= 0`, mã hóa đơn và tên đơn vị không rỗng); không tự điền hay suy đoán giá trị thiếu (`needs_review = TRUE`).
  * Cung cấp RESTful API (`/api/v1/ocr/*`) và giao diện Streamlit Client độc lập (`ui/`) để xem ảnh đối chiếu, hiệu chỉnh lưu vết `before`/`after` vào `ocr.corrections` và xuất `data/processed/ocr_invoices.csv` (UTF-8).
  * Đánh giá *Exact Match* trên tập ảnh `test` đã khóa (tối thiểu 15 ảnh không trùng bản gốc với tập `dev`), tách riêng nhóm `clear` và `hard`.
* **Phân hệ ETL – Làm sạch & Tích hợp dữ liệu đa nguồn:**
  * Đọc đa nguồn ở chế độ chỉ đọc: `data/processed/ocr_invoices.csv` từ phân hệ OCR + các tệp `CSV`/`XLSX` từ các chi nhánh/kênh trong `data/raw/etl_sources/` theo hợp đồng `configs/schemas/*.yaml`.
  * Tách 3 vùng dữ liệu rõ ràng: `data/raw/` (tệp gốc bất biến), schema `staging` (chuẩn hóa cột & bảo toàn `raw_payload` kiểu `JSONB`), schema `clean` (bảng giao dịch sạch hợp nhất, bảng cách ly `rejects` & nhật ký `run_log`).
  * Kiểm tra ràng buộc miền: khóa `(branch_id, txn_id)`, ngày ISO hợp lệ, số lượng `qty > 0`, đơn giá `unit_vnd >= 0`, mã sản phẩm `sku` tồn tại trong `clean.products`.
  * Phân loại trùng lặp: loại bỏ dòng trùng chính xác (`duplicates`); cách ly dòng cùng khóa nhưng khác nội dung (`CONFLICT_KEY`), không tự ý chọn một dòng.
  * Nạp nguyên tử vào PostgreSQL thông qua `psycopg` v3 trong `TRANSACTION` (`ROLLBACK` khi lỗi), đảm bảo lũy đẳng khi chạy lại.
  * Cung cấp CLI batch, RESTful API (`/api/v1/etl/*`, `/api/v1/reconciliation/*`) và báo cáo thống kê chất lượng, lỗi theo nguồn cùng đối soát liên phân hệ (`data/reports/`).

### 2.2. Ngoài phạm vi (Out-of-Scope)
* Không sử dụng hóa đơn thật, dữ liệu khách hàng thật hoặc thông tin bí mật chưa được phép. Chỉ dùng bộ ảnh giả lập có đóng dấu *"MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN"*.
* Không xác thực thuế, giá trị pháp lý hóa đơn, chữ viết tay hay đa mẫu tùy ý ngoài 2 mẫu quy định (`TPL1`, `TPL2`).
* Không sử dụng SQLite hay trộn ORM (như SQLAlchemy); không huấn luyện mô hình Deep Learning từ đầu, không triển khai Cloud, Airflow, Spark hay xử lý *real-time streaming*.

---

## 3. Đối tượng sử dụng (Actors)

| Đối tượng | Vai trò | Tác vụ chính |
| :--- | :--- | :--- |
| **Nhân viên nhập liệu** | Vận hành phân hệ OCR | Xem ảnh hóa đơn và kết quả OCR trên giao diện Web (`ui/`), hiệu chỉnh trường lỗi, xác nhận xuất `ocr_invoices.csv`. |
| **Người cung cấp dữ liệu** | Nguồn đầu vào phân hệ ETL | Gửi tệp giao dịch (`CSV`/`XLSX`) tuân thủ hợp đồng schema YAML. |
| **Nhân viên dữ liệu** | Vận hành phân hệ ETL | Kiểm tra điều kiện tiên quyết (`preflight`), kích hoạt ETL pipeline qua UI/CLI, theo dõi `run_log` và tra cứu `rejects` để phản hồi lỗi. |
| **Quản lý / Người hướng dẫn** | Kiểm soát & nghiệm thu | Xem báo cáo *Exact Match* (OCR), phương trình cân bằng dòng (ETL) và báo cáo đối soát tổng thể (`Reconciliation`). |

---

## 4. Kiến trúc hệ thống (Client–Server & Backend 4 tầng)

### 4.1. Sơ đồ luồng tổng thể (End-to-End Pipeline & Client–Server)

```mermaid
flowchart TB
    subgraph INPUT["1. ĐẦU VÀO BẤT BIẾN (data/raw/)"]
        A1[("Ảnh hóa đơn giả lập<br/>data/raw/ocr_images/{dev,test}/")]
        A2[("Tệp bán hàng chi nhánh<br/>data/raw/etl_sources/*.{csv,xlsx}")]
        A3[("Danh mục sản phẩm chuẩn<br/>data/raw/etl_sources/products.csv")]
    end

    subgraph OCR_SUB["2. PHÂN HỆ OCR (Backend)"]
        P1["ImagePreprocessor<br/>(OpenCV + PathGuard)"]
        P2["TesseractClient<br/>(Lưu raw text UTF-8)"]
        P3["RegexFieldParser<br/>(Tách 4 trường)"]
        P4["Domain OCR Rules<br/>(Chuẩn hóa & Validate)"]
        OUT_OCR[("data/processed/<br/>ocr_invoices.csv")]
    end

    subgraph ETL_SUB["3. PHÂN HỆ ETL (Backend)"]
        RAW["SourceReader & ContractLoader<br/>(Đọc CSV/XLSX theo YAML)"]
        STG["Schema Mapper<br/>(Chuẩn hóa cột & ISO YYYY-MM-DD)"]
        VAL["Domain ETL Rules<br/>(Check khóa, ngày, qty, price, SKU)"]
        DEDUP["Dedup & Conflict<br/>(Exact dup vs CONFLICT_KEY)"]
        LOAD["Atomic Loader<br/>(psycopg v3 TRANSACTION)"]
    end

    subgraph API_UI["4. GIAO TIẾP CLIENT–SERVER"]
        FAPI["FastAPI Backend (Port 8000)<br/>/health, /api/v1/{ocr,etl,reconciliation}"]
        STUI["Streamlit UI Client (ui/ - Port 8501)<br/>Chỉ gọi HTTP REST qua httpx"]
    end

    subgraph PG["5. POSTGRESQL 16 (3 SCHEMAS)"]
        S1[("Schema: ocr<br/>images, labels,<br/>extraction, corrections")]
        S2[("Schema: staging<br/>staging_transactions (JSONB)")]
        S3[("Schema: clean<br/>products, clean_transactions,<br/>rejects (JSONB), run_log")]
    end

    STUI <-- "HTTP JSON / FileResponse" --> FAPI
    A1 --> P1 --> P2 --> P3 --> P4 --> S1
    FAPI <--> S1
    FAPI --> OUT_OCR

    OUT_OCR --> RAW
    A2 --> RAW
    A3 --> VAL

    FAPI --> RAW
    RAW --> STG --> S2 --> VAL --> DEDUP
    DEDUP -- "Hợp lệ" --> LOAD --> S3
    DEDUP -- "Xung đột (CONFLICT_KEY)" --> LOAD
    VAL -- "Sai miền / Thiếu SKU" --> LOAD
```

### 4.2. Quy tắc phân tầng (Layered Architecture Boundaries)
* **Backend 4 tầng (`src/`)**: Luồng phụ thuộc đi **một chiều** `presentation` -> `application` -> `domain` <- `infrastructure`, được lắp ghép duy nhất tại composition root `src/bootstrap.py`.
* **UI Client độc lập (`ui/`)**: Đặt tách biệt hoàn toàn ngoài `src/`, chỉ giao tiếp với Backend qua **HTTP RESTful API (`httpx`, `API_BASE_URL`)**, tuyệt đối không import `src.*`, không kết nối DB trực tiếp và không đọc/ghi trực tiếp thư mục `data/`.

| Thành phần | Trách nhiệm & Phạm vi cho phép | Cấm tuyệt đối |
| :--- | :--- | :--- |
| `src/domain/` | Thực thể bất biến (`@dataclass(frozen=True)`), ngoại lệ miền, quy tắc nghiệp vụ thuần Python (`dataclasses`, `datetime`, `re`, `typing`) | Import `cv2`, `PIL`, `pytesseract`, `pandas`, `psycopg`, `sqlalchemy`, `fastapi`, `streamlit`, `httpx`. Mọi thao tác I/O. |
| `src/application/` | Điều phối use case / pipeline qua `typing.Protocol` (`ports.py`), gọi `src/domain/` | Câu lệnh SQL thuần, code FastAPI/HTTP, code Streamlit, import `src.infrastructure` hoặc `ui`. |
| `src/infrastructure/` | Nơi **duy nhất** đọc/ghi tệp (mọi thao tác ghi qua `PathGuard`), gọi OpenCV/Tesseract, đọc YAML, truy vấn PostgreSQL bằng `psycopg` v3 | Chứa quy tắc nghiệp vụ, code FastAPI, Streamlit hoặc SQLite/ORM. |
| `src/presentation/` | `api/` (FastAPI routers, Pydantic schemas, HTTP error mapping) và `cli/` (`argparse` batch với exit code `0/1/2`); chỉ gọi `application/` | Tự xử lý logic làm sạch, gọi DB trực tiếp, import `src.infrastructure`, `src.domain.*.rules` hoặc `streamlit`. |
| `ui/` | Giao diện Streamlit 3 tab (`ui/app.py`, `ui/api_client.py`, `ui/pages/*`) gọi REST API qua `httpx` | Import bất kỳ mô-đun `src.*` nào, gọi DB trực tiếp, đọc/ghi trực tiếp `data/`. |

### 4.3. Cấu trúc thư mục chuẩn của dự án

```text
ocr-etl-pipeline/
├── .agent/
│   ├── rules/                         # Quy tắc kiến trúc đồng bộ cho AI Agents
│   └── skills/                        # Kỹ năng kiểm soát tầng & thiết kế UI
├── .kiro/specs/                       # 3 bộ Spec phát triển theo lộ trình
│   ├── 01-ocr-pipeline/
│   ├── 02-etl-pipeline/
│   └── 03-integration-and-report/
├── docs/                              # Tài liệu phân tích thiết kế (SRS & SDD)
├── configs/
│   ├── settings.yaml                  # Đường dẫn data, tham số tiền xử lý & nhãn OCR
│   └── schemas/                       # YAML Data Contracts cho từng nguồn ETL
│       ├── ocr_source.yaml
│       ├── branch_a.yaml
│       └── branch_b.yaml
├── data/
│   ├── raw/                           # BẤT BIẾN — Khoá bảo vệ bởi PathGuard
│   │   ├── ocr_images/                # Ảnh gốc giả lập (dev/ và test/)
│   │   ├── ocr_labels.csv             # Nhãn chuẩn phục vụ đo Exact Match
│   │   └── etl_sources/               # branch_a.csv, branch_b.xlsx, products.csv
│   ├── processed/
│   │   ├── ocr_preprocessed/          # Ảnh sau xử lý + <doc_id>.preprocess.json
│   │   ├── ocr_text/                  # Văn bản thô <doc_id>.txt từ Tesseract
│   │   └── ocr_invoices.csv           # Điểm bàn giao dữ liệu OCR -> ETL
│   └── reports/                       # Báo cáo Exact Match, chất lượng ETL & đối soát
├── src/
│   ├── bootstrap.py                   # Composition Root duy nhất nối các tầng
│   ├── domain/                        # TẦNG 1: Nghiệp vụ thuần (không I/O)
│   │   ├── ocr/                       # models.py, rules.py
│   │   ├── etl/                       # models.py, rules.py
│   │   └── integration/               # models.py, rules.py
│   ├── application/                   # TẦNG 2: Điều phối Use Cases qua Protocol (ports.py)
│   │   ├── ocr/                       # ports.py, services.py, extract/review/evaluate
│   │   ├── etl/                       # ports.py, services.py, run_etl_pipeline, report
│   │   └── integration/               # handoff_service.py
│   ├── infrastructure/                # TẦNG 3: Kỹ thuật chi tiết (OCR, File I/O, PostgreSQL)
│   │   ├── config/                    # settings_loader.py, etl_settings_loader.py
│   │   ├── storage/                   # path_guard.py
│   │   ├── ocr/                       # image_preprocessor, tesseract_client, regex_parser, file_io
│   │   ├── etl/                       # file_readers.py, schema_mapper.py, report_writer.py
│   │   └── persistence/               # schema.sql, postgres_db.py (psycopg v3), *_repository.py
│   └── presentation/                  # TẦNG 4: Cửa ngõ giao tiếp của Backend
│       ├── api/                       # app.py, schemas.py, dependencies.py, routers/{ocr,etl,reconciliation}.py
│       └── cli/                       # run_ocr_batch.py, run_etl_pipeline.py
├── ui/                                # UI CLIENT ĐỘC LẬP (chỉ gọi HTTP API qua httpx)
│   ├── app.py
│   ├── api_client.py
│   └── pages/                         # ocr_review.py, etl_pipeline.py, reconciliation.py
├── scripts/                           # Script sinh dữ liệu mẫu giả lập có watermark
├── tests/
│   ├── fakes/                         # InMemory/Fake adapters cho kiểm thử độc lập
│   ├── unit/                          # Chạy pass 100% không cần DB hay Tesseract
│   ├── integration/                   # Kiểm thử OCR_TC01..16 & ETL_TC01..16 với dịch vụ thật
│   └── e2e/                           # Kiểm thử luồng tích hợp đầu-cuối
├── .env.example                       # Mẫu biến môi trường (DATABASE_DSN, TEST_DATABASE_DSN, API_BASE_URL)
├── docker-compose.yml                 # Khởi tạo PostgreSQL 16, Backend API & UI
├── AGENTS.md                          # Tệp quy tắc gốc của dự án
├── .ai-context.md                     # Nhật ký trạng thái bàn giao giữa các phiên
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## 5. Thiết kế Cơ sở dữ liệu (PostgreSQL – 3 Schemas: `ocr`, `staging`, `clean`)

Hệ thống sử dụng thống nhất **PostgreSQL 16** thông qua driver **`psycopg` v3** (truy vấn tham số hóa `%s`, cấu hình `connect_timeout`, tuyệt đối không dùng SQLite hay ORM khác). Toàn bộ DDL đặt tại `src/infrastructure/persistence/schema.sql`, phân tách rõ 3 vùng dữ liệu bằng 3 schema `ocr`, `staging`, `clean`, hỗ trợ quản lý giao dịch nguyên tử (`TRANSACTION` / `ROLLBACK`), khóa tư vấn (`pg_advisory_xact_lock`) và lưu vết dữ liệu gốc bằng kiểu `JSONB`.

```mermaid
erDiagram
    IMAGES ||--o| LABELS : "có nhãn chuẩn"
    IMAGES ||--o{ EXTRACTION : "sinh 4 trường OCR"
    IMAGES ||--o{ CORRECTIONS : "lưu vết hiệu chỉnh"
    PRODUCTS ||--o{ CLEAN_TRANSACTIONS : "tham chiếu SKU"
    RUN_LOG ||--o{ CLEAN_TRANSACTIONS : "nạp bởi"
    RUN_LOG ||--o{ REJECTS : "ghi nhận lỗi ở"
    RUN_LOG ||--o{ STAGING_TRANSACTIONS : "lưu trung gian ở"
```

---

## 6. Từ điển Dữ liệu (Data Dictionary)

### 6.1. Schema `ocr` (Phân hệ Số hóa & Trích xuất hóa đơn)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`ocr.images`** | `doc_id` | `TEXT` | `PK, NOT NULL` | Mã định danh duy nhất cho mỗi ảnh chứng từ (VD: `INV-001`) |
| | `path` | `TEXT` | `NOT NULL` | Đường dẫn ảnh gốc trong thư mục bất biến `data/raw/ocr_images/` |
| | `template_id` | `TEXT` | `CHECK IN ('TPL1','TPL2')` | Mã mẫu bố cục hóa đơn giả lập |
| | `split_set` | `TEXT` | `CHECK IN ('dev','test')` | Tập dữ liệu phát triển hoặc kiểm thử độc lập |
| | `quality_type` | `TEXT` | `CHECK IN ('clear','hard')` | Phân loại ảnh rõ nét hay ảnh khó (nghiêng/mờ nhẹ) |
| **`ocr.labels`** | `doc_id` | `TEXT` | `PK, FK -> ocr.images` | Tham chiếu `ocr.images(doc_id)` |
| | `invoice_no` | `TEXT` | `NOT NULL` | Số hóa đơn chuẩn để chấm *Exact Match* |
| | `date` | `DATE` | `NOT NULL` | Ngày chuẩn ISO `YYYY-MM-DD` |
| | `vendor` | `TEXT` | `NOT NULL` | Tên đơn vị phát hành chuẩn |
| | `total_vnd` | `BIGINT` | `CHECK (total_vnd >= 0)` | Tổng tiền nguyên không âm (VND) |
| **`ocr.extraction`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `doc_id` | `TEXT` | `FK -> ocr.images, UNIQUE(1/2)` | Tham chiếu `ocr.images(doc_id)` |
| | `field` | `TEXT` | `CHECK IN ('invoice_no','date','vendor','total_vnd'), UNIQUE(2/2)` | Tên trường trích xuất (mỗi chứng từ có đúng 4 dòng) |
| | `raw` | `TEXT` | `NULL` | Chuỗi văn bản thô tách từ kết quả Tesseract OCR |
| | `normalized` | `TEXT` | `NULL` | Giá trị sau chuẩn hóa theo quy tắc miền |
| | `needs_review` | `BOOLEAN` | `NOT NULL` | `TRUE` nếu rỗng/sai định dạng, `FALSE` nếu hợp lệ |
| **`ocr.corrections`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `doc_id` | `TEXT` | `FK -> ocr.images, NOT NULL` | Tham chiếu `ocr.images(doc_id)` |
| | `field` | `TEXT` | `CHECK IN ('invoice_no','date','vendor','total_vnd')` | Tên trường được nhân viên hiệu chỉnh |
| | `before_val` | `TEXT` | `NULL` | Giá trị hiệu lực trước khi sửa |
| | `after_val` | `TEXT` | `NOT NULL` | Giá trị mới hợp lệ sau khi xác nhận |
| | `edited_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Thời điểm chỉnh sửa (chuẩn UTC) |

### 6.2. Schema `staging` (Vùng trung gian ETL)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`staging.staging_transactions`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `run_id` | `TEXT` | `FK -> clean.run_log, UNIQUE(1/3)` | Mã lần chạy pipeline |
| | `source_file` | `TEXT` | `NOT NULL, UNIQUE(2/3)` | Tên tệp nguồn |
| | `row_no` | `INT` | `NOT NULL, UNIQUE(3/3)` | Số thứ tự dòng trong tệp nguồn (tính từ 1) |
| | `branch_id` | `TEXT` | `NULL` | Mã chi nhánh / nguồn sau ánh xạ hợp đồng |
| | `txn_id` | `TEXT` | `NULL` | Mã giao dịch sau ánh xạ hợp đồng |
| | `date_raw` | `TEXT` | `NULL` | Chuỗi ngày trước khi chuyển đổi ISO |
| | `sku` | `TEXT` | `NULL` | Mã sản phẩm sau ánh xạ |
| | `qty_raw` | `TEXT` | `NULL` | Số lượng dạng chuỗi thô |
| | `unit_vnd_raw` | `TEXT` | `NULL` | Đơn giá dạng chuỗi thô |
| | `raw_payload` | `JSONB` | `NOT NULL` | Toàn bộ nội dung dòng gốc từ tệp nguồn dạng `JSONB` |

### 6.3. Schema `clean` (Vùng dữ liệu sạch, cách ly & nhật ký)

| Bảng | Trường | Kiểu PostgreSQL | Ràng buộc | Mô tả |
| :--- | :--- | :--- | :--- | :--- |
| **`clean.products`** | `sku` | `TEXT` | `PK, NOT NULL` | Mã sản phẩm chuẩn (bao gồm `OCR_INVOICE`) |
| | `name` | `TEXT` | `NOT NULL` | Tên sản phẩm |
| **`clean.clean_transactions`** | `branch_id` | `TEXT` | `PK (1/2), NOT NULL` | Mã chi nhánh hoặc nguồn (`SRC_A`, `SRC_B`, `SRC_OCR`) |
| | `txn_id` | `TEXT` | `PK (2/2), NOT NULL` | Mã giao dịch (ghép với `branch_id` thành khóa duy nhất) |
| | `date` | `DATE` | `NOT NULL` | Ngày giao dịch chuẩn ISO `YYYY-MM-DD` |
| | `sku` | `TEXT` | `FK -> clean.products, NOT NULL` | Tham chiếu `clean.products(sku)` |
| | `qty` | `INT` | `CHECK (qty > 0)` | Số lượng nguyên dương |
| | `unit_vnd` | `BIGINT` | `CHECK (unit_vnd >= 0)` | Đơn giá VND nguyên không âm |
| | `source_file` | `TEXT` | `NOT NULL` | Tên tệp nguồn lưu vết xuất xứ |
| | `run_id` | `TEXT` | `FK -> clean.run_log, NOT NULL` | Tham chiếu lần chạy nạp bản ghi |
| **`clean.rejects`** | `id` | `BIGINT` | `GENERATED ALWAYS AS IDENTITY, PK` | Khóa chính tự tăng |
| | `run_id` | `TEXT` | `FK -> clean.run_log, NOT NULL` | Tham chiếu `clean.run_log(run_id)` |
| | `source` | `TEXT` | `NOT NULL` | Tên tệp nguồn phát sinh dòng lỗi |
| | `row_no` | `INT` | `NOT NULL` | Số thứ tự dòng lỗi trong tệp nguồn |
| | `reason` | `TEXT` | `CHECK IN ('MISSING_KEY','BAD_DATE','INVALID_QTY','INVALID_PRICE','UNKNOWN_SKU','CONFLICT_KEY')` | Mã nguyên nhân cách ly theo thứ tự ưu tiên chuẩn |
| | `raw` | `JSONB` | `NOT NULL` | Nội dung dòng gốc kiểu `JSONB` phục vụ tra cứu và phản hồi nguồn |
| **`clean.run_log`** | `run_id` | `TEXT` | `PK, NOT NULL` | Định danh tất định (SHA-256) của lần chạy pipeline |
| | `started_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Thời điểm bắt đầu chạy (chuẩn UTC) |
| | `input_count` | `INT` | `CHECK (input_count >= 0)` | Tổng số dòng đầu vào |
| | `accepted` | `INT` | `CHECK (accepted >= 0)` | Số dòng hợp lệ nạp vào `clean.clean_transactions` |
| | `rejected` | `INT` | `CHECK (rejected >= 0)` | Số dòng bị cách ly vào `clean.rejects` |
| | `duplicates` | `INT` | `CHECK (duplicates >= 0)` | Số dòng trùng lặp chính xác bị loại bỏ |
| | `status` | `TEXT` | `CHECK IN ('SUCCESS','FAILED')` | Trạng thái kết thúc; kèm `CHECK (status <> 'SUCCESS' OR input_count = accepted + rejected + duplicates)` |

---

## 7. Chuẩn Giao tiếp API, Cấu hình, CLI & Kiểm thử CI

### 7.1. RESTful API (`src/presentation/api/`)
* **Kiểm tra sức khỏe:** `GET /health` trả trạng thái hoạt động của dịch vụ.
* **Nhóm endpoint OCR (`/api/v1/ocr`):** liệt kê chứng từ (`GET /documents`), xem chi tiết trường hiệu lực (`GET /documents/{doc_id}`), tải ảnh gốc chỉ đọc (`GET /documents/{doc_id}/image`), gửi hiệu chỉnh (`POST /documents/{doc_id}/corrections`), xuất CSV (`POST /export`), lấy kết quả đánh giá *Exact Match* (`GET /evaluation`).
* **Nhóm endpoint ETL & Đối soát (`/api/v1/etl`, `/api/v1/reconciliation`):** kiểm tra điều kiện bàn giao (`GET /etl/preflight`), liệt kê hợp đồng nguồn (`GET /etl/sources`), chạy pipeline (`POST /etl/runs`), xem báo cáo chất lượng & danh sách `rejects` (`GET /etl/runs/latest`, `GET /etl/runs/{run_id}`, `GET /etl/runs/{run_id}/rejects`), xem và xuất báo cáo đối soát liên phân hệ (`GET /reconciliation`, `POST /reconciliation/report`).
* **Ánh xạ mã trạng thái HTTP chuẩn:** `200` (thành công), `400` (lỗi tệp nguồn / schema hợp đồng), `404` (không tìm thấy bản ghi), `409` (mất cân bằng đối soát), `422` (vi phạm quy tắc hiệu chỉnh trường), `503` (dịch vụ hạ tầng DB/Tesseract chưa sẵn sàng).

### 7.2. Biến môi trường, CLI Exit Code & Chiến lược CI 2 lớp
* **Biến môi trường (`.env.example` — cấm hardcode mật khẩu/DSN trong code hoặc YAML):**
  * `DATABASE_DSN`: URI kết nối PostgreSQL runtime cho cả 3 schema (`ocr`, `staging`, `clean`).
  * `TEST_DATABASE_DSN`: URI kết nối PostgreSQL tách biệt dành riêng cho `pytest` tích hợp & E2E.
  * `API_BASE_URL`: Địa chỉ FastAPI để ứng dụng `ui/` kết nối (mặc định `http://127.0.0.1:8000`).
* **Chuẩn CLI Exit Code (`src/presentation/cli/`):** `0` = thành công, `1` = lỗi dữ liệu hoặc mất cân bằng đối soát trong lô, `2` = lỗi cấu hình hoặc hạ tầng (DB / Tesseract / thiếu tệp nguồn / sai hợp đồng).
* **Chiến lược CI 2 lớp (chống "CI xanh giả"):**
  * Lớp 1 (`pytest tests/unit`): kiểm thử quy tắc miền, kiến trúc AST, API (`TestClient`) và UI Client (`httpx.MockTransport`) dùng Fake/InMemory ports — chạy pass 100% không cần Docker PostgreSQL hay Tesseract.
  * Lớp 2 (`pytest tests/integration tests/e2e`): kiểm thử trực tiếp với PostgreSQL và Tesseract; ở máy cá nhân được phép `skip` khi chưa cài dịch vụ, nhưng **khi `CI=true` thì tuyệt đối cấm skip** (thiếu dịch vụ phải `FAIL` ngay).

---

## 8. Yêu cầu chức năng & Danh mục kiểm thử bắt buộc

### 8.1. Phân hệ OCR – Số hóa & Trích xuất hóa đơn (`US01–US08` & `OCR_TC01–OCR_TC16`)

| Mã US | Yêu cầu chức năng | Ca kiểm thử | Điều kiện đầu vào | Kết quả mong đợi |
| :--- | :--- | :--- | :--- | :--- |
| **US01** | Tiếp nhận ảnh `PNG`/`JPG`, kiểm tra kích thước & giải mã | `OCR_TC01` | Ảnh mẫu PNG hợp lệ | Đọc được kích thước, lưu vào `ocr.images` |
| | | `OCR_TC02` | Tệp ảnh hỏng | Báo lỗi `InvalidImageError`, không tạo bản ghi giả |
| **US02** | Tiền xử lý ảnh (xám/nhị phân/xoay nhẹ), lưu cấu hình | `OCR_TC03` | Ảnh nghiêng nhẹ | Tạo ảnh đã xử lý mở xem được kèm `.preprocess.json` |
| | | `OCR_TC04` | Ảnh gốc trong `data/raw/ocr_images/` | Giữ nguyên SHA-256, không bị ghi đè |
| **US03** | Chạy Tesseract OCR cục bộ, lưu văn bản thô | `OCR_TC05` | Ảnh rõ có `INV-001` | Văn bản trích xuất chứa mã `INV-001` |
| | | `OCR_TC06` | Ảnh trắng không có chữ | Trả chuỗi rỗng, cả 4 trường là `None`, không bịa nội dung |
| **US04** | Trích xuất 4 trường theo nhãn/Regex | `OCR_TC07` | Văn bản có `'Tổng tiền: 1.250.000'` | Chuẩn hóa `total_vnd = '1250000'` |
| | | `OCR_TC08` | Văn bản thiếu dòng tổng tiền | Giá trị `None`, đặt `needs_review = TRUE` |
| **US05** | Kiểm tra dữ liệu (ngày hợp lệ, tiền `>= 0`, mã không rỗng) | `OCR_TC09` | Ngày `12/01/2027` | Hợp lệ, chuẩn hóa thành `2027-01-12` |
| | | `OCR_TC10` | Ngày không có thực `31/02/2027` | Đánh dấu `needs_review = TRUE` |
| **US06** | Xem ảnh, hiệu chỉnh qua API/UI, lưu vết `before`/`after` | `OCR_TC11` | Sửa `vendor` hợp lệ theo ảnh | Lưu đủ `before_val`, `after_val` vào `ocr.corrections` |
| | | `OCR_TC12` | Sửa `total_vnd` thành `-1` | Từ chối lưu (`FieldValidationError` / HTTP `422`) |
| **US07** | Xuất dữ liệu bàn giao `ocr_invoices.csv` (UTF-8) | `OCR_TC13` | Chứng từ đủ 4 trường hiệu lực hợp lệ | Xuất đúng 1 dòng chuẩn UTF-8 |
| | | `OCR_TC14` | Chứng từ thiếu ngày hoặc còn trường lỗi | Bỏ qua khi xuất, không đánh dấu hoàn tất |
| **US08** | Đánh giá *Exact Match* tách nhóm ảnh `clear` và `hard` | `OCR_TC15` | Chứng từ khớp 3/4 trường với nhãn chuẩn | Độ chính xác `75%` cho chứng từ đó |
| | | `OCR_TC16` | Tập kiểm thử không có mẫu ảnh `hard` | Báo rõ giới hạn đánh giá, không tuyên bố độ bền |

### 8.2. Phân hệ ETL – Làm sạch & Tích hợp dữ liệu (`US01–US08` & `ETL_TC01–ETL_TC16`)

| Mã US | Yêu cầu chức năng | Ca kiểm thử | Điều kiện đầu vào | Kết quả mong đợi |
| :--- | :--- | :--- | :--- | :--- |
| **US01** | Đọc đa nguồn `CSV`/`XLSX` theo hợp đồng YAML | `ETL_TC01` | Nguồn `branch_a`, `branch_b` đúng schema | Đọc đủ toàn bộ dòng dữ liệu |
| | | `ETL_TC02` | Tệp nguồn thiếu cột bắt buộc | Báo lỗi `SourceSchemaError`, không nạp sai |
| **US02** | Chuẩn hóa schema, kiểu dữ liệu & ngày ISO `YYYY-MM-DD` | `ETL_TC03` | Nguồn A có ngày `12/01/2027` | Chuẩn hóa thành `2027-01-12` |
| | | `ETL_TC04` | Ngày sai định dạng hợp đồng | Cách ly vào `clean.rejects` với `BAD_DATE` |
| **US03** | Kiểm tra miền dữ liệu (khóa, `qty > 0`, `unit_vnd >= 0`, SKU) | `ETL_TC05` | Dòng có mã sản phẩm hợp lệ trong `products` | Giữ làm ứng viên nạp sạch |
| | | `ETL_TC06` | Mã `sku` không tồn tại trong `clean.products` | Cách ly vào `clean.rejects` với `UNKNOWN_SKU` |
| **US04** | Xử lý trùng chính xác và xung đột khóa giao dịch | `ETL_TC07` | Hai dòng hợp lệ giống hệt khóa & nội dung | Nạp 1 dòng sạch (`accepted`), tính 1 dòng trùng (`duplicates`) |
| | | `ETL_TC08` | Cùng khóa `(branch_id, txn_id)` nhưng khác giá | Cách ly xung đột (`CONFLICT_KEY`), không tự chọn |
| **US05** | Tích hợp & nạp nguyên tử vào PostgreSQL (`TRANSACTION`) | `ETL_TC09` | Hai bản ghi `(SRC_A, T01)` và `(SRC_B, T01)` | Lưu giữ đủ cả 2 bản ghi trong `clean.clean_transactions` |
| | | `ETL_TC10` | Phát sinh lỗi giữa lô nạp DB | `ROLLBACK` toàn bộ lô, không để dữ liệu dở dang |
| **US06** | Hồ sơ dữ liệu lỗi (`clean.rejects` lưu gốc dạng `JSONB`) | `ETL_TC11` | Dòng có đơn giá `-1` | Cách ly với `reason = 'INVALID_PRICE'` kèm `raw` `JSONB` |
| | | `ETL_TC12` | Bất kỳ dòng dữ liệu bị cách ly nào | Tuyệt đối không xuất hiện trong `clean.clean_transactions` |
| **US07** | Kiểm tra tính lũy đẳng khi chạy lại (Idempotency) | `ETL_TC13` | Chạy pipeline 2 lần liên tiếp trên cùng bộ tệp | Trạng thái DB và số liệu `run_log` giống hệt nhau |
| | | `ETL_TC14` | Lần chạy sau đổi nội dung của khóa đã tồn tại | Phát hiện và cách ly `CONFLICT_KEY`, bảo toàn bản ghi cũ |
| **US08** | Báo cáo chất lượng & kiểm chứng cân bằng dòng | `ETL_TC15` | `100` vào = `90` sạch + `8` lỗi + `2` trùng | Cân bằng phương trình, ghi `status = 'SUCCESS'` |
| | | `ETL_TC16` | Tổng đầu ra lệch tổng đầu vào | `ROLLBACK`, cảnh báo `FAILED` (`ReconciliationError`), không xác nhận đạt |
