"""Domain models and contracts shared across services and core logic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True)
class ScannedFile:
    path: str  # canonical absolute path
    filename: str
    extension: str  # lowercase, with dot
    size_bytes: int
    modified_at: datetime
    mime_type: str | None = None
    is_cloud_only: bool = False


@dataclass
class ExtractionResult:
    """Normalized extraction outcome returned by every file extractor (never raised)."""

    text: str
    success: bool
    page_count: int | None = None
    used_ocr: bool = False
    warning: str | None = None
    # Allowed error_code values:
    # "password_protected", "corrupt", "ocr_unavailable", "no_text", "empty", "too_large", "io_error"
    error_code: str | None = None


@dataclass
class Classification:
    category: str
    subcategory: str
    document_type: str
    suggested_filename: str
    confidence: float  # 0..1
    source: Literal["rule", "ai", "manual"]
    reason: str
    sensitive: bool  # decided locally, never by the AI


@dataclass(frozen=True)
class PlanItemModel:
    file_id: int
    action: str
    destination_path: str
    suggested_filename: str
    conflict_note: str | None = None
