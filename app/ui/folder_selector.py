"""Drag-and-drop folder selector target widget with Browse button (no filesystem writes)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QLabel, QPushButton, QVBoxLayout, QWidget


class FolderSelector(QFrame):
    """Hero folder drop zone and Browse dialog trigger."""

    folder_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(200)
        self.setAccessibleName("Folder drop zone")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 32, 24, 32)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._prompt_label = QLabel("Drop a folder here", self)
        self._prompt_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._or_label = QLabel("or", self)
        self._or_label.setObjectName("SoftText")
        self._or_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._browse_btn = QPushButton("Browse…", self)
        self._browse_btn.setObjectName("PrimaryButton")
        self._browse_btn.setAccessibleName("Browse for folder")
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._open_dialog)

        self._error_label = QLabel("", self)
        self._error_label.setObjectName("SoftText")
        self._error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_label.hide()

        layout.addWidget(self._prompt_label)
        layout.addWidget(self._or_label)
        layout.addWidget(self._browse_btn, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._error_label)

    def _set_drag_active(self, active: bool) -> None:
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def _extract_folder_from_drop(self, event: QDropEvent) -> str | None:
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        for url in mime.urls():
            if url.isLocalFile():
                candidate = Path(url.toLocalFile())
                if candidate.is_dir():
                    return str(candidate)
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).is_dir():
                    self._set_drag_active(True)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_active(False)
        folder = self._extract_folder_from_drop(event)
        if folder is not None:
            self._error_label.hide()
            self.folder_selected.emit(folder)
            event.acceptProposedAction()
        else:
            self._error_label.setText("Drop a folder, not an individual file.")
            self._error_label.show()
            event.ignore()

    def _open_dialog(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select folder to scan",
            str(Path.home()),
        )
        if chosen:
            self._error_label.hide()
            self.folder_selected.emit(chosen)
