"""Validates AI responses as untrusted data against CATEGORY_TREE and filename safety rules."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.ai.schemas import AiClassificationResponse
from app.core.filename import sanitize_filename
from app.domain.categories import is_valid_category, normalize_category_pair
from app.domain.models import Classification

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_MAX_REASON_CHARS = 200
_MAX_DOC_TYPE_CHARS = 60


def _clean_text(value: str, max_len: int) -> str:
    cleaned = _CONTROL_CHARS_RE.sub(" ", value or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len].strip()


def _validate_suggested_filename(raw_name: str, original_filename: str) -> str | None:
    """Reject path separators/traversal, sanitize, and force the original file extension."""
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    if "/" in raw_name or "\\" in raw_name or ".." in raw_name:
        return None

    orig_ext = Path(original_filename).suffix.lower()
    raw_stem = Path(raw_name.strip()).stem
    candidate = f"{raw_stem}{orig_ext}" if orig_ext else raw_name.strip()
    safe = sanitize_filename(candidate)
    if "/" in safe or "\\" in safe or ".." in safe:
        return None

    # Force exact original extension regardless of what the AI returned
    if orig_ext:
        safe_stem = Path(safe).stem or Path(original_filename).stem or "document"
        safe = sanitize_filename(f"{safe_stem}{orig_ext}")
        if not safe.lower().endswith(orig_ext):
            return None
    return safe


class ResponseValidator:
    """Ensures AI output is treated purely as untrusted data, never a path or command."""

    def validate(
        self,
        raw_payload: str | dict[str, Any],
        *,
        original_filename: str,
        local_sensitive: bool,
    ) -> Classification | None:
        """Validate a Groq JSON response and return a safe Classification or None on any failure."""
        if isinstance(raw_payload, str):
            try:
                data = json.loads(raw_payload)
            except (json.JSONDecodeError, TypeError, ValueError):
                return None
        elif isinstance(raw_payload, dict):
            data = raw_payload
        else:
            return None

        if not isinstance(data, dict):
            return None

        try:
            parsed = AiClassificationResponse.model_validate(data)
        except ValidationError:
            return None

        if not math.isfinite(parsed.confidence) or not (0.0 <= parsed.confidence <= 1.0):
            return None

        cat = parsed.category.strip()
        sub = parsed.subcategory.strip()
        if not is_valid_category(cat, sub):
            return None
        cat, sub = normalize_category_pair(cat, sub)

        safe_name = _validate_suggested_filename(parsed.suggested_filename, original_filename)
        if safe_name is None:
            return None

        doc_type = _clean_text(parsed.document_type, _MAX_DOC_TYPE_CHARS) or "Document"
        reason = _clean_text(parsed.reason, _MAX_REASON_CHARS) or "Classified using excerpt."

        return Classification(
            category=cat,
            subcategory=sub,
            document_type=doc_type,
            suggested_filename=safe_name,
            confidence=float(parsed.confidence),
            source="ai",
            reason=reason,
            # Sensitivity is ALWAYS decided locally, never by the AI.
            sensitive=bool(local_sensitive),
        )
