"""Journaled plan execution engine (pre-writes operation_items before moving files)."""

from __future__ import annotations


class OperationExecutor:
    """Executes approved organization plans with per-item journaling and cancellation support."""
