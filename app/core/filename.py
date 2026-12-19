"""Windows-safe filename sanitization and reserved-name checks."""

from __future__ import annotations

import re
from pathlib import Path

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_WHITESPACE_RE = re.compile(r"\s+")


def sanitize_filename(name: str, max_length: int = 255) -> str:
    """Sanitize a filename per Windows rules, blocking reserved names and keeping lowercase ext."""
    raw = (name or "").strip()
    # Keep only the final component if slashes were supplied
    raw = raw.replace("\\", "/").split("/")[-1]

    p = Path(raw)
    ext = _INVALID_CHARS_RE.sub("", p.suffix).lower().rstrip(". ")
    stem = raw[: len(raw) - len(p.suffix)] if p.suffix else raw

    stem = _INVALID_CHARS_RE.sub("_", stem)
    stem = _WHITESPACE_RE.sub(" ", stem).strip(" .")
    if not stem:
        stem = "document"

    if stem.upper() in WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"

    max_stem_len = max(1, max_length - len(ext))
    if len(stem) > max_stem_len:
        stem = stem[:max_stem_len].rstrip(" .") or "document"

    if stem.upper() in WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"[:max_stem_len]

    return f"{stem}{ext}"
