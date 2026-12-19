"""Shared text normalization and safe preflight checks for all extractors."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import MAX_TEXT_CHARS
from app.domain.models import ExtractionResult

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_HORIZ_WS_RE = re.compile(r"[^\S\n]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")


def normalize_text(raw: str, max_chars: int = MAX_TEXT_CHARS) -> str:
    """Strip control characters, normalize whitespace, and cap length at `max_chars`."""
    if not raw:
        return ""
    cleaned = raw.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    lines = [_HORIZ_WS_RE.sub(" ", line).strip() for line in cleaned.split("\n")]
    normalized = "\n".join(lines)
    normalized = _MULTI_NL_RE.sub("\n\n", normalized).strip()
    if len(normalized) > max_chars:
        return normalized[:max_chars].rstrip()
    return normalized


def preflight_file(file_path: str, max_bytes: int) -> tuple[Path | None, ExtractionResult | None]:
    """Validate file existence, regular file status, non-empty size, and size cap."""
    path = Path(file_path)
    try:
        if not path.exists() or not path.is_file():
            return None, ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning="File does not exist or cannot be accessed.",
            )
        size_bytes = path.stat().st_size
    except OSError as exc:
        return None, ExtractionResult(
            text="",
            success=False,
            error_code="io_error",
            warning=f"Could not read file metadata: {exc}",
        )

    if size_bytes == 0:
        return None, ExtractionResult(
            text="",
            success=False,
            error_code="empty",
            warning="File is empty.",
        )

    if size_bytes > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        return None, ExtractionResult(
            text="",
            success=False,
            error_code="too_large",
            warning=f"File exceeds the {limit_mb} MB limit.",
        )

    return path, None
