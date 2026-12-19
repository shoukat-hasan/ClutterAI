"""Reverse-order operation undo manager supporting full and partial restoration."""

from __future__ import annotations


class UndoManager:
    """Restores moved files safely using `name (restored).ext` on collision."""
