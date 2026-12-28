from __future__ import annotations

from pathlib import Path

from src.domain.ocr.models import RawDataProtectedError


class PathGuard:
    """Chặn mọi thao tác ghi, ghi đè, đổi tên hoặc xóa trên vùng dữ liệu gốc bất biến (data/raw/)."""

    def __init__(self, raw_root: Path) -> None:
        self._raw_root: Path = Path(raw_root).resolve(strict=False)
        self._raw_parts: tuple[str, ...] = tuple(
            part.casefold() for part in self._raw_root.parts
        )

    @property
    def raw_root(self) -> Path:
        return self._raw_root

    def is_protected(self, path: Path) -> bool:
        resolved = Path(path).resolve(strict=False)
        target_parts = tuple(part.casefold() for part in resolved.parts)
        return (
            len(target_parts) >= len(self._raw_parts)
            and target_parts[: len(self._raw_parts)] == self._raw_parts
        )

    def ensure_writable(self, path: Path) -> Path:
        candidate = Path(path)
        if self.is_protected(candidate):
            raise RawDataProtectedError(
                f"Từ chối ghi vào vùng dữ liệu bất biến '{self._raw_root}': {candidate}"
            )
        return candidate
