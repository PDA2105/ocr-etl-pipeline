---
name: layered-arch-guard
description: >-
  Enforce strict 4-layer Clean/Layered Architecture boundaries (domain,
  application, infrastructure, presentation) when writing, reviewing, or
  refactoring Python projects. Use whenever adding modules, creating use cases,
  editing database repositories, building UI pages, or checking that business
  logic does not leak into UI or infrastructure code.
---

# layered-arch-guard

Enforce clean, one-way dependency boundaries across a 4-layer architecture (`presentation -> application -> domain <- infrastructure`) so business logic stays testable, isolated, and easy to swap.

## When to Use

- Adding new features, use cases, services, or repositories in a layered Python codebase.
- Reviewing pull requests or refactored files for misplaced imports or mixed responsibilities.
- Setting up folder structure for a new backend, data pipeline, or UI-backed application.
- Resolving tight coupling between UI components, business rules, file I/O, or database queries.

## Layer Rules and Allowed Imports

Validate every created or modified file against these boundaries:

### Domain (`src/domain/`)

- **Responsibility:** pure business entities, value objects, constants, and validation rules.
- **Allowed imports:** Python standard library only (`dataclasses`, `datetime`, `re`, `enum`, `typing`).
- **Forbidden imports:** UI frameworks (Streamlit, FastAPI), data/image/ML libraries (`pandas`, OpenCV, Tesseract, `scikit-learn`), and database drivers (`psycopg`, SQLAlchemy, `sqlite3`).
- **Why:** domain rules must remain fast to unit test and completely independent of external tools.

### Application (`src/application/`)

- **Responsibility:** use cases and workflow orchestration connecting domain rules to repository/service interfaces.
- **Allowed imports:** `src/domain/` and abstractions/protocols.
- **Forbidden imports:** raw SQL queries, direct filesystem writes outside injected services, and UI rendering code.
- **Why:** use cases describe what the system does without locking into how data is stored or displayed.

### Infrastructure (`src/infrastructure/`)

- **Responsibility:** database repositories, SQL DDL/queries, transaction management, file readers/writers, external clients, OCR/image preprocessing, and parsers.
- **Allowed imports:** `src/domain/`, `src/application/` interfaces, and third-party libraries (`pandas`, OpenCV, `psycopg`, SQLAlchemy, etc.).
- **Why:** isolating external I/O here lets you swap storage engines (such as moving from SQLite to PostgreSQL) without rewriting domain or application logic.

### Presentation (`src/presentation/`)

- **Responsibility:** UI pages (Streamlit/web), CLI entrypoints, request/response formatting, and user input capture.
- **Allowed imports:** `src/application/` use cases and simple view DTOs.
- **Forbidden imports:** direct database connections, raw SQL, regex parsing rules, or business validation logic.
- **Why:** keeping UI thin avoids duplicating rules across CLI and web interfaces.

## Verification Workflow

Before finishing any coding task, run this checklist:

1. Inspect imports in every modified file under `src/domain/`, `src/application/`, `src/infrastructure/`, and `src/presentation/`.
2. Flag and relocate any violating logic:
   - Move SQL/file I/O out of `application/` or `presentation/` into `infrastructure/`.
   - Move validation/calculation rules out of `presentation/` or `infrastructure/` into `domain/`.
3. Verify the dependency direction flows strictly inward toward `domain/`: `presentation -> application -> domain <- infrastructure`.
4. Run unit tests for `domain/` without starting databases or UI servers: `pytest tests/unit/`.
5. Confirm linters and tests pass cleanly before marking the task done.

## Gotchas

- Avoid putting convenience `pandas.DataFrame` transformations inside `domain/`; convert rows into pure dataclasses in `infrastructure/` or at the boundary.
- Avoid swallowing database errors in `infrastructure/` without raising clear domain/application exceptions so `presentation/` can report accurate status to the user.
- Keep `configs/` and environment variables read in one place inside `infrastructure/` or entrypoint wiring, not scattered inside `domain/`.
