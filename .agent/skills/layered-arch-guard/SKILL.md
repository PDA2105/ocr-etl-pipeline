---
name: layered-arch-guard
description: >-
  Enforce strict 4-layer Clean/Layered Architecture boundaries (domain,
  application, infrastructure, presentation/{api,cli}) plus decoupled external
  UI client (ui/) when writing, reviewing, or refactoring Python projects. Use
  whenever adding modules, creating use cases, editing database repositories,
  building FastAPI routers, or building Streamlit UI pages.
---

# layered-arch-guard

Enforce clean, one-way dependency boundaries across a 4-layer Backend (`src/presentation -> src/application -> src/domain <- src/infrastructure`) and a physically decoupled UI Client (`ui/` communicating strictly over HTTP REST API via `httpx`).

## Layer Rules and Allowed Imports

Validate every created or modified file against these boundaries:

### 1. Domain (`src/domain/`)

- **Responsibility:** pure business entities, value objects, constants, and validation rules.
- **Allowed imports:** Python standard library only (`dataclasses`, `datetime`, `re`, `enum`, `typing`).
- **Forbidden imports:** Web/UI frameworks (`fastapi`, `streamlit`, `httpx`), data/image/ML libraries (`pandas`, `cv2`, `PIL`, `pytesseract`), and database drivers (`psycopg`, `sqlalchemy`, `sqlite3`). No file/network I/O.

### 2. Application (`src/application/`)

- **Responsibility:** use cases and workflow orchestration connecting domain rules to repository/service `Protocol` interfaces (`ports.py`).
- **Allowed imports:** `src/domain/` and Python standard library (`pathlib`, `typing`, `dataclasses`, `datetime`).
- **Forbidden imports:** `src/infrastructure/`, `src/presentation/`, `ui/`, raw SQL strings, `fastapi`, `streamlit`, `psycopg`, `pandas`, `cv2`.

### 3. Infrastructure (`src/infrastructure/`)

- **Responsibility:** PostgreSQL repositories (`psycopg` v3), SQL DDL/queries, transaction management, file readers/writers (guarded by `PathGuard`), YAML loaders, OpenCV image preprocessing, Tesseract client, and regex parsers.
- **Allowed imports:** `src/domain/`, `src/application/` protocols, and third-party technical libraries (`psycopg`, `pandas`, `openpyxl`, `cv2`, `PIL`, `pytesseract`, `yaml`).
- **Forbidden imports:** `src/presentation/`, `ui/`, `fastapi`, `streamlit`.

### 4. Presentation (`src/presentation/api/` & `src/presentation/cli/`)

- **Responsibility:** FastAPI RESTful endpoints (`/health`, `/api/v1/...`), Pydantic request/response schemas, HTTP exception mapping, and CLI batch entrypoints (`argparse`, standard exit codes `0/1/2`).
- **Allowed imports:** `src/application/`, `src/domain.*.models`, `src/bootstrap`, `fastapi`, `pydantic`, standard library.
- **Forbidden imports:** `src/infrastructure/`, `src/domain.*.rules`, `ui/`, `streamlit`, `psycopg`, `sqlalchemy`, `sqlite3`, `cv2`, `pytesseract`.

### 5. Decoupled UI Client (`ui/`)

- **Responsibility:** Streamlit web client (`ui/app.py`, `ui/api_client.py`, `ui/pages/*`) rendering data and sending user actions to FastAPI over HTTP (`API_BASE_URL`).
- **Allowed imports:** `ui.*`, `streamlit`, `httpx`, standard library.
- **Forbidden imports:** ANY `src.*` module, `psycopg`, `sqlalchemy`, `sqlite3`, `cv2`, `pytesseract`, or direct filesystem access to `data/`.

## Verification Workflow

1. Inspect imports in every modified file under `src/` and `ui/`.
2. Ensure `src/bootstrap.py` is the sole composition root wiring `src/infrastructure/` adapters into `src/application/` services.
3. Run `pytest tests/unit/test_architecture.py -q` and `pytest tests/unit -q` without starting external DB or HTTP servers.
