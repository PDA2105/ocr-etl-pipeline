from __future__ import annotations

import ast
import re
from pathlib import Path

DOMAIN_FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "cv2",
        "PIL",
        "pytesseract",
        "pandas",
        "psycopg",
        "sqlalchemy",
        "fastapi",
        "pydantic",
        "streamlit",
        "httpx",
        "sqlite3",
        "openpyxl",
        "yaml",
        "numpy",
        "ui",
        "os",
        "shutil",
        "subprocess",
        "socket",
    }
)
DOMAIN_FORBIDDEN_IO_ATTRS = frozenset(
    {
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "open",
        "mkdir",
        "unlink",
        "rename",
        "rmdir",
    }
)
APPLICATION_FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "fastapi",
        "streamlit",
        "httpx",
        "psycopg",
        "sqlalchemy",
        "cv2",
        "PIL",
        "pytesseract",
        "pandas",
        "sqlite3",
        "ui",
    }
)
INFRASTRUCTURE_FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "fastapi",
        "streamlit",
        "sqlite3",
        "ui",
    }
)
PRESENTATION_FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "streamlit",
        "psycopg",
        "sqlalchemy",
        "sqlite3",
        "cv2",
        "pytesseract",
        "ui",
    }
)
UI_FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "src",
        "fastapi",
        "psycopg",
        "sqlalchemy",
        "sqlite3",
        "cv2",
        "pytesseract",
        "pandas",
        "openpyxl",
    }
)
SQL_PREFIXES = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE", "DROP TABLE")


def _extract_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """Trả về danh sách (lineno, module_name) cho mọi lệnh import trong cây AST."""
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imports.append((node.lineno, node.module))
    return imports


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    """Lấy id các nút Constant đóng vai trò docstring của module/class/function."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def check_domain_source(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []

    for lineno, mod in _extract_imports(tree):
        top = mod.split(".")[0]
        if top in DOMAIN_FORBIDDEN_TOP_LEVEL:
            violations.append(f"{label}:{lineno}: domain cấm import '{mod}'")
        if mod.startswith(("src.application", "src.infrastructure", "src.presentation")):
            violations.append(f"{label}:{lineno}: domain cấm phụ thuộc ngược vào '{mod}'")

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "open":
                violations.append(f"{label}:{node.lineno}: domain cấm gọi open()")
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in DOMAIN_FORBIDDEN_IO_ATTRS
            ):
                violations.append(
                    f"{label}:{node.lineno}: domain cấm gọi phương thức I/O '.{node.func.attr}()'"
                )
    return violations


def check_application_source(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []

    for lineno, mod in _extract_imports(tree):
        top = mod.split(".")[0]
        if top in APPLICATION_FORBIDDEN_TOP_LEVEL:
            violations.append(f"{label}:{lineno}: application cấm import '{mod}'")
        if mod.startswith(("src.infrastructure", "src.presentation")):
            violations.append(f"{label}:{lineno}: application cấm import '{mod}'")

    doc_ids = _docstring_node_ids(tree)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in doc_ids
        ):
            normalized = " ".join(node.value.strip().upper().split())
            for prefix in SQL_PREFIXES:
                if normalized.startswith(prefix) or f" {prefix}" in normalized:
                    violations.append(
                        f"{label}:{node.lineno}: application cấm chứa câu lệnh SQL ('{prefix.strip()}')"
                    )
                    break
    return violations


def check_infrastructure_source(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []

    for lineno, mod in _extract_imports(tree):
        top = mod.split(".")[0]
        if top in INFRASTRUCTURE_FORBIDDEN_TOP_LEVEL:
            violations.append(f"{label}:{lineno}: infrastructure cấm import '{mod}'")
        if mod.startswith("src.presentation"):
            violations.append(f"{label}:{lineno}: infrastructure cấm phụ thuộc vào '{mod}'")
    return violations


def check_presentation_source(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []

    for lineno, mod in _extract_imports(tree):
        top = mod.split(".")[0]
        if top in PRESENTATION_FORBIDDEN_TOP_LEVEL:
            violations.append(f"{label}:{lineno}: presentation cấm import trực tiếp '{mod}'")
        if top == "src":
            allowed = (
                mod == "src.bootstrap"
                or mod.startswith("src.application")
                or mod.startswith("src.presentation")
                or (mod.startswith("src.domain.") and mod.endswith(".models"))
            )
            if not allowed:
                violations.append(
                    f"{label}:{lineno}: presentation chỉ được import src.application, "
                    f"src.domain.*.models hoặc src.bootstrap (gặp '{mod}')"
                )
    return violations


def check_ui_client_source(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []

    for lineno, mod in _extract_imports(tree):
        top = mod.split(".")[0]
        if top in UI_FORBIDDEN_TOP_LEVEL:
            violations.append(
                f"{label}:{lineno}: ui/ là HTTP Client độc lập, cấm import trực tiếp '{mod}'"
            )
    return violations


def check_no_sqlite_anywhere(source: str, label: str) -> list[str]:
    tree = ast.parse(source, filename=label)
    violations: list[str] = []
    for lineno, mod in _extract_imports(tree):
        if mod.split(".")[0] == "sqlite3":
            violations.append(f"{label}:{lineno}: cấm sử dụng sqlite3 ('{mod}')")
    return violations


def _iter_py_files(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(directory.rglob("*.py"))


def test_architecture_layer_boundaries() -> None:
    src_root = Path("src")
    ui_root = Path("ui")
    assert src_root.is_dir()
    assert ui_root.is_dir()

    violations: list[str] = []
    for py_file in _iter_py_files(src_root) + _iter_py_files(ui_root):
        source = py_file.read_text(encoding="utf-8")
        label = py_file.as_posix()
        violations.extend(check_no_sqlite_anywhere(source, label))

    for py_file in _iter_py_files(src_root / "domain"):
        violations.extend(
            check_domain_source(py_file.read_text(encoding="utf-8"), py_file.as_posix())
        )

    for py_file in _iter_py_files(src_root / "application"):
        violations.extend(
            check_application_source(py_file.read_text(encoding="utf-8"), py_file.as_posix())
        )

    for py_file in _iter_py_files(src_root / "infrastructure"):
        violations.extend(
            check_infrastructure_source(py_file.read_text(encoding="utf-8"), py_file.as_posix())
        )

    for py_file in _iter_py_files(src_root / "presentation"):
        violations.extend(
            check_presentation_source(py_file.read_text(encoding="utf-8"), py_file.as_posix())
        )

    for py_file in _iter_py_files(ui_root):
        violations.extend(
            check_ui_client_source(py_file.read_text(encoding="utf-8"), py_file.as_posix())
        )

    assert violations == [], "Phát hiện vi phạm kiến trúc 4 tầng & Client–Server:\n" + "\n".join(
        violations
    )


def test_architecture_scanner_catches_synthetic_violations() -> None:
    assert check_domain_source("import cv2\n", "domain_bad.py")
    assert check_domain_source("import fastapi\n", "domain_web.py")
    assert check_domain_source("from pathlib import Path\nPath('a').read_text()\n", "domain_io.py")
    assert check_domain_source("open('a.txt', 'w')\n", "domain_open.py")
    assert check_application_source("import fastapi\n", "app_api.py")
    assert check_application_source("import streamlit as st\n", "app_ui.py")
    assert check_application_source("q = 'SELECT * FROM ocr.images'\n", "app_sql.py")
    assert check_infrastructure_source("import fastapi\n", "infra_api.py")
    assert check_presentation_source(
        "from src.infrastructure.persistence.postgres_db import PostgresDb\n",
        "pres_infra.py",
    )
    assert check_presentation_source("import streamlit as st\n", "pres_st.py")
    assert check_presentation_source(
        "from src.domain.ocr.rules import validate_date\n",
        "pres_rules.py",
    )
    assert check_ui_client_source("from src.bootstrap import build_services\n", "ui_src.py")
    assert check_ui_client_source("import psycopg\n", "ui_db.py")
    assert check_no_sqlite_anywhere("import sqlite3\n", "any.py")


def test_no_legacy_topic_codes_in_code_and_configs() -> None:
    pattern = re.compile(
        r"(?<![a-z0-9])(?:" + "b" + "04|" + "c" + r"02)(?![0-9a-f]{5})",
        re.IGNORECASE,
    )
    checked_roots = (
        Path("src"),
        Path("ui"),
        Path("configs"),
        Path("tests"),
        Path("scripts"),
        Path(".kiro/specs"),
    )
    offenders: list[str] = []

    for root in checked_roots:
        if not root.exists():
            continue
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file() or "__pycache__" in file_path.parts:
                continue
            rel = file_path.as_posix()
            match_path = pattern.search(rel)
            if match_path:
                offenders.append(f"{rel}: tên đường dẫn chứa mã đề '{match_path.group(0)}'")
            if file_path.suffix in {".py", ".yaml", ".yml", ".sql", ".ini", ".toml", ".md"}:
                content = file_path.read_text(encoding="utf-8")
                match_content = pattern.search(content)
                if match_content:
                    offenders.append(
                        f"{rel}: nội dung chứa mã đề '{match_content.group(0)}'"
                    )

    assert offenders == [], "Phát hiện mã đề tài trong code/config:\n" + "\n".join(offenders)
