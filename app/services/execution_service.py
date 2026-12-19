"""Approved plan execution use-case service (delegates file moves to safety layer)."""

from __future__ import annotations


class ExecutionService:
    """Executes only approved plans via OperationExecutor and journals every change."""
