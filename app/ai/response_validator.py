"""Validates AI responses against controlled categories and filename safety rules."""

from __future__ import annotations


class ResponseValidator:
    """Ensures AI output is treated purely as untrusted data, never a path or command."""
