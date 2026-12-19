"""File metadata helpers (MIME detection, timestamps, OneDrive cloud-only flags; no hashing)."""

from __future__ import annotations

import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path

from app.domain.models import ScannedFile

# Windows FILE_ATTRIBUTE_* flags for OneDrive / cloud placeholder files:
# FILE_ATTRIBUTE_OFFLINE (0x1000), FILE_ATTRIBUTE_RECALL_ON_OPEN (0x40000),
# FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS (0x400000)
_CLOUD_PLACEHOLDER_MASK = 0x00400000 | 0x00040000 | 0x00001000


def detect_mime_type(path: Path) -> str | None:
    """Return guessed MIME type for a file path, or None."""
    mime_type, _ = mimetypes.guess_type(str(path), strict=False)
    return mime_type


def is_cloud_only_stat(stat_result: os.stat_result) -> bool:
    """Return True when Windows file attributes indicate a cloud-only placeholder."""
    attrs = getattr(stat_result, "st_file_attributes", 0)
    return bool(attrs & _CLOUD_PLACEHOLDER_MASK)


def extract_file_metadata(
    path: Path, stat_result: os.stat_result | None = None
) -> ScannedFile:
    """Build a ScannedFile record from filesystem stat metadata without opening or hashing."""
    stat_info = stat_result if stat_result is not None else path.stat(follow_symlinks=False)
    resolved_path = os.path.abspath(str(path))
    return ScannedFile(
        path=resolved_path,
        filename=path.name,
        extension=path.suffix.lower(),
        size_bytes=stat_info.st_size,
        modified_at=datetime.fromtimestamp(stat_info.st_mtime, tz=timezone.utc),
        mime_type=detect_mime_type(path),
        is_cloud_only=is_cloud_only_stat(stat_info),
    )
