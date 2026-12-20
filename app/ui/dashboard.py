"""Home dashboard screen (sculptural asymmetric 60/40 layout matching approved concept)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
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
from app.ui.theme import get_active_tokens
from app.ui.widgets.icons import (
    make_check_pixmap,
    make_folder_icon,
    make_rewind_pixmap,
    make_shield_pixmap,
)

_FOLDER_ACCENTS = ("#3EC4AC", "#D98A1F", "#C2477F", "#2E8FD0", "#4F7A28")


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
        outer.setContentsMargins(28, 32, 28, 24)
        outer.setSpacing(28)

        # Left column (60%): Title + hero drop zone + trust pills + privacy note
        left_col = QVBoxLayout()
        left_col.setSpacing(14)

        title = QLabel("Pick a folder to tidy.", self)
        title.setObjectName("ScreenTitle")
        left_col.addWidget(title)

        reassurance = QLabel(
            "ClutterAI reads your files first and changes nothing until you approve.",
            self,
        )
        reassurance.setObjectName("SoftText")
        reassurance.setWordWrap(True)
        left_col.addWidget(reassurance)

        self._selector = FolderSelector(self)
        self._selector.folder_selected.connect(self.folder_chosen.emit)
        left_col.addWidget(self._selector)

        self._trust_row = QHBoxLayout()
        self._trust_row.setContentsMargins(0, 4, 0, 0)
        self._trust_row.setSpacing(10)
        self._trust_icons: list[tuple[QLabel, str]] = []
        self._build_trust_pills()
        self._trust_row.addStretch(1)
        left_col.addLayout(self._trust_row)

        cloud_row = QHBoxLayout()
        cloud_row.setContentsMargins(0, 6, 0, 0)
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

        # Right column (40%): Elevated Last session card + Recent folders list
        right_panel = QFrame(self)
        right_panel.setObjectName("SurfacePanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(20, 20, 20, 20)
        right_layout.setSpacing(12)

        last_header = QLabel("Last session", right_panel)
        last_header.setStyleSheet("font-weight: 600; font-size: 16px; padding: 0px; margin: 0px;")
        last_header.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(last_header)

        self._last_card = QFrame(right_panel)
        self._last_card.setObjectName("ElevatedCard")
        card_layout = QVBoxLayout(self._last_card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(6)

        card_top = QHBoxLayout()
        card_top.setSpacing(8)
        self._last_folder_label = QLabel("", self._last_card)
        self._last_folder_label.setStyleSheet("font-weight: 600; font-size: 14px;")
        self._last_status_pill = QLabel("", self._last_card)
        self._last_status_pill.setObjectName("StatusPillOk")
        self._last_status_pill.hide()
        card_top.addWidget(self._last_folder_label, 1)
        card_top.addWidget(self._last_status_pill)
        card_layout.addLayout(card_top)

        self._last_session_label = QLabel(
            "Pick a folder to start. Nothing changes until you approve.",
            self._last_card,
        )
        self._last_session_label.setObjectName("SoftText")
        self._last_session_label.setWordWrap(True)
        card_layout.addWidget(self._last_session_label)
        right_layout.addWidget(self._last_card)

        right_layout.addSpacing(8)
        recent_header = QLabel("Recent folders", right_panel)
        recent_header.setStyleSheet("font-weight: 600; font-size: 16px; padding: 0px; margin: 0px;")
        recent_header.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(recent_header)

        self._recent_container = QVBoxLayout()
        self._recent_container.setContentsMargins(0, 0, 0, 0)
        self._recent_container.setSpacing(8)
        right_layout.addLayout(self._recent_container)
        right_layout.addStretch(1)

        outer.addLayout(left_col, 6)
        outer.addWidget(right_panel, 4)

    def _build_trust_pills(self) -> None:
        specs = (
            ("shield", "100% on-device"),
            ("check", "Zero overwrites"),
            ("rewind", "Fully reversible"),
        )
        for kind, text in specs:
            pill = QFrame(self)
            pill.setObjectName("TrustPill")
            row = QHBoxLayout(pill)
            row.setContentsMargins(10, 5, 12, 5)
            row.setSpacing(6)
            icon_lbl = QLabel(pill)
            icon_lbl.setFixedSize(14, 14)
            text_lbl = QLabel(text, pill)
            text_lbl.setStyleSheet("font-size: 12px; font-weight: 500;")
            row.addWidget(icon_lbl)
            row.addWidget(text_lbl)
            self._trust_icons.append((icon_lbl, kind))
            self._trust_row.addWidget(pill)
        self._refresh_trust_icons()

    def _refresh_trust_icons(self) -> None:
        tokens = get_active_tokens()
        for icon_lbl, kind in self._trust_icons:
            if kind == "shield":
                icon_lbl.setPixmap(make_shield_pixmap(tokens["ok"], 14))
            elif kind == "check":
                icon_lbl.setPixmap(make_check_pixmap(tokens["ok"], 14))
            else:
                icon_lbl.setPixmap(make_rewind_pixmap(tokens["primary"], 14))

    def refresh_sessions(self) -> None:
        """Reload recent scan sessions from ScanService and update the right panel."""
        self._refresh_trust_icons()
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
            self._last_folder_label.setText("No scans yet")
            self._last_status_pill.hide()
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
        self._last_folder_label.setText(folder_name)
        self._last_status_pill.setText(latest.status.capitalize())
        self._last_status_pill.show()
        self._last_session_label.setText(
            f"{folder_name}, {date_str}\n{latest.total_files:,} supported files ({latest.status})"
        )

        for idx, sess in enumerate(sessions):
            name = Path(sess.root_path).name or sess.root_path
            btn = QPushButton(f"{name}, {sess.total_files:,} files", self)
            btn.setObjectName("RecentFolderRow")
            btn.setIcon(make_folder_icon(_FOLDER_ACCENTS[idx % len(_FOLDER_ACCENTS)], 16))
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip(sess.root_path)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _checked=False, sid=sess.id: self.recent_session_chosen.emit(sid)
            )
            self._recent_container.addWidget(btn)
