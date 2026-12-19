"""Home dashboard screen (asymmetric 60/40 layout matching Design.md 6.1)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services.scan_service import ScanService, ScanSessionSummary
from app.services.settings_service import SettingsService
from app.ui.folder_selector import FolderSelector


class DashboardScreen(QWidget):
    """Home screen for selecting a folder to scan or reopening a recent session."""

    folder_chosen = Signal(str)
    recent_session_chosen = Signal(int)
    open_settings_requested = Signal()

    def __init__(
        self,
        scan_service: ScanService,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._scan_service = scan_service
        self._settings_service = settings_service

        outer = QHBoxLayout(self)
        outer.setContentsMargins(24, 32, 24, 24)
        outer.setSpacing(32)

        # Left column (60%): Title + hero drop zone + privacy copy
        left_col = QVBoxLayout()
        left_col.setSpacing(16)

        title = QLabel("Pick a folder to tidy.", self)
        title.setObjectName("ScreenTitle")
        left_col.addWidget(title)

        self._selector = FolderSelector(self)
        self._selector.folder_selected.connect(self.folder_chosen.emit)
        left_col.addWidget(self._selector)

        reassurance = QLabel(
            "ClutterAI reads your files first and changes nothing until you approve.",
            self,
        )
        reassurance.setObjectName("SoftText")
        reassurance.setWordWrap(True)
        left_col.addWidget(reassurance)

        cloud_row = QHBoxLayout()
        cloud_row.setContentsMargins(0, 8, 0, 0)
        cloud_row.setSpacing(8)
        self._cloud_note = QLabel("Cloud checking is off.", self)
        self._cloud_note.setObjectName("SoftText")
        settings_link = QPushButton("Change in Settings", self)
        settings_link.setObjectName("TertiaryButton")
        settings_link.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_link.clicked.connect(self.open_settings_requested.emit)
        cloud_row.addWidget(self._cloud_note)
        cloud_row.addWidget(settings_link)
        cloud_row.addStretch(1)
        left_col.addLayout(cloud_row)
        left_col.addStretch(1)

        # Right column (40%): Last session + Recent folders
        right_panel = QFrame(self)
        right_panel.setObjectName("SurfacePanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(20, 20, 20, 20)
        right_layout.setSpacing(12)

        last_header = QLabel("Last session", right_panel)
        last_header.setStyleSheet("font-weight: 600; font-size: 16px;")
        right_layout.addWidget(last_header)

        self._last_session_label = QLabel(
            "Pick a folder to start. Nothing changes until you approve.",
            right_panel,
        )
        self._last_session_label.setObjectName("SoftText")
        self._last_session_label.setWordWrap(True)
        right_layout.addWidget(self._last_session_label)

        recent_header = QLabel("Recent folders", right_panel)
        recent_header.setStyleSheet("font-weight: 600; font-size: 16px; padding-top: 12px;")
        right_layout.addWidget(recent_header)

        self._recent_container = QVBoxLayout()
        self._recent_container.setContentsMargins(0, 0, 0, 0)
        self._recent_container.setSpacing(4)
        right_layout.addLayout(self._recent_container)
        right_layout.addStretch(1)

        outer.addLayout(left_col, 6)
        outer.addWidget(right_panel, 4)

    def refresh_sessions(self) -> None:
        """Reload recent scan sessions from ScanService and update the right panel."""
        settings = self._settings_service.get_settings()
        self._cloud_note.setText(
            "Cloud checking is on." if settings.cloud_enabled else "Cloud checking is off."
        )

        while self._recent_container.count():
            item = self._recent_container.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        sessions: list[ScanSessionSummary] = self._scan_service.get_recent_sessions(limit=5)
        if not sessions:
            self._last_session_label.setText(
                "Pick a folder to start. Nothing changes until you approve."
            )
            empty_recent = QLabel("No recent folders yet.", self)
            empty_recent.setObjectName("SoftText")
            self._recent_container.addWidget(empty_recent)
            return

        latest = sessions[0]
        folder_name = Path(latest.root_path).name or latest.root_path
        date_str = latest.started_at.strftime("%d %b %Y")
        self._last_session_label.setText(
            f"{folder_name}, {date_str}\n{latest.total_files:,} supported files ({latest.status})"
        )

        for sess in sessions:
            btn = QPushButton(f"{Path(sess.root_path).name or sess.root_path} — {sess.total_files:,} files", self)
            btn.setObjectName("TertiaryButton")
            btn.setToolTip(sess.root_path)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, sid=sess.id: self.recent_session_chosen.emit(sid))
            self._recent_container.addWidget(btn)
