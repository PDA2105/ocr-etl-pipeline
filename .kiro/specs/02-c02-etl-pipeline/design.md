# Design Document

## Overview

C02 đọc nhiều nguồn giao dịch theo hợp đồng YAML, ánh xạ về schema chuẩn, kiểm tra từng dòng, phân loại trùng và xung đột khóa, rồi nạp vào PostgreSQL trong một `TRANSACTION`. Ngôn ngữ triển khai là Python 3.11+. Thiết kế dùng lại `PostgresDb`, `PathGuard` và `schema.sql` của spec `01-b04-ocr-pipeline`.

Các quyết định chính:

1. **Toàn bộ quy tắc nghiệp vụ là hàm thuần trong `domain/c02_etl/rules.py`**: ánh xạ dòng, phân tích ngày/số, kiểm tra, phân loại trùng, kiểm tra cân bằng, tính `Run_ID`. Nhờ vậy kiểm thử được bằng property-based testing mà không cần DB hay tệp.
2. **Phân loại hai bước.** Bước 1 kiểm tra từng dòng độc lập (ra ứng viên sạch hoặc `Reject`). Bước 2 chỉ phân loại các ứng viên sạch theo `Transaction_Key` (chấp nhận, trùng, xung đột). Dòng đã bị bước 1 loại không tham gia bước 2.
3. **Xung đột không bao giờ tự chọn.** Nếu một khóa có từ hai nội dung khác nhau, mọi dòng của khóa đó bị cách ly `CONFLICT_KEY`, kể cả dòng trùng chính xác nằm cùng nhóm. Nếu khóa đã có trong `clean_transactions` với nội dung khác, dòng mới bị cách ly và bản ghi cũ giữ nguyên.
4. **`Run_ID` xác định từ dấu vân tay đầu vào** (SHA-256 của các tệp nguồn, `products.csv` và hợp đồng). Chạy lại cùng đầu vào cho cùng `Run_ID`. Loader xóa dữ liệu cũ của `Run_ID` đó rồi nạp lại trong cùng giao dịch, nên trạng thái cuối giống hệt lần đầu và `run_log` có cùng số đếm. Đầu vào đổi nội dung thì `Run_ID` đổi, và các khóa đã nạp trước đó được đối chiếu như dữ liệu hiện có (trùng hoặc xung đột).
5. **`application` không chứa SQL.** Use case mở giao dịch qua cổng `EtlRepositoryPort.transaction()` và gọi các phương thức nghiệp vụ của giao dịch. Mọi câu SQL nằm ở `infrastructure/persistence/etl_repository.py`. Nếu khối `with` ném ngoại lệ, giao dịch `ROLLBACK`.
6. **Lần chạy thất bại ghi `run_log` `FAILED` dưới `run_id` riêng** (`FAILED-<Run_ID>-<UTC yyyymmddHHMMSS>`) trong một giao dịch nhỏ sau khi `ROLLBACK`, để không đè lên dòng `SUCCESS` của cùng `Run_ID`.
7. **Kiểm tra cân bằng hai lớp.** Lớp 1 ở bộ nhớ trước khi ghi (`check_balance`). Lớp 2 ở DB: ràng buộc `CHECK` trên `run_log` cho `SUCCESS`, và bước xác minh số dòng trước `COMMIT`.
8. **Báo cáo đọc từ DB**, dùng `staging_transactions` (đủ mọi dòng đầu vào) để suy ra số đếm theo từng tệp nguồn: `duplicates = input - accepted - rejected`.
9. **Composition root** là `src/bootstrap.py` (thêm `build_c02_services`). Presentation chỉ nhận `C02Services`.

Giả định ánh xạ nguồn OCR: `txn_id` là `invoice_no`, `unit_vnd` là `total_vnd`, hằng `qty = 1`, hằng `sku = OCR_INVOICE`, `branch_id = SRC_OCR`.

## Architecture

```mermaid
flowchart LR
    subgraph presentation
        UI["ui/page_c02_etl.py"]
        CLI["cli/run_c02_pipeline.py"]
    end
    subgraph application["application/c02_etl"]
        RUN["run_etl_pipeline.py"]
        REP["generate_quality_report.py"]
        PORTS["ports.py (Protocol)"]
        SVC["services.py"]
    end
    subgraph domain["domain/c02_etl"]
        MD["models.py"]
        RL["rules.py"]
    end
    subgraph infrastructure
        SM["etl/schema_mapper.py"]
        FR["etl/file_readers.py"]
        RW["etl/report_writer.py"]
        CFG["config/c02_settings_loader.py"]
        REPO["persistence/etl_repository.py"]
        DB["persistence/postgres_db.py"]
        DDL["persistence/schema.sql"]
    end
    BOOT["src/bootstrap.py"]
    UI --> RUN & REP
    CLI --> RUN & REP
    RUN & REP --> RL & MD
    RUN & REP -.-> PORTS
    SM & FR & RW & REPO -.implements.-> PORTS
    SM & FR & RW & REPO --> MD
    REPO --> DB --> DDL
    BOOT --> SM & FR & RW & REPO & CFG
```

Luồng một lần chạy:

```mermaid
sequenceDiagram
    participant P as presentation
    participant U as RunEtlPipeline
    participant C as ContractLoaderPort
    participant R as SourceReaderPort
    participant D as domain.rules
    participant T as EtlTransaction
    P->>U: run(source_names)
    U->>C: load_all()
    C-->>U: contracts
    U->>R: read_products() / read(contract)
    R-->>U: products, SourceData
    U->>D: missing_required_columns (SourceSchemaError nếu thiếu)
    U->>D: map_row + validate_staging_row cho từng dòng
    U->>D: compute_run_id(fingerprints)
    U->>T: BEGIN, lock, purge_run, upsert_products
    U->>T: fetch_existing(keys)
    U->>D: classify_batch(candidates, existing)
    U->>D: build_summary + check_balance
    U->>T: upsert_run_log, insert_staging, insert_rejects, insert_clean
    U->>T: count_by_run (xác minh)
    T-->>U: COMMIT (hoặc ROLLBACK khi lỗi)
    U-->>P: RunResult
```

### Cấu trúc thư mục triển khai

```text
configs/
├── settings.yaml                      # thêm mục c02
└── schemas/{ocr_source.yaml, branch_a.yaml, branch_b.yaml}
scripts/generate_c02_sample_data.py
src/
├── bootstrap.py                       # thêm build_c02_services
├── domain/c02_etl/{models.py, rules.py}
├── application/c02_etl/{ports.py, services.py, run_etl_pipeline.py, generate_quality_report.py}
├── infrastructure/
│   ├── config/c02_settings_loader.py
│   ├── etl/{file_readers.py, schema_mapper.py, report_writer.py}
│   └── persistence/{schema.sql, etl_repository.py}
└── presentation/{ui/page_c02_etl.py, cli/run_c02_pipeline.py}
tests/{unit, integration, e2e, fakes}
```

Các tệp `ports.py`, `services.py`, `report_writer.py`, `c02_settings_loader.py` là tệp hỗ trợ ngoài cây thư mục gốc của tài liệu thiết kế, cần cho việc đảo phụ thuộc và nối các tầng.

## Components and Interfaces

### Hợp đồng dữ liệu `configs/schemas/*.yaml`

```yaml
# branch_a.yaml (tên cột nguồn theo đề: txn, day, sku, qty, unit_vnd)
name: branch_a
path: data/raw/c02_sources/branch_a.csv
format: csv                  # csv | xlsx
encoding: utf-8
delimiter: ","
sheet: null                  # tên sheet khi format = xlsx
required_columns: [txn, day, sku, qty, unit_vnd]
columns:                     # trường chuẩn -> tên cột nguồn
  txn_id: txn
  date: day
  sku: sku
  qty: qty
  unit_vnd: unit_vnd
constants:                   # trường chuẩn nhận giá trị hằng
  branch_id: SRC_A
date_formats: ["%d/%m/%Y"]
unit_scale: 1                # nhân với giá đã phân tích (ví dụ 1000 nếu nguồn tính theo nghìn đồng)
```

```yaml
# branch_b.yaml (tên cột nguồn theo đề: id, date, item, quantity, price)
name: branch_b
path: data/raw/c02_sources/branch_b.xlsx
format: xlsx
encoding: utf-8
delimiter: ","
sheet: Sheet1                # tên sheet thật của tệp mẫu
required_columns: [id, date, item, quantity, price]
columns:
  txn_id: id
  date: date
  sku: item
  qty: quantity
  unit_vnd: price
constants:
  branch_id: SRC_B
date_formats: ["%Y-%m-%d"]   # định dạng ngày của nguồn B; chỉnh theo tệp mẫu thật nếu khác
unit_scale: 1
```

```yaml
# ocr_source.yaml
name: ocr_source
path: data/processed/ocr_invoices.csv
format: csv
encoding: utf-8
delimiter: ","
required_columns: [doc_id, invoice_no, date, vendor, total_vnd]
columns: {txn_id: invoice_no, date: date, unit_vnd: total_vnd}
constants: {branch_id: SRC_OCR, sku: OCR_INVOICE, qty: "1"}
date_formats: ["%Y-%m-%d"]
unit_scale: 1
```

Quy tắc hợp lệ của hợp đồng: có `name`, `path`, `format`, `required_columns`, `date_formats` không rỗng, `unit_scale >= 1`; mỗi trường chuẩn trong `branch_id, txn_id, date, sku, qty, unit_vnd` phải có trong `columns` hoặc `constants`; mọi cột nguồn trong `columns` phải có trong `required_columns`.

### `src/domain/c02_etl/models.py`

```python
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Mapping

Canonical = Literal["branch_id", "txn_id", "date", "sku", "qty", "unit_vnd"]
CANONICAL_FIELDS: tuple[Canonical, ...] = ("branch_id", "txn_id", "date", "sku", "qty", "unit_vnd")
ReasonCode = Literal["MISSING_KEY", "BAD_DATE", "INVALID_QTY", "INVALID_PRICE", "UNKNOWN_SKU", "CONFLICT_KEY"]
REASON_PRIORITY: tuple[ReasonCode, ...] = ("MISSING_KEY", "BAD_DATE", "INVALID_QTY", "INVALID_PRICE", "UNKNOWN_SKU")
RunStatus = Literal["SUCCESS", "FAILED"]
TxnKey = tuple[str, str]                      # (branch_id, txn_id)

class ContractError(Exception):               # Requirement 1.2
    def __init__(self, file: str, key: str, message: str) -> None: ...
class SourceFileError(Exception): ...         # Requirement 1.5
class SourceSchemaError(Exception):           # Requirement 1.4 (TC02)
    def __init__(self, source: str, missing: list[str]) -> None: ...
class ReconciliationError(Exception):         # Requirement 8.3 (TC16)
    def __init__(self, summary: "RunSummary") -> None: ...
class EtlLoadError(Exception): ...            # lỗi khi ghi DB, bọc ngoại lệ hạ tầng

@dataclass(frozen=True)
class SourceContract:
    name: str
    path: str                                  # tương đối so với thư mục gốc dự án
    fmt: Literal["csv", "xlsx"]
    encoding: str
    delimiter: str
    sheet: str | None
    required_columns: tuple[str, ...]
    columns: Mapping[Canonical, str]
    constants: Mapping[Canonical, str]
    date_formats: tuple[str, ...]
    unit_scale: int

@dataclass(frozen=True)
class Product:
    sku: str
    name: str

@dataclass(frozen=True)
class RawRow:
    row_no: int                                # từ 1, không tính tiêu đề
    data: Mapping[str, str | None]             # tên cột nguồn -> giá trị gốc ('' thành None sau strip)

@dataclass(frozen=True)
class SourceData:
    contract_name: str
    source_file: str                           # tên tệp, không gồm thư mục
    header: tuple[str, ...]
    rows: tuple[RawRow, ...]

@dataclass(frozen=True)
class StagingRow:
    source_file: str
    row_no: int
    branch_id: str | None
    txn_id: str | None
    date_raw: str | None
    sku: str | None
    qty_raw: str | None
    unit_vnd_raw: str | None
    raw_payload: Mapping[str, str | None]      # Source_Row gốc, lossless

@dataclass(frozen=True)
class RowContent:
    date: date
    sku: str
    qty: int
    unit_vnd: int

@dataclass(frozen=True)
class CleanCandidate:
    key: TxnKey
    content: RowContent
    source_file: str
    row_no: int
    raw_payload: Mapping[str, str | None]

@dataclass(frozen=True)
class RejectRecord:
    source_file: str                           # lưu vào rejects.source
    row_no: int
    reason: ReasonCode
    raw: Mapping[str, str | None]

@dataclass(frozen=True)
class ValidationOutcome:
    candidate: CleanCandidate | None
    reject: RejectRecord | None                # đúng một trong hai khác None

@dataclass(frozen=True)
class Classification:
    accepted: tuple[CleanCandidate, ...]
    duplicates: tuple[CleanCandidate, ...]
    conflicts: tuple[CleanCandidate, ...]

@dataclass(frozen=True)
class CleanTransaction:
    branch_id: str
    txn_id: str
    date: date
    sku: str
    qty: int
    unit_vnd: int
    source_file: str
    run_id: str

@dataclass(frozen=True)
class RunSummary:
    run_id: str
    input_count: int
    accepted: int
    rejected: int
    duplicates: int
    status: RunStatus
    @property
    def balanced(self) -> bool: ...            # input_count == accepted + rejected + duplicates

@dataclass(frozen=True)
class RunPlan:
    summary: RunSummary
    staging: tuple[StagingRow, ...]
    rejects: tuple[RejectRecord, ...]
    clean: tuple[CleanTransaction, ...]

@dataclass(frozen=True)
class SourceStats:
    source_file: str
    input_count: int
    accepted: int
    rejected: int
    duplicates: int

@dataclass(frozen=True)
class QualityReport:
    run_id: str
    status: RunStatus
    input_count: int
    accepted: int
    rejected: int
    duplicates: int
    balanced: bool
    by_source: tuple[SourceStats, ...]
    rejects_by_reason: Mapping[str, int]
```

### `src/domain/c02_etl/rules.py`

Chỉ dùng `re`, `datetime`, `hashlib`, `json`, `dataclasses`, `collections`. Không I/O.

```python
def missing_required_columns(contract: SourceContract, header: Sequence[str]) -> list[str]: ...  # TC02

def clean_cell(value: str | None) -> str | None: ...          # strip; '' -> None

def parse_date_by_formats(raw: str | None, formats: Sequence[str]) -> date | None: ...  # TC03, TC04
def to_iso(d: date) -> str: ...
def parse_qty(raw: str | None) -> int | None: ...             # '3' -> 3; '2.5', 'abc', None -> None
def parse_unit_vnd(raw: str | None, scale: int = 1) -> int | None: ...
    # '125.000' / '125,000' / '125000' -> 125000 * scale; '-1' -> -scale; không phải số nguyên -> None

def map_row(contract: SourceContract, source_file: str, row: RawRow) -> StagingRow: ...
    # trường chuẩn lấy từ columns (giá trị ô) hoặc constants; raw_payload = dict(row.data)

def validate_staging_row(
    row: StagingRow, contract: SourceContract, known_skus: AbstractSet[str]
) -> ValidationOutcome: ...
    # thứ tự REASON_PRIORITY; đúng một lý do cho dòng lỗi (TC04, TC05, TC06, TC11)

def content_key(candidate: CleanCandidate) -> tuple[TxnKey, RowContent]: ...

def classify_batch(
    candidates: Sequence[CleanCandidate], existing: Mapping[TxnKey, RowContent]
) -> Classification: ...
    # nhóm theo khóa (giữ thứ tự xuất hiện):
    #  - khóa có >= 2 nội dung khác nhau trong lô            -> mọi dòng: conflicts
    #  - khóa có trong existing, nội dung khác               -> mọi dòng: conflicts
    #  - khóa có trong existing, cùng nội dung               -> mọi dòng: duplicates
    #  - khóa mới, 1 nội dung, k dòng                        -> dòng đầu: accepted, k-1 dòng: duplicates

def conflict_reject(candidate: CleanCandidate) -> RejectRecord: ...   # reason = CONFLICT_KEY

def build_summary(
    run_id: str, input_count: int, accepted: int, rejected: int, duplicates: int
) -> RunSummary: ...                       # status SUCCESS khi cân bằng, ngược lại FAILED

def check_balance(summary: RunSummary) -> None: ...        # ném ReconciliationError (TC16)

def to_clean_transaction(candidate: CleanCandidate, run_id: str) -> CleanTransaction: ...

def contract_digest(contract: SourceContract) -> str: ...  # SHA-256 của JSON chuẩn tắc (sort_keys)
def compute_run_id(fingerprints: Mapping[str, str]) -> str: ...
    # fingerprints: tên nguồn/'products' -> chuỗi (digest tệp + digest hợp đồng)
    # 'RUN-' + sha256(json sort_keys)[:16]; không phụ thuộc thứ tự khóa
def failed_run_id(run_id: str, at: datetime) -> str: ...   # 'FAILED-<run_id>-<yyyymmddHHMMSS>'

def derive_source_stats(
    staged: Mapping[str, int], accepted: Mapping[str, int], rejected: Mapping[str, int]
) -> tuple[SourceStats, ...]: ...          # duplicates = staged - accepted - rejected
```

### `src/infrastructure/etl/schema_mapper.py`

```python
def parse_contract(data: Mapping[str, object], file: str) -> SourceContract: ...   # ContractError
def load_contracts(schemas_dir: Path) -> list[SourceContract]: ...                 # *.yaml, sắp theo name

class YamlContractLoader:   # implements ContractLoaderPort
    def __init__(self, schemas_dir: Path) -> None: ...
    def load_all(self) -> list[SourceContract]: ...
```

### `src/infrastructure/etl/file_readers.py`

```python
class FileSourceReader:   # implements SourceReaderPort, chỉ đọc
    def __init__(self, project_root: Path, products_csv: Path) -> None: ...
    def read(self, contract: SourceContract) -> SourceData: ...
        # đọc CSV/XLSX bằng pandas với dtype=str, keep_default_na=False; header lấy trước khi ánh xạ;
        # thiếu tệp -> SourceFileError; row_no từ 1; strip ô, '' -> None
    def read_products(self) -> list[Product]: ...      # cột sku, name; thiếu cột -> SourceSchemaError('products', ...)
    def file_digest(self, contract: SourceContract) -> str: ...     # SHA-256 nội dung tệp
    def products_digest(self) -> str: ...
```

### `src/infrastructure/etl/report_writer.py`

```python
class ReportWriter:   # implements ReportWriterPort
    def __init__(self, guard: PathGuard) -> None: ...
    def write(self, report: QualityReport, reports_dir: Path) -> list[Path]: ...
        # c02_quality_<run_id>.json và .md; ghi qua PathGuard
```

### `src/infrastructure/config/c02_settings_loader.py`

```python
@dataclass(frozen=True)
class C02Settings:
    project_root: Path
    raw_root: Path                  # data/raw
    schemas_dir: Path               # configs/schemas
    products_csv: Path              # data/raw/c02_sources/products.csv
    reports_dir: Path               # data/reports
    database_dsn: str               # biến môi trường C02_DSN

def load_c02_settings(path: Path = Path("configs/settings.yaml")) -> C02Settings: ...
```

### `src/infrastructure/persistence/etl_repository.py`

```python
class PgEtlTransaction:   # implements EtlTransaction
    def lock(self) -> None: ...                                  # pg_advisory_xact_lock(hằng số C02)
    def purge_run(self, run_id: str) -> None: ...                # xóa clean, rejects, staging của run_id
    def upsert_products(self, products: Sequence[Product]) -> None: ...
    def fetch_existing(self, keys: Collection[TxnKey]) -> dict[TxnKey, RowContent]: ...
    def upsert_run_log(self, summary: RunSummary) -> None: ...
    def insert_staging(self, run_id: str, rows: Sequence[StagingRow]) -> None: ...
    def insert_rejects(self, run_id: str, rejects: Sequence[RejectRecord]) -> None: ...   # raw -> JSONB
    def insert_clean(self, rows: Sequence[CleanTransaction]) -> None: ...
    def count_by_run(self, run_id: str) -> tuple[int, int]: ...  # (clean, rejects)

class EtlRepository:   # implements EtlRepositoryPort
    def __init__(self, db: PostgresDb) -> None: ...
    @contextmanager
    def transaction(self) -> Iterator[PgEtlTransaction]: ...     # COMMIT hoặc ROLLBACK
    def record_failed_run(self, failed_id: str, summary: RunSummary) -> None: ...  # giao dịch riêng
    def get_run(self, run_id: str) -> RunSummary | None: ...
    def latest_run_id(self) -> str | None: ...                   # SUCCESS mới nhất theo started_at
    def staged_counts_by_source(self, run_id: str) -> dict[str, int]: ...
    def accepted_counts_by_source(self, run_id: str) -> dict[str, int]: ...
    def reject_counts_by_source(self, run_id: str) -> dict[str, int]: ...
    def reject_counts_by_reason(self, run_id: str) -> dict[str, int]: ...
    def list_rejects(self, run_id: str, limit: int = 200) -> list[RejectRecord]: ...
```

`fetch_existing` dùng `WHERE (branch_id, txn_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))`. Mọi câu lệnh dùng tham số hóa `%s`. `insert_*` dùng `executemany` hoặc `COPY`.

### `src/application/c02_etl/ports.py` và `services.py`

```python
class ContractLoaderPort(Protocol):
    def load_all(self) -> list[SourceContract]: ...
class SourceReaderPort(Protocol):
    def read(self, contract: SourceContract) -> SourceData: ...
    def read_products(self) -> list[Product]: ...
    def file_digest(self, contract: SourceContract) -> str: ...
    def products_digest(self) -> str: ...
class EtlTransaction(Protocol): ...          # các phương thức của PgEtlTransaction
class EtlRepositoryPort(Protocol):
    def transaction(self) -> ContextManager[EtlTransaction]: ...
    def record_failed_run(self, failed_id: str, summary: RunSummary) -> None: ...
    # cùng các hàm truy vấn báo cáo như EtlRepository
class ReportWriterPort(Protocol):
    def write(self, report: QualityReport, reports_dir: Path) -> list[Path]: ...

@dataclass(frozen=True)
class C02Services:                           # services.py
    run_pipeline: "RunEtlPipeline"
    report: "GenerateQualityReport"
```

### `src/application/c02_etl/run_etl_pipeline.py`

```python
@dataclass(frozen=True)
class RunResult:
    summary: RunSummary
    rejects_by_reason: dict[str, int]

class RunEtlPipeline:
    def __init__(self, contracts: ContractLoaderPort, reader: SourceReaderPort,
                 repo: EtlRepositoryPort, now: Callable[[], datetime] = utc_now) -> None: ...
    def run(self, source_names: Sequence[str] | None = None) -> RunResult: ...
```

Trình tự `run`:
1. `contracts.load_all()`, lọc theo `source_names` (tên lạ thì `ContractError`).
2. `reader.read_products()` và `reader.read(contract)` cho từng nguồn. Với mỗi nguồn gọi `missing_required_columns`; có cột thiếu thì ném `SourceSchemaError` (chưa mở giao dịch, chưa ghi gì). Khi đó gọi `repo.record_failed_run` với số đếm 0.
3. `map_row` và `validate_staging_row` cho từng dòng. `input_count` là tổng số dòng đọc được.
4. `compute_run_id` từ `file_digest`, `contract_digest` và `products_digest`.
5. `with repo.transaction() as tx`: `tx.lock()`, `tx.purge_run(run_id)`, `tx.upsert_products(products)`, `tx.fetch_existing(keys)`, `classify_batch`, tạo `RunPlan`, `check_balance`, `tx.upsert_run_log`, `tx.insert_staging`, `tx.insert_rejects` (gồm dòng `CONFLICT_KEY`), `tx.insert_clean`, rồi xác minh `tx.count_by_run(run_id) == (accepted, rejected)`; sai thì ném `EtlLoadError`.
6. Bất kỳ ngoại lệ nào trong bước 5 làm giao dịch `ROLLBACK`. Sau đó `repo.record_failed_run(failed_run_id(...), summary_FAILED)` rồi ném lại ngoại lệ gốc (`ReconciliationError` hoặc `EtlLoadError`).

### `src/application/c02_etl/generate_quality_report.py`

```python
class GenerateQualityReport:
    def __init__(self, repo: EtlRepositoryPort, writer: ReportWriterPort, reports_dir: Path) -> None: ...
    def build(self, run_id: str | None = None) -> QualityReport: ...   # None -> latest_run_id()
    def run(self, run_id: str | None = None) -> tuple[QualityReport, list[Path]]: ...
```

### `src/presentation/cli/run_c02_pipeline.py`

```python
def build_parser() -> argparse.ArgumentParser: ...   # --config, --source (lặp lại), --no-report
def main(argv: Sequence[str] | None = None) -> int: ...
    # 0 SUCCESS; 1 ReconciliationError hoặc EtlLoadError; 2 ContractError, SourceSchemaError, SourceFileError
```

### `src/presentation/ui/page_c02_etl.py`

```python
def render_etl_page(services: C02Services) -> None: ...
    # st.multiselect nguồn; nút Chạy -> services.run_pipeline.run; st.metric 4 bộ đếm và trạng thái;
    # bảng số dòng lỗi theo reason; lỗi nghiệp vụ hiển thị bằng st.error
```

### `src/bootstrap.py`

```python
def build_c02_services(settings: C02Settings) -> C02Services: ...
```

### `scripts/generate_c02_sample_data.py`

Công cụ phát triển, ngoài 4 tầng. Chỉ tạo mới tệp trong `data/raw/c02_sources/` (mở bằng chế độ `"x"`), không bao giờ ghi đè.

```python
def build_products() -> list[Product]: ...        # gồm SKU 'OCR_INVOICE'
def build_branch_a_rows(seed: int = 42) -> list[dict[str, str]]: ...
def build_branch_b_rows(seed: int = 42) -> list[dict[str, str]]: ...
    # gồm dòng hợp lệ, trùng chính xác, xung đột khóa, ngày sai, giá âm, SKU lạ, trùng txn_id khác chi nhánh
def write_sources(out_dir: Path) -> None: ...     # FileExistsError nếu tệp đã có
def main(argv: Sequence[str] | None = None) -> int: ...
```

## Data Models

### DDL PostgreSQL (`src/infrastructure/persistence/schema.sql`, phần C02)

Phần C02 được thêm sau phần `b04_ocr` của spec 01 trong cùng tệp. Thứ tự tạo bảng tuân thủ khóa ngoại.

```sql
-- ===================== C02: c02_staging, c02_clean =====================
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

Ghi chú về DDL:
- `run_log` phải tạo trước vì `clean_transactions`, `rejects` và `staging_transactions` tham chiếu nó. Vì vậy `upsert_run_log` chạy đầu tiên trong giao dịch nạp.
- `CHECK run_log_balanced_when_success` buộc cân bằng ở tầng DB (Requirement 8.7).
- `UNIQUE (run_id, source_file, row_no)` chặn nạp trùng cùng một dòng.
- Danh sách `reason` gồm 6 mã đã chốt, bắt buộc có `INVALID_PRICE` (khớp TC11) và `CONFLICT_KEY` (khớp TC08, TC14), cùng `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `UNKNOWN_SKU`.
- Không dùng `ON DELETE CASCADE`. `purge_run` xóa theo thứ tự `clean_transactions`, `rejects`, `staging_transactions`, rồi giữ nguyên dòng `run_log` để cập nhật.

### Bản đồ lưu trữ

| Thực thể miền | Bảng | Ghi chú |
| :--- | :--- | :--- |
| `StagingRow` | `c02_staging.staging_transactions` | Mọi dòng của lần chạy, kể cả dòng bị cách ly |
| `CleanTransaction` | `c02_clean.clean_transactions` | Khóa `(branch_id, txn_id)` |
| `RejectRecord` | `c02_clean.rejects` | `source` là tên tệp, `raw` là `JSONB` |
| `RunSummary` | `c02_clean.run_log` | `FAILED` dưới `run_id` riêng |
| `Product` | `c02_clean.products` | Thêm mới hoặc cập nhật theo `sku` |

Tệp trên đĩa:

| Đường dẫn | Nội dung | Ghi bởi |
| :--- | :--- | :--- |
| `data/reports/c02_quality_<run_id>.json` và `.md` | Báo cáo chất lượng và cân bằng | `ReportWriter` |

## Error Handling

| Tình huống | Ngoại lệ hoặc kết quả | Hành vi |
| :--- | :--- | :--- |
| Hợp đồng YAML sai | `ContractError(file, key, message)` | Dừng trước khi đọc nguồn. CLI mã `2`. |
| Thiếu tệp nguồn | `SourceFileError` | Không ghi gì. CLI mã `2`. |
| Thiếu cột bắt buộc | `SourceSchemaError(source, missing)` | Không mở giao dịch nạp. Ghi `run_log` `FAILED` với số đếm 0. CLI mã `2`. |
| Dòng sai miền | `RejectRecord` với một `ReasonCode` | Vào `rejects`, không vào `clean_transactions`. |
| Xung đột khóa | `RejectRecord` `CONFLICT_KEY` | Vào `rejects`, bản ghi cũ giữ nguyên. |
| Mất cân bằng | `ReconciliationError` | `ROLLBACK`, `run_log` `FAILED`, CLI mã `1`. |
| Lỗi DB giữa lúc nạp | `EtlLoadError` (bọc ngoại lệ `psycopg`) | `ROLLBACK`, `run_log` `FAILED`, CLI mã `1`. |
| Số dòng DB không khớp sau khi nạp | `EtlLoadError` | `ROLLBACK`, `run_log` `FAILED`. |
| Ghi vào `data/raw/` | `RawDataProtectedError` (từ `PathGuard`) | Chặn trước khi I/O. |
| Không ghi được `run_log` `FAILED` | Ghi cảnh báo, ném lại ngoại lệ gốc | Không che lỗi gốc. |

## Testing Strategy

Công cụ: `pytest`, `hypothesis` (tối thiểu 100 ví dụ mỗi property), `openpyxl` để sinh `XLSX` giả lập. Dữ liệu kiểm thử là dữ liệu giả lập sinh trong `tmp_path`.

| Loại | Phạm vi | Ghi chú |
| :--- | :--- | :--- |
| Unit (`tests/unit`) | `domain.rules`, `schema_mapper`, `file_readers`, `report_writer`, `c02_settings_loader`, use case với `MemoryEtlRepository` | Không cần PostgreSQL |
| Property (`tests/unit`) | Các property bên dưới | Hypothesis |
| Mô hình tham chiếu | `MemoryEtlRepository` trong `tests/fakes/` mô phỏng giao dịch (sao chép trạng thái, `ROLLBACK` khi lỗi) | Dùng cho TC10, TC13, TC14, Property 11 |
| Integration (`tests/integration`) | `schema.sql`, `EtlRepository` trên PostgreSQL thật | `skipif` thiếu `C02_TEST_DSN`; PostgreSQL chạy bằng `docker-compose.yml` |
| Smoke / kiến trúc | `tests/unit/test_architecture.py` quét import bằng AST cho `domain/c02_etl`, `application/c02_etl`, `presentation` | Mở rộng test của spec 01 |
| UI | `streamlit.testing.v1.AppTest` cho `render_etl_page` với `C02Services` giả | Logic nằm ở `application` |
| E2E (`tests/e2e`) | Sinh dữ liệu mẫu, chạy pipeline hai lần trên PostgreSQL thật, kiểm tra `data/raw/` không đổi | `skipif` thiếu DSN |

Tên hàm test chứa mã `C02_TCxx` (ví dụ `test_C02_TC07_exact_duplicate_counted`) để kiểm tra độ phủ.

| TC | Tệp kiểm thử | Loại |
| :--- | :--- | :--- |
| TC01, TC02 | `tests/unit/test_file_readers.py`, `tests/unit/test_run_pipeline_flows.py` | Unit |
| TC03, TC04 | `tests/unit/test_c02_rules_parse.py`, `tests/unit/test_c02_rules_validate.py` | Unit và property |
| TC05, TC06 | `tests/unit/test_c02_rules_validate.py` | Unit |
| TC07, TC08 | `tests/unit/test_c02_rules_classify.py` | Unit và property |
| TC09 | `tests/unit/test_c02_rules_classify.py`, `tests/integration/test_etl_repository.py` | Unit và integration |
| TC10 | `tests/unit/test_run_pipeline_failures.py`, `tests/integration/test_etl_repository.py` | Unit và integration |
| TC11, TC12 | `tests/unit/test_c02_rules_validate.py`, `tests/integration/test_etl_repository.py` | Unit và integration |
| TC13, TC14 | `tests/unit/test_run_pipeline_idempotence.py`, `tests/e2e/test_c02_end_to_end.py` | Unit và e2e |
| TC15, TC16 | `tests/unit/test_c02_rules_balance.py`, `tests/unit/test_run_pipeline_failures.py` | Unit |

## Correctness Properties

Thư viện: `hypothesis`. Mỗi property là một bài `@given` với `@settings(max_examples=100)` trở lên, gắn nhãn `# Feature: 02-c02-etl-pipeline, Property N: <tên>`. Các tiêu chí dạng ví dụ, ca biên, tích hợp và smoke được kiểm bằng các bài ở mục Testing Strategy.

### Property 1: Phân tích ngày khứ hồi theo định dạng hợp đồng

*For any* ngày hợp lệ `d` và bất kỳ định dạng `f` trong `date_formats` của hợp đồng, `parse_date_by_formats(d.strftime(f), formats)` SHALL trả về `d` và `to_iso` của kết quả SHALL bằng `YYYY-MM-DD` của `d`; và *for any* chuỗi mà không định dạng nào phân tích được thành ngày có thật (gồm chuỗi rỗng và ngày không tồn tại như `31/02/2027`), hàm SHALL trả `None`.

**Validates: Requirements 2.2, 2.3**

### Property 2: Phân tích giá khứ hồi có hệ số

*For any* số nguyên không âm `n`, kiểu phân cách hàng nghìn bất kỳ trong `.`, `,` hoặc không có, và `scale >= 1`, `parse_unit_vnd(format(n), scale)` SHALL trả về `n * scale`; và *for any* chuỗi không phải số nguyên, hàm SHALL trả `None`.

**Validates: Requirements 2.4, 3.4**

### Property 3: Ánh xạ dòng không làm mất dữ liệu gốc

*For any* hợp đồng hợp lệ và `RawRow` bất kỳ, `map_row` SHALL cho `raw_payload` bằng đúng `row.data`, SHALL lấy mỗi trường chuẩn có trong `columns` từ ô nguồn tương ứng, và SHALL lấy mỗi trường chuẩn có trong `constants` từ giá trị hằng.

**Validates: Requirements 2.1, 6.4**

### Property 4: Lý do cách ly đúng và theo thứ tự ưu tiên

*For any* dòng hợp lệ sinh ngẫu nhiên, `validate_staging_row` SHALL trả ứng viên sạch có nội dung đúng với giá trị đã chuẩn hóa; *for any* tập con các lỗi (khóa rỗng, ngày sai, `qty` không dương, giá âm hoặc không phải số, SKU lạ) được chèn vào dòng đó, kết quả SHALL là `RejectRecord` có `reason` bằng lỗi có ưu tiên cao nhất theo thứ tự `MISSING_KEY`, `BAD_DATE`, `INVALID_QTY`, `INVALID_PRICE`, `UNKNOWN_SKU`, và `raw` SHALL bằng dòng gốc; mỗi kết quả SHALL có đúng một trong `candidate` hoặc `reject`.

**Validates: Requirements 2.3, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 6.2**

### Property 5: Bất biến phân loại trùng và xung đột

*For any* danh sách ứng viên và ánh xạ `existing` bất kỳ, kết quả `classify_batch` SHALL thỏa đồng thời: (a) không có hai dòng `accepted` cùng khóa; (b) khóa của dòng `accepted` không có trong `existing`; (c) mọi dòng có khóa mà nhóm chứa từ hai nội dung khác nhau hoặc khác nội dung trong `existing` SHALL nằm trong `conflicts` và không dòng nào của khóa đó nằm trong `accepted`; (d) khóa có trong `existing` với cùng nội dung SHALL cho mọi dòng thuộc `duplicates`; (e) kết quả không đổi khi chỉ thay `source_file` hoặc `row_no` của các ứng viên.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 6.3**

### Property 6: Mỗi dòng đầu vào có đúng một kết quả và số dòng cân bằng

*For any* tập dòng nguồn (gồm dòng hợp lệ, dòng lỗi, dòng trùng và dòng xung đột) và `existing` bất kỳ, tập các dòng được chấp nhận, trùng và cách ly (gồm lỗi kiểm tra và `CONFLICT_KEY`) SHALL là một phân hoạch của tập dòng đầu vào, `build_summary` SHALL cho `accepted + rejected + duplicates = input_count` và `status = SUCCESS`; và *for any* bộ số đếm không cân bằng, `build_summary` SHALL cho `status = FAILED` và `check_balance` SHALL ném `ReconciliationError`.

**Validates: Requirements 4.6, 8.1, 8.2, 8.3**

### Property 7: Nhân bản dòng chỉ tăng số dòng trùng

*For any* lô ứng viên và bất kỳ ứng viên `c` trong lô có khóa không thuộc `existing` và không xung đột, việc thêm một bản sao của `c` vào lô SHALL làm `duplicates` tăng đúng 1, giữ nguyên số dòng `accepted` và `conflicts`.

**Validates: Requirements 4.1**

### Property 8: Kết quả không phụ thuộc thứ tự dòng

*For any* lô ứng viên, `existing` và mọi hoán vị của lô, tập khóa `accepted`, tập khóa `conflicts` và số dòng của từng loại SHALL giống nhau.

**Validates: Requirements 4.1, 4.2, 4.6**

### Property 9: Chạy lại trên kết quả cũ không nhận thêm dòng

*For any* lô ứng viên và `existing` bất kỳ, nếu `existing'` là `existing` cộng các khóa `accepted` của `classify_batch(lô, existing)`, thì `classify_batch(lô, existing')` SHALL có `accepted` rỗng, SHALL có tập khóa `conflicts` bằng tập khóa `conflicts` của lần đầu, và mọi dòng còn lại SHALL thuộc `duplicates`.

**Validates: Requirements 7.3**

### Property 10: Run_ID xác định theo nội dung đầu vào

*For any* ánh xạ dấu vân tay `fingerprints`, `compute_run_id` SHALL cho cùng kết quả với mọi thứ tự khóa của ánh xạ; và *for any* hai ánh xạ khác nhau ở ít nhất một giá trị, `compute_run_id` SHALL cho hai kết quả khác nhau; và `compute_run_id` SHALL luôn bắt đầu bằng `RUN-`.

**Validates: Requirements 7.1, 7.4**

### Property 11: Pipeline lũy đẳng so với mô hình tham chiếu

*For any* bộ nguồn giả lập sinh ngẫu nhiên (gồm dòng hợp lệ, trùng, xung đột, ngày sai, giá âm, SKU lạ), chạy `RunEtlPipeline.run` hai lần liên tiếp trên `MemoryEtlRepository` SHALL để lại trạng thái các bảng `staging`, `rejects`, `clean_transactions`, `run_log` bằng đúng trạng thái sau lần chạy thứ nhất; và `run_log` SHALL có `status = SUCCESS` với `input_count = accepted + rejected + duplicates`.

**Validates: Requirements 5.1, 7.2, 7.3, 8.2**
