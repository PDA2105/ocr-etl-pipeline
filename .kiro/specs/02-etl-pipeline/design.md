# Design Document — 02: ETL Pipeline

## Overview

Phân hệ ETL đọc đa nguồn giao dịch theo hợp đồng YAML (`configs/schemas/*.yaml`), chuẩn hóa schema và ngày ISO `YYYY-MM-DD`, kiểm tra miền dữ liệu, phân loại trùng chính xác vs xung đột khóa (`CONFLICT_KEY`), rồi nạp nguyên tử vào PostgreSQL (hai schema `staging`, `clean`) trong một `TRANSACTION`. Hệ thống cung cấp CLI batch và **RESTful API (FastAPI)** tại `/api/v1/etl/*` để **Streamlit Client (`ui/`)** vận hành qua HTTP.

## Architecture

```mermaid
flowchart LR
    subgraph ui_client["ui/ (Decoupled Streamlit Client)"]
        ST["ui/pages/etl_pipeline.py"]
        CL["ui/api_client.py (httpx)"]
    end
    subgraph presentation["src/presentation"]
        API["api/routers/etl.py (FastAPI)"]
        CLI["cli/run_etl_pipeline.py"]
    end
    subgraph application["src/application/etl"]
        RUN["run_etl_pipeline.py"]
        REP["generate_quality_report.py"]
        PORTS["ports.py (Protocol)"]
        SVC["services.py"]
    end
    subgraph domain["src/domain/etl"]
        MD["models.py"]
        RL["rules.py"]
    end
    subgraph infrastructure["src/infrastructure"]
        SM["etl/schema_mapper.py"]
        FR["etl/file_readers.py"]
        RW["etl/report_writer.py"]
        CFG["config/etl_settings_loader.py"]
        REPO["persistence/etl_repository.py"]
        DB["persistence/postgres_db.py"]
        DDL["persistence/schema.sql"]
    end
    BOOT["src/bootstrap.py"]

    ST --> CL -- "HTTP JSON" --> API
    API & CLI --> RUN & REP
    RUN & REP --> RL & MD
    RUN & REP -.-> PORTS
    SM & FR & RW & REPO -.implements.-> PORTS
    REPO --> DB --> DDL
    BOOT --> SM & FR & RW & REPO & CFG
```

### Cấu trúc thư mục triển khai

```text
configs/
├── settings.yaml
└── schemas/{ocr_source.yaml, branch_a.yaml, branch_b.yaml}
scripts/generate_etl_sample_data.py
src/
├── bootstrap.py                       # thêm build_etl_services
├── domain/etl/{models.py, rules.py}
├── application/etl/{ports.py, services.py, run_etl_pipeline.py, generate_quality_report.py}
├── infrastructure/
│   ├── config/etl_settings_loader.py
│   ├── etl/{file_readers.py, schema_mapper.py, report_writer.py}
│   └── persistence/{schema.sql, etl_repository.py}
└── presentation/
    ├── api/routers/etl.py
    └── cli/run_etl_pipeline.py
ui/
├── api_client.py
└── pages/etl_pipeline.py
tests/{unit, integration, e2e, fakes}
```

## Components and Interfaces

### 1. Hợp đồng dữ liệu `configs/schemas/*.yaml`
- `branch_a.yaml`: `path: data/raw/etl_sources/branch_a.csv`, `format: csv`, `required_columns: [txn, day, sku, qty, unit_vnd]`, `constants: {branch_id: SRC_A}`, `date_formats: ["%d/%m/%Y"]`.
- `branch_b.yaml`: `path: data/raw/etl_sources/branch_b.xlsx`, `format: xlsx`, `sheet: Sheet1`, `required_columns: [id, date, item, quantity, price]`, `constants: {branch_id: SRC_B}`, `date_formats: ["%Y-%m-%d"]`.
- `ocr_source.yaml`: `path: data/processed/ocr_invoices.csv`, `format: csv`, `encoding: utf-8-sig`, `required_columns: [doc_id, invoice_no, date, vendor, total_vnd]`, `columns: {txn_id: invoice_no, date: date, unit_vnd: total_vnd}`, `constants: {branch_id: SRC_OCR, sku: OCR_INVOICE, qty: "1"}`, `date_formats: ["%Y-%m-%d"]`.

### 2. `src/domain/etl/models.py` & `rules.py`
- Ngoại lệ miền: `ContractError`, `SourceFileError`, `SourceSchemaError`, `ReconciliationError`, `EtlLoadError`.
- Hằng: `CANONICAL_FIELDS = ("branch_id", "txn_id", "date", "sku", "qty", "unit_vnd")`, `REASON_PRIORITY = ("MISSING_KEY", "BAD_DATE", "INVALID_QTY", "INVALID_PRICE", "UNKNOWN_SKU")`.
- Dataclasses bất biến (`frozen=True`): `SourceContract`, `Product`, `RawRow`, `SourceData`, `StagingRow`, `TxnKey`, `RowContent`, `CleanCandidate`, `RejectRecord`, `ValidationOutcome`, `Classification`, `CleanTransaction`, `RunSummary` (có `@property def balanced`), `RunPlan`, `SourceStats`, `QualityReport`.
- Hàm thuần trong `rules.py`:
  - `clean_cell`, `parse_date_by_formats`, `to_iso`, `parse_qty`, `parse_unit_vnd`, `missing_required_columns`
  - `map_row`, `validate_staging_row`
  - `classify_batch`, `conflict_reject`, `to_clean_transaction`
  - `build_summary`, `check_balance`, `contract_digest`, `compute_run_id`, `failed_run_id`, `derive_source_stats`

### 3. `src/infrastructure/` & `src/application/etl/`
- `YamlContractLoader`, `FileSourceReader` (chỉ đọc `CSV`/`XLSX` với `dtype=str, keep_default_na=False`), `ReportWriter` (ghi `etl_quality_<run_id>.{json,md}` qua `PathGuard`).
- `EtlRepository` & `PgEtlTransaction` (`psycopg` v3): `lock`, `purge_run`, `upsert_products`, `fetch_existing`, `upsert_run_log`, `insert_staging`, `insert_rejects` (`JSONB`), `insert_clean`, `count_by_run`, `record_failed_run`, cùng các hàm truy vấn thống kê & `list_rejects(run_id, reason=None, limit=200)`.
- `EtlServices(run_pipeline: RunEtlPipeline, report: GenerateQualityReport)`.

### 4. RESTful API Endpoints (`src/presentation/api/routers/etl.py`)

| Method & Path | Mô tả | Mã HTTP |
| :--- | :--- | :--- |
| `GET /api/v1/etl/sources` | Danh sách hợp đồng nguồn khả dụng trong `configs/schemas/` | `200` |
| `POST /api/v1/etl/runs` | Body `{"sources": [...] \| null}` -> chạy `RunEtlPipeline.run` | `200`, `400` (`ContractError`/`SourceSchemaError`/`SourceFileError`), `409`/`500` (`ReconciliationError`/`EtlLoadError`) |
| `GET /api/v1/etl/runs/latest` | Báo cáo chất lượng `QualityReport` của lần chạy `SUCCESS` gần nhất | `200`, `404` |
| `GET /api/v1/etl/runs/{run_id}` | Báo cáo chất lượng `QualityReport` theo `run_id` | `200`, `404` |
| `GET /api/v1/etl/runs/{run_id}/rejects` | Danh sách dòng bị cách ly (`?reason=...&limit=200`), kèm `raw` JSON | `200` |

## Data Models (PostgreSQL Schemas `staging` & `clean`)

- `staging.staging_transactions`: PK `id`, FK `run_id -> clean.run_log`, `raw_payload JSONB NOT NULL`, `UNIQUE (run_id, source_file, row_no)`.
- `clean.products`: PK `sku`, `name TEXT NOT NULL`.
- `clean.run_log`: PK `run_id`, `started_at TIMESTAMPTZ`, `input_count`, `accepted`, `rejected`, `duplicates`, `status IN ('SUCCESS','FAILED')`, `CHECK (status <> 'SUCCESS' OR input_count = accepted + rejected + duplicates)`.
- `clean.clean_transactions`: PK `(branch_id, txn_id)`, FK `sku -> clean.products`, FK `run_id -> clean.run_log`, `qty > 0`, `unit_vnd >= 0`.
- `clean.rejects`: PK `id`, FK `run_id -> clean.run_log`, `source`, `row_no`, `reason IN ('MISSING_KEY','BAD_DATE','INVALID_QTY','INVALID_PRICE','UNKNOWN_SKU','CONFLICT_KEY')`, `raw JSONB NOT NULL`.
