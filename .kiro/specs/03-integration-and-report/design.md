# Design Document — 03: Integration, API/UI Deployment & Reconciliation Report

## Overview

Spec này lắp ghép phân hệ OCR và phân hệ ETL thành kiến trúc doanh nghiệp hoàn chỉnh:
- **Backend Service (`src/`)**: Ứng dụng FastAPI hợp nhất (`src/presentation/api/app.py`) gắn vào `AppServices` tại `src/bootstrap.py`, làm việc trên một cơ sở dữ liệu PostgreSQL duy nhất gồm 3 schema (`ocr`, `staging`, `clean`).
- **UI Client (`ui/`)**: Ứng dụng Streamlit 3 tab (`ui/app.py`) tách rời hoàn toàn khỏi `src/`, chỉ gọi RESTful API qua `httpx` (`API_BASE_URL`).
- **CI Pipeline (`.github/workflows/ci.yml`)**: Chạy tách bạch Job 1 (`unit` + `architecture` không cần DB) và Job 2 (`integration` + `e2e` với container `postgres:16` + `tesseract-ocr` và cờ `CI=true`).

## Architecture

```mermaid
flowchart TB
    subgraph UI["ui/ (Streamlit Web Client - Port 8501)"]
        UAPP["ui/app.py (3 Tabs)"]
        UP1["pages/ocr_review.py"]
        UP2["pages/etl_pipeline.py"]
        UP3["pages/reconciliation.py"]
        UCL["api_client.py (httpx)"]
    end

    subgraph API_LAYER["src/presentation/api/ (FastAPI - Port 8000)"]
        FAPP["app.py (/health, exception handlers)"]
        R1["routers/ocr.py"]
        R2["routers/etl.py"]
        R3["routers/reconciliation.py"]
    end

    subgraph APP_LAYER["src/application/"]
        AO["ocr/ (Extract, Review, Evaluate)"]
        AE["etl/ (RunEtlPipeline, GenerateQualityReport)"]
        AI["integration/handoff_service.py"]
    end

    subgraph DOM_LAYER["src/domain/"]
        DO["ocr/{models,rules}.py"]
        DE["etl/{models,rules}.py"]
        DI["integration/{models,rules}.py"]
    end

    subgraph INF_LAYER["src/infrastructure/"]
        IO["ocr/* + etl/* + storage/path_guard.py"]
        PG[("PostgreSQL 16<br/>Schemas: ocr, staging, clean")]
    end

    UAPP --> UP1 & UP2 & UP3 --> UCL
    UCL -- "HTTP REST JSON / FileResponse" --> FAPP
    FAPP --> R1 & R2 & R3
    R1 --> AO
    R2 --> AE & AI
    R3 --> AI
    AI --> AO & AE & DI
    AO --> DO
    AE --> DE
    IO --> PG
```

## Components and Interfaces

### 1. `src/domain/integration/` & `src/application/integration/`
- `models.py`: `OCR_CSV_NAME = "ocr_invoices.csv"`, `OCR_SKU = "OCR_INVOICE"`, `HandoffState = Literal["NOT_RUN", "MATCH", "MISMATCH"]`, `Verdict = Literal["PASS", "FAIL", "NO_RUN"]`, `PreflightResult` (có `@property def ready`), `HandoffCheck`, `ReconciliationReport`.
- `rules.py`: `evaluate_preflight`, `check_handoff`, `decide_verdict`, `build_notes`, `build_report`.
- `handoff_service.py`: `HandoffService.preflight()`, `HandoffService.reconcile(run_id, split_set)`, `HandoffService.write_report(report)`.
- `src/bootstrap.py`: `AppServices(ocr: OcrServices, etl: EtlServices, handoff: HandoffService)` dựng từ `build_app_services()`.

### 2. FastAPI Unified Application (`src/presentation/api/app.py`)
- `create_app(services: AppServices | None = None) -> FastAPI`:
  - Khi `services` được truyền vào (trong `pytest` với `TestClient`), gắn thẳng vào `app.state.services` mà không cần mở kết nối PostgreSQL thật.
  - Khi chạy production (`uvicorn src.presentation.api.app:create_app --factory`), `lifespan` tự động dựng `AppServices` từ `configs/settings.yaml` và `DATABASE_DSN`.
- Endpoint bổ sung:
  - `GET /health` -> `{"status": "ok"}`
  - `GET /api/v1/etl/preflight` -> `PreflightResult`
  - `GET /api/v1/reconciliation?split_set=test&run_id=...` -> `ReconciliationReport`
  - `POST /api/v1/reconciliation/report` -> ghi `data/reports/integration_<run_id>.{json,md}`

### 3. DDL Hợp nhất `src/infrastructure/persistence/schema.sql` (3 Schemas, 9 Bảng)

```sql
-- ======================= SCHEMA: ocr =======================
CREATE SCHEMA IF NOT EXISTS ocr;

CREATE TABLE IF NOT EXISTS ocr.images (
    doc_id        TEXT PRIMARY KEY,
    path          TEXT NOT NULL,
    template_id   TEXT NOT NULL CHECK (template_id IN ('TPL1', 'TPL2')),
    split_set     TEXT NOT NULL CHECK (split_set IN ('dev', 'test')),
    quality_type  TEXT NOT NULL CHECK (quality_type IN ('clear', 'hard'))
);

CREATE TABLE IF NOT EXISTS ocr.labels (
    doc_id      TEXT   PRIMARY KEY REFERENCES ocr.images (doc_id),
    invoice_no  TEXT   NOT NULL,
    date        DATE   NOT NULL,
    vendor      TEXT   NOT NULL,
    total_vnd   BIGINT NOT NULL CHECK (total_vnd >= 0)
);

CREATE TABLE IF NOT EXISTS ocr.extraction (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id        TEXT    NOT NULL REFERENCES ocr.images (doc_id),
    field         TEXT    NOT NULL CHECK (field IN ('invoice_no', 'date', 'vendor', 'total_vnd')),
    raw           TEXT    NULL,
    normalized    TEXT    NULL,
    needs_review  BOOLEAN NOT NULL,
    CONSTRAINT uq_extraction_doc_field UNIQUE (doc_id, field)
);

CREATE TABLE IF NOT EXISTS ocr.corrections (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_id      TEXT        NOT NULL REFERENCES ocr.images (doc_id),
    field       TEXT        NOT NULL CHECK (field IN ('invoice_no', 'date', 'vendor', 'total_vnd')),
    before_val  TEXT        NULL,
    after_val   TEXT        NOT NULL,
    edited_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_corrections_doc ON ocr.corrections (doc_id, edited_at, id);

-- ======================= SCHEMAS: staging, clean =======================
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS clean;

CREATE TABLE IF NOT EXISTS clean.run_log (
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

CREATE TABLE IF NOT EXISTS clean.products (
    sku   TEXT PRIMARY KEY,
    name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clean.clean_transactions (
    branch_id    TEXT   NOT NULL,
    txn_id       TEXT   NOT NULL,
    date         DATE   NOT NULL,
    sku          TEXT   NOT NULL REFERENCES clean.products (sku),
    qty          INT    NOT NULL CHECK (qty > 0),
    unit_vnd     BIGINT NOT NULL CHECK (unit_vnd >= 0),
    source_file  TEXT   NOT NULL,
    run_id       TEXT   NOT NULL REFERENCES clean.run_log (run_id),
    PRIMARY KEY (branch_id, txn_id)
);
CREATE INDEX IF NOT EXISTS ix_clean_transactions_run_id ON clean.clean_transactions (run_id);

CREATE TABLE IF NOT EXISTS clean.rejects (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id    TEXT   NOT NULL REFERENCES clean.run_log (run_id),
    source    TEXT   NOT NULL,
    row_no    INT    NOT NULL,
    reason    TEXT   NOT NULL CHECK (reason IN
              ('MISSING_KEY','BAD_DATE','INVALID_QTY','INVALID_PRICE','UNKNOWN_SKU','CONFLICT_KEY')),
    raw       JSONB  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rejects_run_id ON clean.rejects (run_id);

CREATE TABLE IF NOT EXISTS staging.staging_transactions (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        TEXT  NOT NULL REFERENCES clean.run_log (run_id),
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
CREATE INDEX IF NOT EXISTS ix_staging_run_id ON staging.staging_transactions (run_id);
```

### 4. `.env.example` & Docker Compose
```dotenv
POSTGRES_USER=ocr_etl
POSTGRES_PASSWORD=change_me_locally
POSTGRES_DB=ocr_etl
POSTGRES_PORT=5432
DATABASE_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl
TEST_DATABASE_DSN=postgresql://ocr_etl:change_me_locally@127.0.0.1:5432/ocr_etl_test
API_BASE_URL=http://127.0.0.1:8000
```
