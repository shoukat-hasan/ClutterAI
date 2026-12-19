"""Calm single-purpose file execution progress screen with Pause/Stop and summary."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget


class ExecutionProgressScreen(QWidget):
    """Displays live file move progress, failures, and Undo all action."""
