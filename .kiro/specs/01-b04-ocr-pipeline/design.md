# Design Document

## Overview

B04 nhận ảnh hóa đơn giả lập, tiền xử lý bằng OpenCV, chạy Tesseract cục bộ, tách 4 trường bằng Regex, kiểm tra bằng quy tắc nghiệp vụ thuần Python, lưu vào PostgreSQL schema `b04_ocr`, cho nhân viên hiệu chỉnh qua Streamlit và xuất `data/processed/ocr_invoices.csv`. Ngôn ngữ triển khai là Python 3.11+.

Các quyết định chính:

1. **Quy tắc nghiệp vụ nằm ở `domain`**, gồm chuẩn hóa tiền, phân tích ngày, kiểm tra trường, chấm Exact Match và gộp giá trị hiệu chỉnh. Các hàm này là hàm thuần nên kiểm thử bằng property-based testing.
2. **`application` chỉ phụ thuộc cổng (Protocol)** định nghĩa trong `application/b04_ocr/ports.py`. Cổng làm việc với `pathlib.Path` và dataclass, nên `application` không import `numpy`, `cv2` hay `psycopg`.
3. **Regex parser đặt ở `infrastructure/ocr/regex_parser.py`** theo cây thư mục thiết kế. Parser chỉ trả chuỗi thô. Việc chuẩn hóa và kiểm tra do `domain/rules.py` làm.
4. **Giá trị OCR gốc không bị ghi đè khi hiệu chỉnh.** Hiệu chỉnh chỉ thêm dòng vào `corrections`. Effective_Value được tính bằng `resolve_effective_fields`. Nhờ vậy Evaluator vẫn đo được OCR gốc (Requirement 8.5) và không cần thêm cột hay bảng mới ngoài từ điển dữ liệu.
5. **Path_Guard bắt buộc ở mọi điểm ghi tệp** của `infrastructure`, nên không thành phần nào ghi được vào `data/raw/`.
6. **Composition root** là `src/bootstrap.py`, nằm ngoài 4 tầng. Đây là nơi duy nhất nối `infrastructure` vào `application`. Presentation chỉ nhận đối tượng `B04Services` và gọi các use case.
7. **Tệp văn bản thô OCR** lưu ở `data/processed/b04_ocr_text/<doc_id>.txt`, không lưu vào DB, vì `extraction.raw` chỉ lưu chuỗi thô của từng trường.

Giả định mẫu hóa đơn: nhãn trên ảnh là `Số hóa đơn`, `Ngày`, `Đơn vị`, `Tổng tiền` (có biến thể không dấu). Danh sách nhãn nằm trong `configs/settings.yaml` để chỉnh khi mẫu thật khác.

## Architecture

```mermaid
flowchart LR
    subgraph presentation
        UI["ui/page_b04_review.py"]
        CLI["cli/run_b04_batch.py"]
    end
    subgraph application["application/b04_ocr"]
        EX["extract_invoice.py"]
        RV["review_invoice.py"]
        EV["evaluate_ocr.py"]
        PORTS["ports.py (Protocol)"]
    end
    subgraph domain["domain/b04_ocr"]
        MD["models.py"]
        RL["rules.py"]
    end
    subgraph infrastructure
        PRE["ocr/image_preprocessor.py"]
        TES["ocr/tesseract_client.py"]
        RGX["ocr/regex_parser.py"]
        FIO["ocr/file_io.py"]
        GRD["storage/path_guard.py"]
        CFG["config/settings_loader.py"]
        REPO["persistence/ocr_repository.py"]
        DB["persistence/postgres_db.py"]
        DDL["persistence/schema.sql"]
    end
    BOOT["src/bootstrap.py (composition root)"]
    UI --> EX & RV & EV
    CLI --> EX & RV & EV
    EX & RV & EV --> RL & MD
    EX & RV & EV -.-> PORTS
    PRE & TES & RGX & FIO & REPO -.implements.-> PORTS
    PRE & FIO --> GRD
    REPO --> DB --> DDL
    PRE & TES & RGX & FIO & REPO --> MD
    BOOT --> PRE & TES & RGX & FIO & REPO & CFG
```

Luồng xử lý một ảnh:

```mermaid
sequenceDiagram
    participant P as presentation
    participant X as ExtractInvoice
    participant I as ImageProcessor
    participant O as OcrEnginePort
    participant F as FieldParserPort
    participant R as OcrRepositoryPort
    P->>X: ingest(path, template_id, split_set, quality_type)
    X->>I: inspect(path)
    I-->>X: ImageInfo (hoặc InvalidImageError)
    X->>R: upsert_image(record)
    P->>X: run(doc_id)
    X->>I: preprocess(path, doc_id)
    I-->>X: processed_path
    X->>O: image_to_text(processed_path)
    O-->>X: raw_text
    X->>F: parse_fields(raw_text)
    F-->>X: dict field -> raw
    X->>X: normalize + validate (domain.rules)
    X->>R: replace_extraction(doc_id, fields)
```

### Cấu trúc thư mục triển khai

```text
configs/settings.yaml
src/
├── bootstrap.py
├── domain/b04_ocr/{models.py, rules.py}
├── application/b04_ocr/{ports.py, services.py, extract_invoice.py, review_invoice.py, evaluate_ocr.py}
├── infrastructure/
│   ├── config/settings_loader.py
│   ├── storage/path_guard.py
│   ├── ocr/{image_preprocessor.py, tesseract_client.py, regex_parser.py, file_io.py}
│   └── persistence/{schema.sql, postgres_db.py, ocr_repository.py}
└── presentation/{ui/page_b04_review.py, cli/run_b04_batch.py}
tests/{unit, integration, e2e}
```

Các tệp `ports.py`, `services.py`, `settings_loader.py`, `path_guard.py`, `file_io.py`, `postgres_db.py` và `bootstrap.py` là tệp hỗ trợ ngoài danh sách bạn yêu cầu. Chúng cần cho việc đảo phụ thuộc, bảo vệ dữ liệu gốc và nối các tầng.

## Components and Interfaces

### `src/domain/b04_ocr/models.py`

```python
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

FieldName = Literal["invoice_no", "date", "vendor", "total_vnd"]
FIELD_NAMES: tuple[FieldName, ...] = ("invoice_no", "date", "vendor", "total_vnd")
SplitSet = Literal["dev", "test"]
QualityType = Literal["clear", "hard"]
TemplateId = Literal["TPL1", "TPL2"]

class InvalidImageError(Exception): ...        # TC02
class RawDataProtectedError(Exception): ...    # Requirement 10
class OcrEngineError(Exception): ...           # Requirement 3.4
class FieldValidationError(Exception):         # TC12
    def __init__(self, field: FieldName, reason: str) -> None: ...

@dataclass(frozen=True)
class ImageInfo:
    width: int
    height: int
    format: Literal["PNG", "JPEG"]

@dataclass(frozen=True)
class ImageRecord:
    doc_id: str
    path: str                  # đường dẫn tương đối trong data/raw/b04_images/
    template_id: TemplateId
    split_set: SplitSet
    quality_type: QualityType

@dataclass(frozen=True)
class ValidationResult:
    field: FieldName
    is_valid: bool
    normalized: str | None     # date: ISO; total_vnd: chuỗi số nguyên; còn lại: chuỗi đã strip
    reason: str | None         # EMPTY | BAD_DATE | NEGATIVE_AMOUNT | NOT_INTEGER

@dataclass(frozen=True)
class ExtractedField:
    field: FieldName
    raw: str | None
    normalized: str | None
    needs_review: bool

@dataclass(frozen=True)
class InvoiceExtraction:
    doc_id: str
    fields: dict[FieldName, ExtractedField]   # luôn đủ 4 khóa

@dataclass(frozen=True)
class Correction:
    doc_id: str
    field: FieldName
    before_val: str | None
    after_val: str
    edited_at: datetime | None = None         # None trước khi lưu, DB gán NOW()

@dataclass(frozen=True)
class EffectiveField:
    field: FieldName
    value: str | None
    needs_review: bool
    corrected: bool

@dataclass(frozen=True)
class LabelRecord:
    doc_id: str
    invoice_no: str
    date: date
    vendor: str
    total_vnd: int

@dataclass(frozen=True)
class DocScore:
    doc_id: str
    quality_type: QualityType
    correct_fields: dict[FieldName, bool]
    exact_match: float                        # số trường đúng / 4

@dataclass(frozen=True)
class GroupScore:
    quality_type: QualityType
    doc_count: int
    exact_match: float                        # trung bình DocScore.exact_match
    per_field_accuracy: dict[FieldName, float]

@dataclass(frozen=True)
class EvaluationReport:
    split_set: SplitSet
    overall: GroupScore | None
    by_quality: dict[QualityType, GroupScore | None]
    skipped_unlabeled: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)  # NO_HARD_SAMPLES | TEST_SET_TOO_SMALL
```

### `src/domain/b04_ocr/rules.py`

Chỉ dùng `re`, `datetime`, `dataclasses`. Không I/O.

```python
def normalize_text(value: str | None) -> str | None: ...
    # strip, gộp khoảng trắng liên tiếp; rỗng -> None

def normalize_amount(raw: str | None) -> int | None: ...
    # '1.250.000' / '1,250,000' / '1 250 000 đ' -> 1250000; không có chữ số -> None;
    # '-1' -> -1 (để validate_total từ chối)

def parse_date(raw: str | None) -> date | None: ...
    # 'dd/mm/yyyy' (cũng nhận '-' và '.'), hoặc 'YYYY-MM-DD'; ngày không tồn tại -> None

def to_iso(d: date) -> str: ...

def validate_invoice_no(raw: str | None) -> ValidationResult: ...
def validate_date(raw: str | None) -> ValidationResult: ...      # TC09, TC10
def validate_vendor(raw: str | None) -> ValidationResult: ...
def validate_total(raw: str | None) -> ValidationResult: ...     # TC12
def validate_field(field: FieldName, raw: str | None) -> ValidationResult: ...

def build_extracted_field(field: FieldName, raw: str | None) -> ExtractedField: ...
    # raw None/rỗng -> normalized None, needs_review True; ngược lại theo validate_field

def resolve_effective_fields(
    extraction: InvoiceExtraction, corrections: Sequence[Correction]
) -> dict[FieldName, EffectiveField]: ...
    # corrections sắp theo thời gian; hiệu chỉnh cuối của mỗi trường thắng, needs_review=False

def is_complete(effective: Mapping[FieldName, EffectiveField]) -> bool: ...
def missing_or_invalid(effective: Mapping[FieldName, EffectiveField]) -> list[FieldName]: ...

def fields_equal(field: FieldName, predicted: str | None, label: str) -> bool: ...
def score_document(
    doc_id: str, quality_type: QualityType,
    extraction: InvoiceExtraction, label: LabelRecord,
) -> DocScore: ...
def aggregate_scores(scores: Sequence[DocScore]) -> dict[QualityType, GroupScore | None]: ...
def overall_score(scores: Sequence[DocScore]) -> GroupScore | None: ...
def evaluation_limitations(
    by_quality: Mapping[QualityType, GroupScore | None], test_doc_count: int, min_test_size: int = 15
) -> list[str]: ...
```

### `src/infrastructure/storage/path_guard.py`

```python
class PathGuard:
    def __init__(self, raw_root: Path) -> None: ...
    def is_protected(self, path: Path) -> bool: ...        # resolve(), casefold trên Windows, chặn '..'
    def ensure_writable(self, path: Path) -> Path: ...     # raise RawDataProtectedError nếu bảo vệ
```

### `src/infrastructure/config/settings_loader.py`

```python
@dataclass(frozen=True)
class B04Settings:
    raw_root: Path                  # data/raw
    images_dir: Path                # data/raw/b04_images
    labels_csv: Path                # data/raw/b04_labels.csv
    preprocessed_dir: Path          # data/processed/b04_preprocessed
    ocr_text_dir: Path              # data/processed/b04_ocr_text
    invoices_csv: Path              # data/processed/ocr_invoices.csv
    reports_dir: Path               # data/reports
    min_image_width: int
    min_image_height: int
    tesseract_lang: str             # 'vie+eng'
    tesseract_psm: int              # 6
    tesseract_cmd: str | None
    preprocess: "PreprocessConfig"
    field_labels: dict[str, list[str]]
    database_dsn: str               # đọc từ biến môi trường, không ghi trong YAML

def load_settings(path: Path = Path("configs/settings.yaml")) -> B04Settings: ...
```

### `src/infrastructure/ocr/image_preprocessor.py`

```python
@dataclass(frozen=True)
class PreprocessConfig:
    grayscale: bool = True
    binarize: bool = True
    threshold_method: Literal["otsu", "adaptive"] = "otsu"
    deskew: bool = True
    max_deskew_degrees: float = 5.0

class ImagePreprocessor:   # implements ImageProcessorPort
    def __init__(self, config: PreprocessConfig, guard: PathGuard, output_dir: Path,
                 min_width: int, min_height: int) -> None: ...
    def inspect(self, path: Path) -> ImageInfo: ...
        # đuôi png/jpg/jpeg; cv2.imdecode; lỗi -> InvalidImageError; nhỏ hơn ngưỡng -> InvalidImageError
    def preprocess(self, path: Path, doc_id: str) -> Path: ...
        # đọc ảnh gốc ở chế độ chỉ đọc; ghi <output_dir>/<doc_id>.png và <doc_id>.preprocess.json
        # qua guard.ensure_writable

def to_grayscale(image: "np.ndarray") -> "np.ndarray": ...
def binarize(image: "np.ndarray", method: str) -> "np.ndarray": ...
def estimate_skew_degrees(image: "np.ndarray") -> float: ...
def rotate(image: "np.ndarray", degrees: float) -> "np.ndarray": ...
```

### `src/infrastructure/ocr/tesseract_client.py`

```python
class TesseractClient:   # implements OcrEnginePort
    def __init__(self, lang: str = "vie+eng", psm: int = 6,
                 tesseract_cmd: str | None = None, timeout_s: int = 30) -> None: ...
    def is_available(self) -> bool: ...
    def image_to_text(self, image_path: Path) -> str: ...
        # trả "" nếu ảnh trắng; thiếu binary/ngôn ngữ -> OcrEngineError
```

### `src/infrastructure/ocr/regex_parser.py`

```python
class RegexFieldParser:   # implements FieldParserPort
    def __init__(self, field_labels: Mapping[str, Sequence[str]] | None = None) -> None: ...
    def parse_fields(self, text: str) -> dict[FieldName, str | None]: ...
        # luôn trả đủ 4 khóa; không thấy nhãn -> None; không suy đoán

DEFAULT_FIELD_LABELS: dict[str, tuple[str, ...]]
def build_pattern(labels: Sequence[str], value_regex: str) -> "re.Pattern[str]": ...
```

### `src/infrastructure/ocr/file_io.py`

```python
class FileIO:   # implements FileIoPort
    def __init__(self, guard: PathGuard) -> None: ...
    def write_ocr_text(self, path: Path, text: str) -> None: ...                 # UTF-8
    def write_invoices_csv(self, path: Path, rows: Sequence[Mapping[str, str]]) -> None: ...
        # cột cố định doc_id, invoice_no, date, vendor, total_vnd; UTF-8; ghi nguyên tử qua tệp tạm
    def read_invoices_csv(self, path: Path) -> list[dict[str, str]]: ...
    def read_labels_csv(self, path: Path) -> list[tuple[ImageRecord, LabelRecord]]: ...
    def write_report(self, dir_: Path, report: EvaluationReport) -> list[Path]: ...  # JSON + CSV
```

### `src/infrastructure/persistence/postgres_db.py` và `schema.sql`

```python
class PostgresDb:
    def __init__(self, dsn: str) -> None: ...
    @contextmanager
    def transaction(self) -> Iterator["psycopg.Connection"]: ...   # COMMIT hoặc ROLLBACK khi lỗi
    def apply_schema(self, sql_path: Path) -> None: ...             # idempotent
```

`schema.sql` chứa `CREATE SCHEMA IF NOT EXISTS b04_ocr;` và 4 bảng `images`, `labels`, `extraction`, `corrections` với `CREATE TABLE IF NOT EXISTS`, đúng kiểu và ràng buộc trong từ điển dữ liệu mục 6.1. Phân hệ C02 sẽ thêm schema `c02_staging` và `c02_clean` vào cùng tệp. `extraction` có thêm ràng buộc `UNIQUE (doc_id, field)` để bảo đảm mỗi chứng từ có tối đa một dòng cho mỗi trường.

### `src/infrastructure/persistence/ocr_repository.py`

```python
class OcrRepository:   # implements OcrRepositoryPort
    def __init__(self, db: PostgresDb) -> None: ...
    def upsert_image(self, record: ImageRecord) -> None: ...
    def get_image(self, doc_id: str) -> ImageRecord | None: ...
    def list_images(self, split_set: SplitSet | None = None) -> list[ImageRecord]: ...
    def upsert_label(self, label: LabelRecord) -> None: ...
    def get_label(self, doc_id: str) -> LabelRecord | None: ...
    def replace_extraction(self, extraction: InvoiceExtraction) -> None: ...   # DELETE + INSERT trong 1 transaction
    def get_extraction(self, doc_id: str) -> InvoiceExtraction | None: ...
    def add_correction(self, correction: Correction) -> int: ...               # trả id
    def list_corrections(self, doc_id: str) -> list[Correction]: ...           # theo edited_at, id
```

Mọi truy vấn dùng tham số hóa (`%s`), không nối chuỗi.

### `src/application/b04_ocr/ports.py` và `services.py`

```python
class ImageProcessorPort(Protocol):
    def inspect(self, path: Path) -> ImageInfo: ...
    def preprocess(self, path: Path, doc_id: str) -> Path: ...
class OcrEnginePort(Protocol):
    def image_to_text(self, image_path: Path) -> str: ...
class FieldParserPort(Protocol):
    def parse_fields(self, text: str) -> dict[FieldName, str | None]: ...
class FileIoPort(Protocol): ...          # các phương thức của FileIO
class OcrRepositoryPort(Protocol): ...   # các phương thức của OcrRepository

@dataclass(frozen=True)
class B04Services:                       # services.py
    extract: "ExtractInvoice"
    review: "ReviewInvoice"
    evaluate: "EvaluateOcr"
```

### `src/application/b04_ocr/extract_invoice.py`

```python
@dataclass(frozen=True)
class ExtractionResult:
    doc_id: str
    raw_text_path: Path
    extraction: InvoiceExtraction

class ExtractInvoice:
    def __init__(self, processor: ImageProcessorPort, ocr: OcrEnginePort,
                 parser: FieldParserPort, repo: OcrRepositoryPort, files: FileIoPort,
                 images_root: Path, ocr_text_dir: Path) -> None: ...
    def ingest(self, path: Path, doc_id: str, template_id: TemplateId,
               split_set: SplitSet, quality_type: QualityType) -> ImageRecord: ...
        # inspect trước; lỗi -> InvalidImageError, không gọi repo (TC02)
    def run(self, doc_id: str) -> ExtractionResult: ...
        # preprocess -> OCR -> lưu raw text -> parse -> build_extracted_field x4 -> replace_extraction
```

### `src/application/b04_ocr/review_invoice.py`

```python
@dataclass(frozen=True)
class ReviewItem:
    record: ImageRecord
    image_path: Path
    fields: dict[FieldName, EffectiveField]
    is_complete: bool

@dataclass(frozen=True)
class ExportResult:
    exported: list[str]                     # doc_id
    skipped: dict[str, list[FieldName]]     # doc_id -> trường thiếu/không hợp lệ
    output_path: Path

class ReviewInvoice:
    def __init__(self, repo: OcrRepositoryPort, files: FileIoPort,
                 images_root: Path, invoices_csv: Path) -> None: ...
    def list_pending(self) -> list[str]: ...                          # doc_id chưa đủ/hợp lệ
    def get_review_item(self, doc_id: str) -> ReviewItem: ...
    def apply_correction(self, doc_id: str, field: FieldName, new_value: str) -> ReviewItem: ...
        # validate_field; sai -> FieldValidationError, không ghi (TC12); đúng -> add_correction (TC11)
    def export_csv(self, doc_ids: Sequence[str] | None = None) -> ExportResult: ...   # TC13, TC14
```

### `src/application/b04_ocr/evaluate_ocr.py`

```python
class EvaluateOcr:
    def __init__(self, repo: OcrRepositoryPort, files: FileIoPort,
                 reports_dir: Path, min_test_size: int = 15) -> None: ...
    def load_labels(self, labels_csv: Path) -> int: ...      # upsert images và labels từ CSV; trả số dòng
    def run(self, split_set: SplitSet = "test") -> EvaluationReport: ...   # TC15, TC16
```

### `src/presentation/ui/page_b04_review.py`

```python
def render_review_page(services: B04Services) -> None: ...
    # sidebar: chọn chứng từ chưa hoàn tất; cột trái: st.image(ảnh gốc);
    # cột phải: 4 ô nhập + cờ needs_review; nút Lưu -> services.review.apply_correction;
    # nút Xuất CSV -> services.review.export_csv; hiển thị FieldValidationError bằng st.error
```

### `src/presentation/cli/run_b04_batch.py`

```python
def build_parser() -> argparse.ArgumentParser: ...
    # --config configs/settings.yaml, --split {dev,test,all}, --import-labels, --evaluate, --export
def main(argv: Sequence[str] | None = None) -> int: ...
    # 0 thành công; 1 có ảnh lỗi; 2 lỗi cấu hình hoặc OCR; dùng bootstrap.build_b04_services
```

### `scripts/generate_sample_data.py`

Công cụ phát triển, không thuộc 4 tầng. Đây là nơi duy nhất được tạo tệp mới trong `data/raw/`, và chỉ ở chế độ tạo mới (mở tệp bằng `"xb"`/`"x"`), nên không bao giờ ghi đè.

```python
WATERMARK_TEXT = "MẪU – KHÔNG CÓ GIÁ TRỊ THANH TOÁN"

@dataclass(frozen=True)
class SampleSpec:
    label: LabelRecord
    template_id: TemplateId
    split_set: SplitSet
    quality_type: QualityType
    file_name: str

def build_specs(count: int = 40, seed: int = 42) -> list[SampleSpec]: ...
    # xác định theo seed; 2 mẫu; test >= 15 ảnh gồm cả clear và hard
def render_invoice(spec: SampleSpec) -> "PIL.Image.Image": ...
    # in 4 trường theo nhãn của mẫu và WATERMARK_TEXT; hard = nghiêng nhẹ + làm mờ nhẹ
def write_dataset(out_dir: Path, labels_csv: Path, specs: Sequence[SampleSpec]) -> None: ...
    # mở tệp bằng chế độ tạo mới; tệp đã có -> FileExistsError, không ghi đè
def main(argv: Sequence[str] | None = None) -> int: ...
```

Ảnh có `WATERMARK_TEXT` nên Field_Parser phải bỏ qua dòng này; dòng đó không chứa nhãn trường nào.

### `src/bootstrap.py`

```python
def build_b04_services(settings: B04Settings) -> B04Services: ...
```

## Data Models

Dữ liệu lưu trong PostgreSQL theo từ điển dữ liệu mục 6.1 của `docs/pttk_b04_c02_postgresql.md`.

| Bảng | Khóa và ràng buộc chính |
| :--- | :--- |
| `b04_ocr.images` | PK `doc_id`; `split_set IN ('dev','test')`; `quality_type IN ('clear','hard')` |
| `b04_ocr.labels` | PK/FK `doc_id`; `date DATE`; `total_vnd BIGINT CHECK (total_vnd >= 0)` |
| `b04_ocr.extraction` | PK `id` identity; FK `doc_id`; `field IN (4 trường)`; `UNIQUE (doc_id, field)`; `needs_review BOOLEAN NOT NULL` |
| `b04_ocr.corrections` | PK `id` identity; FK `doc_id`; `after_val NOT NULL`; `edited_at TIMESTAMPTZ DEFAULT NOW()` |

Tệp trên đĩa:

| Đường dẫn | Nội dung | Ghi bởi |
| :--- | :--- | :--- |
| `data/processed/b04_preprocessed/<doc_id>.png` và `.preprocess.json` | Ảnh đã xử lý và cấu hình | `ImagePreprocessor` |
| `data/processed/b04_ocr_text/<doc_id>.txt` | Văn bản thô Tesseract | `FileIO` |
| `data/processed/ocr_invoices.csv` | `doc_id,invoice_no,date,vendor,total_vnd` (UTF-8, header, ngày ISO) | `FileIO` |
| `data/reports/b04_exact_match.json` và `.csv` | Báo cáo Exact Match, giới hạn, ảnh bị bỏ qua | `FileIO` |

## Error Handling

| Tình huống | Ngoại lệ hoặc kết quả | Hành vi |
| :--- | :--- | :--- |
| Tệp hỏng, sai đuôi, quá nhỏ | `InvalidImageError` | Không ghi DB. CLI đếm lỗi và tiếp tục ảnh khác. UI hiển thị `st.error`. |
| Tesseract thiếu hoặc thiếu ngôn ngữ | `OcrEngineError` | Dừng lô, thoát mã 2, thông báo cách cài. |
| Ảnh trắng | Văn bản rỗng | 4 trường rỗng, `needs_review = TRUE`, không tự điền. |
| Không tìm thấy nhãn trường | `None` | Trường rỗng, `needs_review = TRUE`. |
| Hiệu chỉnh sai quy tắc | `FieldValidationError(field, reason)` | Không ghi `corrections`, giá trị hiệu lực giữ nguyên. |
| Ghi vào `data/raw/` | `RawDataProtectedError` | Chặn trước khi I/O. |
| Lỗi DB giữa thao tác nhiều câu lệnh | Ngoại lệ từ `psycopg` | `ROLLBACK`, ném lại ngoại lệ, không còn dữ liệu dở dang. |
| Ảnh không có nhãn khi đánh giá | Danh sách `skipped_unlabeled` | Bỏ khỏi phép tính, ghi vào báo cáo. |
| Tập đánh giá không có ảnh `hard` hoặc dưới 15 ảnh | `limitations` | Ghi `NO_HARD_SAMPLES` hoặc `TEST_SET_TOO_SMALL`, không kết luận độ bền. |

## Testing Strategy

Công cụ: `pytest`, `hypothesis` cho property-based testing (tối thiểu 100 ví dụ mỗi property), `pytest-cov` tùy chọn. Ảnh kiểm thử là ảnh giả lập sinh bằng Pillow trong `tmp_path`, hoặc ảnh mẫu trong `data/raw/b04_images/` được mở chỉ đọc.

| Loại | Phạm vi | Ghi chú |
| :--- | :--- | :--- |
| Unit (`tests/unit`) | `domain.rules`, `regex_parser`, `path_guard`, `file_io`, từng use case với repository giả trong bộ nhớ | Không cần Tesseract hay PostgreSQL |
| Property (`tests/unit`) | Các property bên dưới | Hypothesis |
| Integration (`tests/integration`) | `ImagePreprocessor` với OpenCV, `TesseractClient` (`skipif` thiếu Tesseract), `OcrRepository` và `schema.sql` trên PostgreSQL thử nghiệm | PostgreSQL chạy bằng `docker-compose.yml`, DSN từ biến môi trường `B04_TEST_DSN`, `skipif` khi không có |
| Smoke / kiến trúc | Kiểm tra import bằng AST: `domain` không import thư viện cấm; `application` không có SQL và không import `streamlit`; `presentation` chỉ import `application` và `bootstrap` | Chạy trong `tests/unit/test_architecture.py` |
| UI | `streamlit.testing.v1.AppTest` cho `render_review_page`; logic nằm ở `application` nên UI chỉ cần kiểm tra smoke | |
| E2E (`tests/e2e`) | Ingest, extract, correct, export, evaluate trên vài ảnh mẫu | `skipif` thiếu Tesseract hoặc PostgreSQL |

Ánh xạ TC sang bài kiểm thử (tên hàm chứa mã TC, theo Requirement 12.1):

| TC | Tệp kiểm thử | Loại |
| :--- | :--- | :--- |
| TC01, TC02 | `tests/integration/test_ingest.py` | Integration |
| TC03, TC04 | `tests/integration/test_preprocess.py` | Integration |
| TC05, TC06 | `tests/integration/test_tesseract.py` | Integration (cần Tesseract) |
| TC07, TC08 | `tests/unit/test_regex_parser.py`, `tests/unit/test_extract_invoice.py` | Unit |
| TC09, TC10 | `tests/unit/test_rules_validation.py` | Unit và property |
| TC11, TC12 | `tests/unit/test_review_invoice.py`, `tests/integration/test_ocr_repository.py` | Unit và integration |
| TC13, TC14 | `tests/unit/test_export_csv.py` | Unit và property |
| TC15, TC16 | `tests/unit/test_evaluate_ocr.py` | Unit và property |

## Correctness Properties

Thư viện: `hypothesis`. Mỗi property là một bài `@given` với `@settings(max_examples=100)` trở lên, gắn nhãn `# Feature: 01-b04-ocr-pipeline, Property N: <tên>`. Các tiêu chí dạng ví dụ, ca biên, tích hợp và smoke được kiểm bằng bài kiểm thử ở mục Testing Strategy.

### Property 1: Chuẩn hóa tiền khứ hồi

*For any* số nguyên không âm `n` và bất kỳ kiểu phân cách hàng nghìn nào trong `.`, `,`, khoảng trắng hoặc không có, cùng hậu tố tùy chọn `đ` hoặc `VND`, `normalize_amount` của chuỗi đã định dạng SHALL trả về `n`.

**Validates: Requirements 4.1**

### Property 2: Phân tích ngày khứ hồi và tính hợp lệ theo lịch

*For any* bộ `(day, month, year)` trong khoảng sinh, nếu `datetime.date(year, month, day)` tạo được thì `validate_date` của chuỗi `dd/mm/yyyy` SHALL hợp lệ và có `normalized` bằng `YYYY-MM-DD` của ngày đó, ngược lại SHALL không hợp lệ với lý do `BAD_DATE`.

**Validates: Requirements 5.1, 5.2**

### Property 3: Bất biến kiểm tra trường

*For any* trường và chuỗi đầu vào (gồm `None`, chuỗi rỗng, chuỗi toàn khoảng trắng, số âm, chuỗi không phải số), `build_extracted_field` SHALL cho `needs_review` bằng `not validate_field(...).is_valid`; SHALL cho `needs_review = TRUE` và `normalized = None` khi đầu vào rỗng; SHALL cho `needs_review = TRUE` với `total_vnd` âm hoặc không phải số nguyên.

**Validates: Requirements 4.3, 5.3, 5.4, 5.5, 5.6**

### Property 4: Parser khứ hồi trên văn bản có nhiễu

*For any* bộ 4 giá trị hợp lệ (số hóa đơn, ngày, đơn vị, tổng tiền) được in vào văn bản theo nhãn của mẫu cùng các dòng nhiễu không chứa nhãn, `parse_fields` rồi `normalize` SHALL khôi phục đúng 4 giá trị ban đầu.

**Validates: Requirements 4.2**

### Property 5: Trường vắng mặt không bao giờ được điền

*For any* văn bản sinh từ 4 trường và bất kỳ tập con trường bị bỏ dòng nhãn, `parse_fields` SHALL trả `None` cho mọi trường bị bỏ, vẫn trả đủ 4 khóa, và giữ nguyên kết quả của các trường còn lại.

**Validates: Requirements 4.3, 4.4**

### Property 6: Giá trị hiệu lực lấy hiệu chỉnh mới nhất

*For any* `InvoiceExtraction` và chuỗi hiệu chỉnh bất kỳ, `resolve_effective_fields` SHALL cho mỗi trường có hiệu chỉnh giá trị bằng `after_val` của hiệu chỉnh cuối cùng với `needs_review = FALSE`, và SHALL cho mỗi trường không có hiệu chỉnh đúng giá trị và cờ của `extraction`; khi danh sách hiệu chỉnh rỗng, kết quả SHALL phản ánh đúng `extraction`.

**Validates: Requirements 6.5**

### Property 7: Xuất CSV chỉ gồm chứng từ đủ và là phép lũy đẳng

*For any* tập chứng từ với các giá trị hiệu lực sinh ngẫu nhiên (có thể thiếu hoặc sai trường), tập `doc_id` được xuất SHALL đúng bằng tập chứng từ mà cả 4 trường hợp lệ, `skipped` SHALL chứa mọi chứng từ còn lại cùng danh sách trường lỗi, và chạy `export_csv` lần hai trên cùng dữ liệu SHALL cho tệp giống hệt lần đầu.

**Validates: Requirements 7.1, 7.2, 7.4**

### Property 8: Ghi và đọc CSV khứ hồi

*For any* danh sách dòng có `invoice_no`, `vendor` chứa chữ tiếng Việt có dấu, dấu phẩy, dấu nháy kép và khoảng trắng, `date` ISO và `total_vnd` nguyên, `read_invoices_csv(write_invoices_csv(rows))` SHALL trả về đúng danh sách dòng ban đầu, với tệp mã hóa UTF-8.

**Validates: Requirements 7.1, 7.3**

### Property 9: Exact Match bằng số trường đúng chia 4

*For any* cặp `InvoiceExtraction` và `LabelRecord`, `score_document` SHALL cho `exact_match` bằng số trường trùng nhãn chia 4, nằm trong `[0, 1]`; và SHALL bằng `1.0` khi cả 4 trường bằng nhãn sau khi chuẩn hóa khoảng trắng.

**Validates: Requirements 8.1**

### Property 10: Gộp điểm theo nhóm chất lượng

*For any* danh sách `DocScore`, `aggregate_scores` SHALL cho mỗi nhóm `exact_match` bằng trung bình các `exact_match` của chứng từ trong nhóm, `doc_count` của hai nhóm cộng lại SHALL bằng tổng số chứng từ, và SHALL trả `None` cho nhóm không có chứng từ.

**Validates: Requirements 8.2**

### Property 11: Path_Guard chặn mọi đường dẫn trong Raw_Zone

*For any* đường dẫn tương đối dưới `data/raw/` (lồng nhiều cấp, có đoạn `..` quay lại vùng raw, hoặc đổi hoa thường), `ensure_writable` SHALL ném `RawDataProtectedError` mà không tạo hay sửa tệp nào; và *for any* đường dẫn dưới `data/processed/` hoặc `data/reports/`, `ensure_writable` SHALL trả đường dẫn đó.

**Validates: Requirements 10.1, 10.2**
