"""Privacy gate enforcing opt-in, consent, sensitivity, local-only categories, and redaction."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.config import CONFIDENCE_HIGH_THRESHOLD, DEFAULT_EXCERPT_CHARS
from app.domain.categories import format_category_label

DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES: tuple[str, ...] = (
    "Bank Statements",
    "Identity Documents",
    "Tax Documents",
    "Medical Reports",
    "Prescriptions",
    "Lab Reports",
)

# Order matters: emails & IBAN & CNIC & phone numbers first, then any remaining 6+ digit runs.
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b", re.IGNORECASE)
_CNIC_RE = re.compile(r"\b\d{5}-\d{7}-\d\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s\-().]{7,18}\d)(?!\w)")
_LONG_DIGIT_RUN_RE = re.compile(r"\d{6,}")


def _normalize_label(label: str) -> str:
    return format_category_label(label or "").strip().lower()


def build_excerpt(text: str, max_chars: int = DEFAULT_EXCERPT_CHARS) -> str:
    """Return the first `max_chars` characters with emails, CNIC, IBAN, phones, and 6+ digits masked."""
    truncated = (text or "")[: max(0, max_chars)]
    masked = _EMAIL_RE.sub("[email]", truncated)
    masked = _IBAN_RE.sub("[number]", masked)
    masked = _CNIC_RE.sub("[number]", masked)
    masked = _PHONE_RE.sub("[number]", masked)
    masked = _LONG_DIGIT_RUN_RE.sub("[number]", masked)
    return masked


def compute_excerpt_sha256(excerpt: str) -> str:
    """Return SHA-256 hex digest for a masked excerpt (used in cloud_audit)."""
    return hashlib.sha256(excerpt.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CloudPolicy:
    """Runtime policy snapshot deciding whether uncertain excerpts may be sent to Groq."""

    cloud_enabled: bool = False
    consent_at: str | None = None
    local_only_categories: frozenset[str] = frozenset(DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES)
    high_threshold: float = CONFIDENCE_HIGH_THRESHOLD
    excerpt_chars: int = DEFAULT_EXCERPT_CHARS

    def is_category_local_only(self, category: str, subcategory: str) -> bool:
        """Return True if either the category or subcategory is configured to stay on-device."""
        blocked = {_normalize_label(c) for c in self.local_only_categories}
        cat_norm = _normalize_label(category)
        sub_norm = _normalize_label(subcategory)
        return cat_norm in blocked or sub_norm in blocked


class CloudGate:
    """Enforces Invariant I7: cloud calls happen only when every safety condition holds."""

    def allows(
        self,
        policy: CloudPolicy | None,
        *,
        sensitive: bool,
        local_category: str,
        local_subcategory: str,
        local_score: float,
        extraction_success: bool,
        text: str,
        is_cloud_only: bool,
    ) -> bool:
        """Return True only when all privacy, consent, and uncertainty preconditions pass."""
        if policy is None:
            return False
        if not policy.cloud_enabled:
            return False
        if not policy.consent_at:
            return False
        if sensitive:
            return False
        if is_cloud_only:
            return False
        if not extraction_success or not (text or "").strip():
            return False
        if local_score >= policy.high_threshold:
            return False
        if policy.is_category_local_only(local_category, local_subcategory):
            return False
        return True
