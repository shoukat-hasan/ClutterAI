"""Local regex/keyword detector for sensitive documents (never logs or returns matched values)."""

from __future__ import annotations

from dataclasses import dataclass
import re

_CONTEXT_WINDOW = 40

_DASHED_CNIC_RE = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_UNDASHED_13_RE = re.compile(r"(?<!\d)\d{13}(?!\d)")
_CNIC_CONTEXT_RE = re.compile(r"\b(?:cnic|nic|identity)\b", re.IGNORECASE)

_PK_IBAN_RE = re.compile(r"\bPK\s?\d{2}\s?[A-Z]{4}(?:\s?\d){16}\b", re.IGNORECASE)

_ACCOUNT_CARD_RUN_RE = re.compile(r"(?<!\d)\d{10,20}(?!\d)")
_ACCOUNT_CONTEXT_RE = re.compile(r"\b(?:account|a/c|card)\b", re.IGNORECASE)

_PASSPORT_RE = re.compile(r"\bpassport(?:\s+(?:no|number|#))?\b", re.IGNORECASE)


@dataclass(frozen=True)
class SensitiveFlags:
    """Summary of detected sensitive pattern types without exposing matched text."""

    types: tuple[str, ...]
    count: int


class SensitiveDetector:
    """Detects CNIC, Pakistani IBAN, contextual account/card runs, and passport keywords."""

    @staticmethod
    def _has_context_near(text: str, start: int, end: int, pattern: re.Pattern[str]) -> bool:
        lo = max(0, start - _CONTEXT_WINDOW)
        hi = min(len(text), end + _CONTEXT_WINDOW)
        return bool(pattern.search(text[lo:hi]))

    def scan(self, text: str) -> SensitiveFlags:
        """Scan `text` locally and return only aggregate types and match count."""
        if not text:
            return SensitiveFlags(types=(), count=0)

        found_types: list[str] = []
        total_count = 0

        # 1. Dashed CNIC (always flagged)
        dashed_spans: list[tuple[int, int]] = []
        for match in _DASHED_CNIC_RE.finditer(text):
            dashed_spans.append(match.span())
        cnic_hits = len(dashed_spans)

        # 2. Undashed 13 digits (only when cnic|nic|identity is within 40 chars)
        undashed_cnic_spans: list[tuple[int, int]] = []
        for match in _UNDASHED_13_RE.finditer(text):
            if self._has_context_near(text, match.start(), match.end(), _CNIC_CONTEXT_RE):
                undashed_cnic_spans.append(match.span())
                cnic_hits += 1

        if cnic_hits > 0:
            found_types.append("cnic")
            total_count += cnic_hits

        # 3. Pakistani IBAN (spaces allowed)
        iban_hits = sum(1 for _ in _PK_IBAN_RE.finditer(text))
        if iban_hits > 0:
            found_types.append("iban")
            total_count += iban_hits

        # 4. 10-20 digit runs near account|a/c|card (avoid double-counting undashed CNICs)
        account_hits = 0
        for match in _ACCOUNT_CARD_RUN_RE.finditer(text):
            span = match.span()
            if span in undashed_cnic_spans:
                continue
            if self._has_context_near(text, match.start(), match.end(), _ACCOUNT_CONTEXT_RE):
                account_hits += 1
        if account_hits > 0:
            found_types.append("account_or_card")
            total_count += account_hits

        # 5. Passport keywords
        passport_hits = sum(1 for _ in _PASSPORT_RE.finditer(text))
        if passport_hits > 0:
            found_types.append("passport")
            total_count += passport_hits

        return SensitiveFlags(types=tuple(found_types), count=total_count)
