"""Privacy gate enforcing opt-in, sensitivity, local-only categories, and excerpt redaction."""

from __future__ import annotations


class CloudGate:
    """Determines whether a document excerpt may be sent to Groq."""
