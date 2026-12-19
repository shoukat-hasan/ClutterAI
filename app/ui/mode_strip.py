"""Persistent bottom 32px mode strip showing read-only, writing, or done status."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

ModeState = Literal["read_only", "writing", "done"]


class ModeStrip(QWidget):
    """32px status strip distinguishing read-only stages from file-moving execution."""

    undo_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ModeStrip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(32)
        self.setAccessibleName("Application mode status strip")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)
        layout.setSpacing(16)

        self._status_label = QLabel(self)
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._status_label.setAccessibleName("Current mode status")
        layout.addWidget(self._status_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._undo_btn = QPushButton("Undo", self)
        self._undo_btn.setObjectName("TertiaryButton")
        self._undo_btn.setAccessibleName("Undo last operation")
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.clicked.connect(self.undo_requested.emit)
        self._undo_btn.hide()
        layout.addWidget(self._undo_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch(1)

        self._cloud_label = QLabel(self)
        self._cloud_label.setObjectName("SoftText")
        self._cloud_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self._cloud_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._count_label = QLabel(self)
        self._count_label.setObjectName("SoftText")
        self._count_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self._count_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self._mode: ModeState = "read_only"
        self.set_state("read_only", cloud_enabled=False, file_count=None)

    def set_state(
        self,
        mode: ModeState,
        message: str | None = None,
        *,
        cloud_enabled: bool = False,
        file_count: int | None = None,
        undo_available: bool = False,
    ) -> None:
        """Update strip visual state, copy, cloud indicator, file counter, and optional Undo button."""
        self._mode = mode
        self.setProperty("mode", mode)

        if mode == "read_only":
            self._status_label.setObjectName("")
            self._status_label.setText(message or "Read-only. No files have been changed.")
            self._undo_btn.hide()
        elif mode == "writing":
            self._status_label.setObjectName("")
            self._status_label.setText(message or "Moving files. Don't close ClutterAI.")
            self._undo_btn.hide()
        else:
            self._status_label.setObjectName("ModeDoneText")
            self._status_label.setText(message or "Done.")
            self._undo_btn.setVisible(bool(undo_available))

        self._cloud_label.setText(
            "Cloud: on, sensitive files excluded" if cloud_enabled else "Cloud: off"
        )
        self._count_label.setText(f"{file_count:,} files" if file_count is not None else "")

        self.style().unpolish(self)
        self.style().polish(self)
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)

    @property
    def mode(self) -> ModeState:
        return self._mode

    @property
    def status_text(self) -> str:
        return self._status_label.text()

    @property
    def undo_button(self) -> QPushButton:
        return self._undo_btn
