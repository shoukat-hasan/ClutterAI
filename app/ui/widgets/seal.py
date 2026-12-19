"""Circular 72px press-and-hold Seal approval widget (1200ms hold, Space key + fallback)."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget


class SealWidget(QWidget):
    """Press-and-hold approval control for committing an organization plan."""
