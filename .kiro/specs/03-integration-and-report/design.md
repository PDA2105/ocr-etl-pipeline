# Design Document

## Overview

Spec này ghép B04 và C02 thành một hệ thống chạy được: hợp đồng dữ liệu giữa hai phân hệ, môi trường PostgreSQL bằng Docker, ứng dụng Streamlit hợp nhất, kịch bản kiểm thử đầu cuối và báo cáo đối soát. Ngôn ngữ triển khai là Python 3.11+.

Các quyết định chính:

1. **Hợp đồng dữ liệu là một nguồn sự thật duy nhất ở phía C02** (`configs/schemas/ocr_source.yaml`). B04 khai báo hằng `INVOICE_CSV_COLUMNS` trong `file_io.py`. Một bài kiểm thử hợp đồng so hai bên và chạy dữ liệu do B04 ghi qua bộ đọc và bộ kiểm tra của C02, nên lệch cột là phát hiện được ngay.
2. **`ocr_invoices.csv` ở lại `data/processed/`.** "Vùng raw của C02" là đầu vào logic của C02. Không sao chép tệp vào `data/raw/`, vì thư mục đó bất biến.
3. **Bộ đọc CSV dùng mã hóa `utf-8-sig`** trong `ocr_source.yaml`. B04 ghi UTF-8 không BOM. `utf-8-sig` đọc được cả hai, nên Excel mở và lưu lại tệp cũng không làm vỡ tên cột `doc_id`. Quyết định này đổi giá trị `encoding: utf-8` ở spec 02.
4. **Một tệp `schema.sql` duy nhất** chứa 3 schema. Compose gắn tệp vào `/docker-entrypoint-initdb.d/` để khởi tạo lần đầu. Với volume đã có dữ liệu, dùng `scripts/apply_schema.py`. DDL đều `IF NOT EXISTS` nên chạy lại an toàn.
5. **Đối soát là use case thuần đọc** (`HandoffService.reconcile`). Kết quả là `ReconciliationReport` gồm Exact Match, cân bằng dòng, Handoff_Check và Verdict. Exact Match chỉ để báo cáo, không quyết định Verdict, vì nó đo chất lượng OCR chứ không đo tính toàn vẹn dữ liệu.
6. **Verdict dựa trên tính toàn vẹn**: `PASS` khi lần chạy ETL `SUCCESS`, cân bằng và số hóa đơn trong CSV bằng số dòng `staging` từ CSV. Nếu CSV được xuất lại sau lần ETL (số dòng khác), Handoff_Check là `MISMATCH` và Verdict là `FAIL`, nhắc người dùng chạy lại ETL.
7. **Ứng dụng Streamlit nhận dịch vụ qua `st.session_state["services"]`** (nếu chưa có thì dựng bằng `bootstrap`). Cách này cho phép `AppTest` tiêm dịch vụ giả mà không cần DB.
8. **E2E chạy hai biến thể OCR**: Tesseract thật (bỏ qua nếu thiếu) và bộ OCR giả lập sinh văn bản từ nhãn (chỉ cần PostgreSQL). Bước hiệu chỉnh trong test mô phỏng nhân viên: với mỗi trường sai hoặc thiếu so với nhãn chuẩn, gọi `apply_correction`. Nhờ vậy kết quả cuối xác định dù OCR thật có sai.
9. **Mô hình tham chiếu** trong E2E: dữ liệu `clean_transactions` mong đợi được tính từ nhãn chuẩn của các hóa đơn đã hiệu chỉnh, không từ mã sản xuất.

Thay đổi nhỏ với hai spec trước (ghi trong tasks):
- Spec 01: `FileIO` thêm hằng `INVOICE_CSV_COLUMNS`; `EvaluateOcr` thêm `compute(split_set)` không ghi tệp, và `run` gọi `compute` rồi ghi báo cáo.
- Spec 02: `ocr_source.yaml` đổi `encoding` thành `utf-8-sig`; `render_etl_page` nhận thêm tham số `handoff` tùy chọn.

## Architecture

```mermaid
flowchart TB
    subgraph presentation
        APP["ui/app.py (3 tab)"]
        P1["ui/page_b04_review.py"]
        P2["ui/page_c02_etl.py"]
        P3["ui/page_reconciliation.py"]
    end
    subgraph application
        B04["application/b04_ocr"]
        C02["application/c02_etl"]
        HS["application/integration/handoff_service.py"]
    end
    subgraph domain
        DI["domain/integration/{models,rules}.py"]
        D1["domain/b04_ocr"]
        D2["domain/c02_etl"]
    end
    subgraph infrastructure
        RW["etl/integration_report_writer.py"]
        REPO["persistence/*_repository.py"]
        SQL["persistence/schema.sql"]
    end
    BOOT["src/bootstrap.py"]
    APP --> P1 & P2 & P3
    P1 --> B04
    P2 --> C02 & HS
    P3 --> HS
    HS --> B04 & C02 & DI
    DI --> D1 & D2
    RW -.implements.-> HS
    REPO --> SQL
    BOOT --> HS & RW
```

Luồng dữ liệu đầu cuối:

```mermaid
flowchart LR
    IMG[("data/raw/b04_images")] --> B["B04: ingest, OCR, review"]
    B --> PG1[("b04_ocr")]
    B --> CSV["data/processed/ocr_invoices.csv"]
    CSV -- "ocr_source.yaml" --> E["C02: map, validate, classify"]
    BR[("branch_a.csv, branch_b.xlsx, products.csv")] --> E
    E --> PG2[("c02_staging, c02_clean")]
    PG1 & PG2 --> R["HandoffService.reconcile"]
    R --> OUT["data/reports/integration_run_id.json, .md"]
```

### Cấu trúc thư mục bổ sung

```text
docker-compose.yml
.env.example
.gitignore                                   # thêm .env
docker/postgres/initdb/00_create_test_db.sql
scripts/apply_schema.py
README.md
configs/schemas/ocr_source.yaml              # chốt hợp đồng
src/
├── bootstrap.py                             # thêm build_integration_services
├── domain/integration/{models.py, rules.py}
├── application/integration/{handoff_service.py, ports.py, services.py}
├── infrastructure/
│   ├── etl/integration_report_writer.py
│   └── persistence/schema.sql               # đủ 3 schema
└── presentation/ui/{app.py, page_reconciliation.py}
tests/
├── unit/{test_compose_file.py, test_app.py, test_page_reconciliation.py, test_handoff_service.py, test_integration_rules.py}
├── integration/{test_handoff_contract.py, test_full_schema.py}
└── e2e/{conftest.py, test_ocr_to_etl_flow.py}
```

## Components and Interfaces

### Hợp đồng dữ liệu Invoice_CSV

| Cột | Kiểu | Quy tắc | Ví dụ |
| :--- | :--- | :--- | :--- |
| `doc_id` | chuỗi | Mã ảnh, duy nhất | `INV-001` |
| `invoice_no` | chuỗi | Không rỗng; trở thành `txn_id` | `HD-2027-0001` |
| `date` | chuỗi | `YYYY-MM-DD`, ngày có thật | `2027-01-12` |
| `vendor` | chuỗi | Không rỗng, UTF-8, có thể chứa dấu phẩy và nháy kép (theo chuẩn CSV) | `Công ty "ABC", Hà Nội` |
| `total_vnd` | chuỗi số | Số nguyên không âm, không dấu phân cách | `1250000` |

Quy tắc tệp: dòng tiêu đề, phân cách dấu phẩy, ký tự xuống dòng `\n`, mã hóa UTF-8 không BOM, ghi bằng tệp tạm rồi đổi tên (nguyên tử). Mọi dòng là hóa đơn có đủ 4 trường hợp lệ; mỗi lần xuất ghi lại cả tệp theo thứ tự `doc_id` tăng dần để cùng dữ liệu cho cùng nội dung byte.

```yaml
# configs/schemas/ocr_source.yaml (bản chốt)
name: ocr_source
path: data/processed/ocr_invoices.csv
format: csv
encoding: utf-8-sig          # đọc được cả tệp có và không có BOM
delimiter: ","
sheet: null
required_columns: [doc_id, invoice_no, date, vendor, total_vnd]
columns:
  txn_id: invoice_no
  date: date
  unit_vnd: total_vnd
constants:
  branch_id: SRC_OCR
  sku: OCR_INVOICE
  qty: "1"
date_formats: ["%Y-%m-%d"]
unit_scale: 1
```

`doc_id` và `vendor` không được ánh xạ sang trường chuẩn nhưng vẫn nằm trong `required_columns` và trong `raw_payload`, nên mọi dòng lỗi của nguồn OCR vẫn truy ngược được ảnh gốc.

### Thay đổi nhỏ ở `src/infrastructure/ocr/file_io.py` (spec 01)

```python
INVOICE_CSV_COLUMNS: tuple[str, ...] = ("doc_id", "invoice_no", "date", "vendor", "total_vnd")
```

`FileIO.write_invoices_csv` dùng hằng này làm tiêu đề và sắp dòng theo `doc_id`.

### Thay đổi nhỏ ở `src/application/b04_ocr/evaluate_ocr.py` (spec 01)

```python
class EvaluateOcr:
    def compute(self, split_set: SplitSet = "test") -> EvaluationReport: ...   # đọc DB, không ghi tệp
    def run(self, split_set: SplitSet = "test") -> EvaluationReport: ...       # compute rồi ghi báo cáo
```

### `src/domain/integration/models.py`

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal

from src.domain.b04_ocr.models import EvaluationReport
from src.domain.c02_etl.models import QualityReport

HandoffState = Literal["NOT_RUN", "MATCH", "MISMATCH"]
Verdict = Literal["PASS", "FAIL", "NO_RUN"]
OCR_CSV_NAME = "ocr_invoices.csv"
OCR_SKU = "OCR_INVOICE"

@dataclass(frozen=True)
class PreflightResult:
    csv_exists: bool
    csv_row_count: int | None
    missing_columns: tuple[str, ...]
    ocr_sku_present: bool
    problems: tuple[str, ...]           # mã: CSV_MISSING, MISSING_COLUMNS, MISSING_OCR_SKU, CSV_EMPTY
    @property
    def ready(self) -> bool: ...        # không có problems chặn (CSV_MISSING, MISSING_COLUMNS, MISSING_OCR_SKU)

@dataclass(frozen=True)
class HandoffCheck:
    state: HandoffState
    exported_count: int | None          # số dòng trong Invoice_CSV hiện tại
    staged_count: int | None            # số dòng staging từ Invoice_CSV của lần chạy ETL

@dataclass(frozen=True)
class ReconciliationReport:
    run_id: str | None
    ocr: EvaluationReport | None        # None nếu chưa có dữ liệu đánh giá
    etl: QualityReport | None           # None nếu chưa có lần chạy thành công
    handoff: HandoffCheck
    verdict: Verdict
    notes: tuple[str, ...]              # ví dụ: HANDOFF_MISMATCH, ETL_UNBALANCED, NO_ETL_RUN
```

### `src/domain/integration/rules.py`

Chỉ dùng thư viện chuẩn thuần. Không I/O.

```python
def evaluate_preflight(
    header: Sequence[str] | None, row_count: int | None,
    required_columns: Sequence[str], known_skus: AbstractSet[str], ocr_sku: str = OCR_SKU,
) -> PreflightResult: ...
    # header None -> csv_exists False, problems có CSV_MISSING
    # missing_columns = required_columns trừ header, giữ thứ tự của required_columns
    # ocr_sku_present = ocr_sku in known_skus
    # row_count == 0 -> thêm CSV_EMPTY (cảnh báo, không chặn)

def check_handoff(exported_count: int | None, staged_count: int | None) -> HandoffCheck: ...
    # staged_count None hoặc 0 -> NOT_RUN
    # exported_count == staged_count -> MATCH; ngược lại MISMATCH

def decide_verdict(etl: QualityReport | None, handoff: HandoffCheck) -> Verdict: ...
    # etl None -> NO_RUN
    # etl.status == SUCCESS và etl.balanced và handoff.state != MISMATCH -> PASS
    # ngược lại FAIL

def build_notes(etl: QualityReport | None, handoff: HandoffCheck) -> tuple[str, ...]: ...
def build_report(
    run_id: str | None, ocr: EvaluationReport | None, etl: QualityReport | None, handoff: HandoffCheck
) -> ReconciliationReport: ...
```

### `src/application/integration/ports.py` và `services.py`

```python
class IntegrationReportWriterPort(Protocol):
    def write(self, report: ReconciliationReport, reports_dir: Path) -> list[Path]: ...

@dataclass(frozen=True)
class IntegrationServices:               # services.py
    b04: B04Services
    c02: C02Services
    handoff: "HandoffService"
```

### `src/application/integration/handoff_service.py`

```python
class HandoffService:
    def __init__(self, contracts: ContractLoaderPort, reader: SourceReaderPort,
                 etl_repo: EtlRepositoryPort, evaluate: EvaluateOcr, quality: GenerateQualityReport,
                 writer: IntegrationReportWriterPort, reports_dir: Path) -> None: ...

    def preflight(self) -> PreflightResult: ...
        # nạp hợp đồng ocr_source; reader.read(contract) -> header và số dòng
        # SourceFileError -> csv_exists False; reader.read_products() -> known_skus

    def reconcile(self, run_id: str | None = None, split_set: SplitSet = "test") -> ReconciliationReport: ...
        # etl: quality.build(run_id) nếu có lần chạy (run_id hoặc latest_run_id), ngược lại None
        # ocr: evaluate.compute(split_set)
        # exported_count: số dòng Invoice_CSV hiện tại (None nếu không có tệp)
        # staged_count: etl_repo.staged_counts_by_source(run_id).get("ocr_invoices.csv")
        # không ghi DB, không ghi tệp

    def write_report(self, report: ReconciliationReport) -> list[Path]: ...
        # gọi writer.write; yêu cầu report.run_id không rỗng, nếu rỗng dùng tên 'no_run'
```

### `src/infrastructure/etl/integration_report_writer.py`

```python
class IntegrationReportWriter:   # implements IntegrationReportWriterPort
    def __init__(self, guard: PathGuard) -> None: ...
    def write(self, report: ReconciliationReport, reports_dir: Path) -> list[Path]: ...
        # integration_<run_id>.json và .md; ghi qua PathGuard; nội dung tất định (không có thời gian)
```

### `src/presentation/ui/app.py`

```python
def get_services() -> IntegrationServices: ...
    # st.session_state['services'] nếu có, ngược lại bootstrap.build_integration_services(...) rồi lưu lại
def main() -> None: ...
    # st.set_page_config(page_title='OCR-ETL Pipeline', layout='wide')
    # tab_b04, tab_c02, tab_report = st.tabs(['B04 Review', 'C02 ETL & Rejects', 'Báo cáo đối soát'])
    # with tab_b04:  render_review_page(services.b04)
    # with tab_c02:  render_etl_page(services.c02, services.handoff)
    # with tab_report: render_reconciliation_page(services.handoff)

main()
```

Chạy: `streamlit run src/presentation/ui/app.py` từ thư mục gốc dự án. Đầu tệp thêm thư mục gốc dự án vào `sys.path` để import `src.*` được.

### `src/presentation/ui/page_c02_etl.py` (thay đổi nhỏ ở spec 02)

```python
def render_etl_page(services: C02Services, handoff: HandoffService | None = None) -> None: ...
    # nếu handoff: gọi handoff.preflight() và hiển thị st.warning theo problems; vô hiệu nút Chạy khi csv thiếu và nguồn ocr_source được chọn
```

### `src/presentation/ui/page_reconciliation.py`

```python
def render_reconciliation_page(handoff: HandoffService) -> None: ...
    # chọn tập (dev/test), nút Làm mới
    # hiển thị: Verdict (st.success / st.error / st.info NO_RUN)
    #   Exact Match: tổng, clear, hard, từng trường, limitations, ảnh không nhãn
    #   Cân bằng dòng: input = accepted + rejected + duplicates, kèm dấu đạt hoặc không đạt, theo nguồn
    #   Handoff_Check: số dòng CSV và số dòng staging
    # nút Ghi báo cáo -> handoff.write_report
```

### `src/bootstrap.py` (bổ sung)

```python
def build_integration_services(b04: B04Settings, c02: C02Settings) -> IntegrationServices: ...
```

### `docker-compose.yml`

```yaml
services:
  postgres:
    image: postgres:16-alpine
    container_name: ocr-etl-postgres
    restart: unless-stopped
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-ocr_etl}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Đặt POSTGRES_PASSWORD trong tệp .env}
      POSTGRES_DB: ${POSTGRES_DB:-ocr_etl}
    ports:
      - "127.0.0.1:${POSTGRES_PORT:-5432}:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./docker/postgres/initdb/00_create_test_db.sql:/docker-entrypoint-initdb.d/00_create_test_db.sql:ro
      - ./src/infrastructure/persistence/schema.sql:/docker-entrypoint-initdb.d/10_schema.sql:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 3s
      retries: 10
volumes:
  pgdata:
```

`docker/postgres/initdb/00_create_test_db.sql`:

```sql
CREATE DATABASE ocr_etl_test;
```

`.env.example` (giá trị minh họa, không dùng cho môi trường thật):

```dotenv
POSTGRES_USER=ocr_etl
POSTGRES_PASSWORD=change_me_locally
POSTGRES_DB=ocr_etl
POSTGRES_PORT=5432
B04_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl
C02_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl
B04_TEST_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl_test
C02_TEST_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl_test
```

Các tệp trong `initdb/` chỉ chạy khi volume trống, theo thứ tự tên tệp: tạo cơ sở dữ liệu kiểm thử trước, rồi áp dụng schema lên cơ sở dữ liệu chính. Cơ sở dữ liệu kiểm thử được tạo schema bởi fixture của test.

### `scripts/apply_schema.py`

Công cụ phát triển ngoài 4 tầng, dùng `PostgresDb.apply_schema`.

```python
def build_parser() -> argparse.ArgumentParser: ...   # --dsn (mặc định biến môi trường C02_DSN), --schema-file
def main(argv: Sequence[str] | None = None) -> int: ...
    # 0 thành công, in danh sách schema; 1 không kết nối được hoặc DDL lỗi
```

### `tests/e2e/conftest.py` (fixture dùng cho E2E)

```python
@pytest.fixture(scope="session")
def pg_dsn() -> str: ...                       # C02_TEST_DSN hoặc B04_TEST_DSN, thiếu thì pytest.skip

@pytest.fixture()
def clean_db(pg_dsn: str) -> PostgresDb: ...   # DROP SCHEMA ... CASCADE cho 3 schema rồi apply_schema

@pytest.fixture()
def workspace(tmp_path: Path) -> Workspace: ...
    # dựng thư mục dự án tạm: configs/schemas (sao chép ba hợp đồng thật), data/raw, data/processed, data/reports;
    # sinh 6 ảnh bằng scripts.generate_sample_data (cùng labels csv) và products.csv (có OCR_INVOICE)
    # thêm một ảnh trắng 'INV-BLANK' (không nhãn) để mô phỏng chứng từ không đủ trường
    # trả về Workspace(root, images, labels, snapshot_raw())

@pytest.fixture(params=["fake", "tesseract"])
def ocr_engine(request) -> OcrEnginePort: ...  # 'tesseract' skip nếu TesseractClient.is_available() sai

@pytest.fixture()
def services(workspace, clean_db, ocr_engine) -> IntegrationServices: ...
    # dùng bootstrap với settings trỏ vào workspace, thay OCR bằng ocr_engine
```

Các hàm trợ giúp trong E2E:

```python
class FakeOcrEngine:               # tests/fakes/fake_ocr.py
    def __init__(self, labels_by_file: Mapping[str, LabelRecord]) -> None: ...
    def image_to_text(self, image_path: Path) -> str: ...
        # nhãn có -> 'Số hóa đơn: ..\nNgày: dd/mm/yyyy\nĐơn vị: ..\nTổng tiền: 1.250.000\nMẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN'
        # ảnh không nhãn (ảnh trắng) -> ''

def review_like_a_human(services: IntegrationServices, labels: Mapping[str, LabelRecord]) -> list[str]: ...
    # với mỗi chứng từ có nhãn: so Effective_Value với nhãn; trường sai hoặc thiếu thì apply_correction(nhãn)
    # trả về danh sách doc_id đã hiệu chỉnh
def table_snapshot(db: PostgresDb) -> dict[str, list[tuple]]: ...
    # nội dung có sắp xếp của staging (bỏ id), rejects (bỏ id), clean_transactions, run_log (bỏ started_at)
```

### Kịch bản `tests/e2e/test_ocr_to_etl_flow.py`

| Bài kiểm thử | Nội dung | Tiêu chí |
| :--- | :--- | :--- |
| `test_e2e_image_to_clean_postgres` | Ingest 6 ảnh có nhãn và ảnh trắng, OCR, hiệu chỉnh, xuất CSV, chạy ETL nguồn `ocr_source`, khẳng định `clean_transactions` bằng mô hình tham chiếu, `run_log` cân bằng `SUCCESS`, không có `rejects` từ nguồn OCR | 6.1, 6.3, 6.5 |
| `test_e2e_incomplete_invoice_excluded` | Ảnh trắng không có trong CSV và không có trong `clean_transactions` | 6.4 |
| `test_e2e_rerun_is_idempotent` | Xuất CSV và chạy ETL lần hai: CSV giống byte, Run_ID giống, `table_snapshot` giống | 6.6 |
| `test_e2e_changed_correction_after_load_reports_conflict` | Sửa `total_vnd` của một hóa đơn, xuất lại CSV, chạy ETL: có `rejects` `CONFLICT_KEY`, dòng `clean_transactions` cũ không đổi | 6.7 |
| `test_e2e_reconciliation_pass` | `reconcile` cho Verdict `PASS`, Handoff_State `MATCH`; ghi báo cáo vào `data/reports/` | 6.9, 5.10 |
| `test_e2e_raw_zone_untouched` | Mã băm mọi tệp dưới `data/raw/` không đổi so với `snapshot_raw()` | 6.8 |
| `test_e2e_full_run_with_branch_sources_balanced` | Chạy ETL cả ba nguồn (kèm dữ liệu mẫu chi nhánh có lỗi cố ý): `run_log` cân bằng | 6.5 |

## Data Models

### DDL hợp nhất `src/infrastructure/persistence/schema.sql`

```sql
-- ======================= b04_ocr =======================
CREATE SCHEMA IF NOT EXISTS b04_ocr;

CREATE TABLE IF NOT EXISTS b04_ocr.images (
    doc_id        TEXT PRIMARY KEY,
    path          TEXT NOT NULL,
    template_id   TEXT NOT NULL CHECK (template_id IN ('TPL1', 'TPL2')),
    split_set     TEXT NOT NULL CHECK (split_set IN ('dev', 'test')),
    quality_type  TEXT NOT NULL CHECK (quality_type IN ('clear', 'hard'))
);

CREATE TABLE IF NOT EXISTS b04_ocr.labels (
    doc_id      TEXT   PRIMARY KEY REFERENCES b04_ocr.images (doc_id),
    invoice_no  TEXT   NOT NULL,
    date        DATE   NOT NULL,
    vendor      TEXT   NOT NULL,
    total_vnd   BIGINT NOT NULL CHECK (total_vnd >= 0)
);

CREATE TABLE IF NOT EXISTS b04_ocr.extraction (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id        TEXT    NOT NULL REFERENCES b04_ocr.images (doc_id),
    field         TEXT    NOT NULL CHECK (field IN ('invoice_no', 'date', 'vendor', 'total_vnd')),
    raw           TEXT    NULL,
    normalized    TEXT    NULL,
    needs_review  BOOLEAN NOT NULL,
    CONSTRAINT uq_extraction_doc_field UNIQUE (doc_id, field)
);

CREATE TABLE IF NOT EXISTS b04_ocr.corrections (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id      TEXT        NOT NULL REFERENCES b04_ocr.images (doc_id),
    field       TEXT        NOT NULL CHECK (field IN ('invoice_no', 'date', 'vendor', 'total_vnd')),
    before_val  TEXT        NULL,
    after_val   TEXT        NOT NULL,
    edited_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_corrections_doc ON b04_ocr.corrections (doc_id, edited_at, id);

-- ======================= c02_staging, c02_clean =======================
CREATE SCHEMA IF NOT EXISTS c02_staging;
CREATE SCHEMA IF NOT EXISTS c02_clean;

CREATE TABLE IF NOT EXISTS c02_clean.run_log (
    run_id       TEXT        PRIMARY KEY,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    input_count  INT         NOT NULL CHECK (input_count >= 0),
    accepted     INT         NOT NULL CHECK (accepted   >= 0),
    rejected     INT         NOT NULL CHECK (rejected   >= 0),
    duplicates   INT         NOT NULL CHECK (duplicates >= 0),
    status       TEXT        NOT NULL CHECK (status IN ('SUCCESS', 'FAILED')),
    CONSTRAINT run_log_balanced_when_success
        CHECK (status <> 'SUCCESS' OR input_count = accepted + rejected + duplicates)
);

CREATE TABLE IF NOT EXISTS c02_clean.products (
    sku   TEXT PRIMARY KEY,
    name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS c02_clean.clean_transactions (
    branch_id    TEXT   NOT NULL,
    txn_id       TEXT   NOT NULL,
    date         DATE   NOT NULL,
    sku          TEXT   NOT NULL REFERENCES c02_clean.products (sku),
    qty          INT    NOT NULL CHECK (qty > 0),
    unit_vnd     BIGINT NOT NULL CHECK (unit_vnd >= 0),
    source_file  TEXT   NOT NULL,
    run_id       TEXT   NOT NULL REFERENCES c02_clean.run_log (run_id),
    PRIMARY KEY (branch_id, txn_id)
);
CREATE INDEX IF NOT EXISTS ix_clean_transactions_run_id ON c02_clean.clean_transactions (run_id);

CREATE TABLE IF NOT EXISTS c02_clean.rejects (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id    TEXT   NOT NULL REFERENCES c02_clean.run_log (run_id),
    source    TEXT   NOT NULL,
    row_no    INT    NOT NULL,
    reason    TEXT   NOT NULL CHECK (reason IN
              ('MISSING_KEY','BAD_DATE','INVALID_QTY','INVALID_PRICE','UNKNOWN_SKU','CONFLICT_KEY')),
    raw       JSONB  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rejects_run_id ON c02_clean.rejects (run_id);

CREATE TABLE IF NOT EXISTS c02_staging.staging_transactions (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        TEXT  NOT NULL REFERENCES c02_clean.run_log (run_id),
    source_file   TEXT  NOT NULL,
    row_no        INT   NOT NULL,
    branch_id     TEXT  NULL,
    txn_id        TEXT  NULL,
    date_raw      TEXT  NULL,
    sku           TEXT  NULL,
    qty_raw       TEXT  NULL,
    unit_vnd_raw  TEXT  NULL,
    raw_payload   JSONB NOT NULL,
    CONSTRAINT uq_staging_run_source_row UNIQUE (run_id, source_file, row_no)
);
CREATE INDEX IF NOT EXISTS ix_staging_run_id ON c02_staging.staging_transactions (run_id);
```

Ghi chú:
- Phần `b04_ocr` làm rõ các `CHECK` chưa nêu ở spec 01: `template_id` thuộc `TPL1`, `TPL2`; `corrections.field` thuộc 4 trường. Thứ tự đối tượng thỏa khóa ngoại: `images` trước `labels`, `extraction`, `corrections`; `run_log` trước `clean_transactions`, `rejects`, `staging_transactions`.
- Phần C02 giữ nguyên văn bản DDL của spec 02. Nếu hai tệp lệch, tệp này là bản chốt.
- Mọi đối tượng dùng `IF NOT EXISTS`. Không có lệnh `DROP` trong `schema.sql`; `DROP SCHEMA ... CASCADE` chỉ xuất hiện trong fixture kiểm thử.

### `ReconciliationReport` ghi ra tệp

`data/reports/integration_<run_id>.json` có các khóa `run_id`, `verdict`, `notes`, `handoff` (`state`, `exported_count`, `staged_count`), `etl` (`status`, `input_count`, `accepted`, `rejected`, `duplicates`, `balanced`, `by_source`, `rejects_by_reason`), `ocr` (`split_set`, `overall`, `by_quality`, `skipped_unlabeled`, `limitations`). Tệp `.md` trình bày cùng nội dung dạng bảng. Nội dung không chứa thời gian để cùng dữ liệu cho cùng tệp.

## Error Handling

| Tình huống | Hành vi |
| :--- | :--- |
| Invoice_CSV chưa có | Preflight `CSV_MISSING`; tab C02 hiển thị cảnh báo và vô hiệu nút chạy nếu nguồn `ocr_source` được chọn. |
| Invoice_CSV thiếu cột | Preflight `MISSING_COLUMNS`; nếu vẫn chạy, ETL ném `SourceSchemaError` và không nạp gì. |
| `products.csv` thiếu `OCR_INVOICE` | Preflight `MISSING_OCR_SKU`; nếu vẫn chạy, dòng OCR bị cách ly `UNKNOWN_SKU`. |
| Chưa có lần ETL thành công | `reconcile` trả Verdict `NO_RUN`, tab hiển thị thông tin. |
| ETL mất cân bằng hoặc `FAILED` | Verdict `FAIL`, tab hiển thị lỗi, không có `PASS`. |
| CSV xuất lại sau ETL | `Handoff_State = MISMATCH`, Verdict `FAIL`, ghi chú nhắc chạy lại ETL. |
| Lỗi nghiệp vụ trong use case | Tab hiển thị `st.error`, ứng dụng vẫn chạy. |
| Không kết nối được DB khi dựng dịch vụ | `app.py` hiển thị `st.error` kèm hướng dẫn `docker compose up` và dừng bằng `st.stop()`. |
| `Schema_Applier` lỗi kết nối | Thoát mã `1` kèm nguyên nhân. |
| Docker, Tesseract hoặc DSN kiểm thử thiếu | E2E dùng `pytest.skip` với lý do rõ ràng. |
| Ghi vào `data/raw/` | `RawDataProtectedError` từ `PathGuard`. |

## Testing Strategy

Công cụ: `pytest`, `hypothesis` (tối thiểu 100 ví dụ mỗi property), `streamlit.testing.v1.AppTest`, `PyYAML` để kiểm tra `docker-compose.yml`.

| Loại | Phạm vi | Ghi chú |
| :--- | :--- | :--- |
| Hợp đồng (`tests/integration/test_handoff_contract.py`) | Ghi CSV bằng `FileIO`, đọc bằng `YamlContractLoader`, `FileSourceReader`, `map_row`, `validate_staging_row`; so `INVOICE_CSV_COLUMNS` với `required_columns`; BOM; ký tự đặc biệt; thiếu cột | Không cần DB |
| Cấu hình (`tests/unit/test_compose_file.py`) | Phân tích `docker-compose.yml`: ảnh `postgres:16`, healthcheck, không có mật khẩu viết sẵn, cổng gắn `127.0.0.1`, volume `schema.sql` chỉ đọc, `.env` có trong `.gitignore`, `.env.example` đủ biến | Không cần Docker |
| Schema (`tests/integration/test_full_schema.py`) | Áp dụng hai lần; đủ 3 schema và 9 bảng; `raw` và `raw_payload` là `jsonb`; khóa chính `(branch_id, txn_id)`; `CHECK` cân bằng của `run_log` | `skipif` thiếu `C02_TEST_DSN` |
| Unit | Quy tắc `domain/integration`, `HandoffService` với bản giả, `IntegrationReportWriter` | Không cần DB |
| UI | `AppTest` cho `app.py`, `page_reconciliation.py` và panel Preflight của `page_c02_etl.py` với `IntegrationServices` giả tiêm qua `session_state` | Logic ở `application` |
| Kiến trúc | Mở rộng `tests/unit/test_architecture.py`: `domain/integration` không import thư viện cấm, `application/integration` không có SQL, `ui/app.py` và `page_reconciliation.py` không import `psycopg` hay `src.infrastructure` | AST |
| E2E | `tests/e2e/test_ocr_to_etl_flow.py` như bảng trên | `skipif` thiếu DSN; biến thể Tesseract bỏ qua nếu thiếu |

Ánh xạ yêu cầu sang bài kiểm thử chính:

| Yêu cầu | Bài kiểm thử |
| :--- | :--- |
| 1.1 đến 1.8 | `test_handoff_contract.py`, Property 1 |
| 1.9, 5.9 | `test_handoff_service.py`, Property 3 |
| 2.1 đến 2.6 | `test_compose_file.py`; kiểm tra thủ công `docker compose up` được ghi trong README |
| 2.7, 2.8 | `tests/unit/test_apply_schema_cli.py`, `tests/integration/test_full_schema.py` |
| 3.1 đến 3.8 | `test_full_schema.py` |
| 4.1 đến 4.11 | `test_app.py`, `test_page_reconciliation.py`, `test_page_c02_etl_handoff.py` |
| 5.1 đến 5.8, 5.11 | `test_handoff_service.py`, Property 2 |
| 5.10 | `test_handoff_service.py` (ghi báo cáo), E2E |
| 6.x | `test_ocr_to_etl_flow.py` |
| 7.x | `test_architecture.py`, kiểm tra thủ công `README.md` và `.ai-context.md` |

## Correctness Properties

Thư viện: `hypothesis`. Mỗi property là một bài `@given` với `@settings(max_examples=100)` trở lên, gắn nhãn `# Feature: 03-integration-and-report, Property N: <tên>`. Các tiêu chí dạng ví dụ, ca biên, tích hợp và smoke được kiểm bằng các bài ở mục Testing Strategy.

### Property 1: Hóa đơn đi qua hợp đồng B04 sang C02 không đổi giá trị

*For any* danh sách hóa đơn hợp lệ có `invoice_no` duy nhất, ngày có thật, `vendor` không rỗng (gồm chữ tiếng Việt có dấu, dấu phẩy, dấu nháy kép và khoảng trắng ở giữa) và `total_vnd` nguyên không âm, việc ghi bằng `FileIO.write_invoices_csv` (có hoặc không thêm BOM UTF-8 vào đầu tệp), đọc bằng `FileSourceReader`, rồi chạy `map_row` và `validate_staging_row` theo `ocr_source.yaml` SHALL cho đúng một ứng viên sạch cho mỗi hóa đơn, với khóa `(SRC_OCR, invoice_no)`, `date`, `unit_vnd = total_vnd`, `qty = 1`, `sku = OCR_INVOICE`, `raw_payload["vendor"]` bằng `vendor` ban đầu, và không có `RejectRecord` nào.

**Validates: Requirements 1.2, 1.5, 1.6**

### Property 2: Quy tắc Handoff_Check và Verdict

*For any* cặp `(exported_count, staged_count)` gồm số nguyên không âm hoặc `None`, `check_handoff` SHALL trả `NOT_RUN` khi `staged_count` là `None` hoặc `0`, trả `MATCH` khi cả hai là số và bằng nhau, và trả `MISMATCH` ở mọi trường hợp còn lại; *for any* `QualityReport` hoặc `None` và `HandoffCheck` bất kỳ, `decide_verdict` SHALL trả `NO_RUN` khi báo cáo ETL là `None`, trả `PASS` khi và chỉ khi `status = SUCCESS`, `balanced` đúng và `state` khác `MISMATCH`, và trả `FAIL` ở mọi trường hợp còn lại; và Verdict SHALL không đổi khi thay `EvaluationReport` bất kỳ.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**

### Property 3: Kết quả Preflight khớp tập cột và tập SKU

*For any* tiêu đề CSV (hoặc `None`), số dòng, danh sách `required_columns` và tập SKU, `evaluate_preflight` SHALL cho `csv_exists` bằng `header is not None`, `missing_columns` bằng đúng các cột thuộc `required_columns` không có trong tiêu đề theo thứ tự của `required_columns`, `ocr_sku_present` bằng việc `OCR_INVOICE` thuộc tập SKU, và `problems` SHALL chứa `CSV_MISSING` khi không có tệp, `MISSING_COLUMNS` khi `missing_columns` không rỗng, `MISSING_OCR_SKU` khi thiếu SKU; và `ready` SHALL đúng khi và chỉ khi `problems` không chứa mã nào trong ba mã đó.

**Validates: Requirements 1.9, 5.9**
