from __future__ import annotations

import importlib
from pathlib import Path


def test_smoke_import_all_skeleton_packages() -> None:
    packages = (
        "src",
        "src.domain",
        "src.domain.ocr",
        "src.domain.etl",
        "src.application",
        "src.application.ocr",
        "src.application.etl",
        "src.infrastructure",
        "src.infrastructure.config",
        "src.infrastructure.storage",
        "src.infrastructure.ocr",
        "src.infrastructure.etl",
        "src.infrastructure.persistence",
        "src.presentation",
        "src.presentation.api",
        "src.presentation.api.routers",
        "src.presentation.cli",
        "ui",
        "ui.pages",
        "tests.fakes",
    )
    for pkg in packages:
        module = importlib.import_module(pkg)
        assert module is not None

    assert not Path("src/presentation/ui").exists()


def test_settings_yaml_exists_without_hardcoded_dsn() -> None:
    settings_path = Path("configs/settings.yaml")
    assert settings_path.is_file()
    content = settings_path.read_text(encoding="utf-8")
    assert "data/raw" in content
    assert "data/processed/ocr_invoices.csv" in content
    assert "postgresql://" not in content.lower()
    assert "postgres://" not in content.lower()
