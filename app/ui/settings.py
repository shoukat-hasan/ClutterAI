"""Sculptural Settings screen with visual Theme Preview Cards, Privacy card, and Advanced OCR."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.config import get_app_data_dir
from app.services.settings_service import SettingsService
from app.ui.theme import (
    DAYLIGHT_TOKENS,
    NIGHT_DESK_TOKENS,
    apply_theme,
    get_active_tokens,
)
from app.ui.widgets.icons import make_check_pixmap, make_shield_pixmap

TESSERACT_INSTALL_URL = "https://github.com/UB-Mannheim/tesseract/wiki"

_ABOUT_COMPONENTS: tuple[tuple[str, str, str], ...] = (
    ("PySide6-Essentials / shiboken6", "6.12.1", "LGPL-3.0-only (dynamic DLLs)"),
    ("pypdf", "7.4.2", "BSD-3-Clause"),
    ("pypdfium2 (+ PDFium)", "5.15.2", "BSD-3-Clause / Apache-2.0"),
    ("python-docx", "1.2.0", "MIT"),
    ("openpyxl", "3.1.5", "MIT"),
    ("python-pptx", "1.0.2", "MIT"),
    ("Pillow", "13.0.0", "MIT-CMU"),
    ("SQLAlchemy", "2.1.10", "MIT"),
    ("alembic", "1.20.1", "MIT"),
    ("pydantic / pydantic-settings", "2.14.4 / 2.16.4", "MIT"),
    ("loguru", "0.8.0", "MIT"),
    ("keyring", "25.7.0", "MIT"),
    ("httpx", "0.29.0", "BSD-3-Clause"),
    ("python-dotenv", "1.2.4", "BSD-3-Clause"),
    ("pytesseract", "0.3.13", "Apache-2.0"),
    ("Bricolage Grotesque", "bundled", "SIL OFL 1.1"),
    ("Hanken Grotesk", "bundled", "SIL OFL 1.1"),
    ("JetBrains Mono", "bundled", "SIL OFL 1.1"),
)

_THEME_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("system", "Follow Windows", "Matches your system appearance"),
    ("daylight", "Daylight", "Cool linen-stone and deep spruce"),
    ("night_desk", "Night desk", "Carbon-pine and burnished jade"),
)


class _ThemePreviewArt(QWidget):
    """Miniature QPainter desktop mockup representing a theme option."""

    def __init__(self, mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = mode
        self.setFixedHeight(78)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def _draw_half(self, p: QPainter, rect: QRectF, tokens: dict[str, str]) -> None:
        p.save()
        p.setClipRect(rect)
        p.setBrush(QColor(tokens["bg"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, 7.0, 7.0)

        # Mini title bar
        bar = QRectF(rect.left(), rect.top(), rect.width(), 16.0)
        p.setBrush(QColor(tokens["surface"]))
        p.drawRect(bar)
        p.setPen(QPen(QColor(tokens["line"]), 1.0))
        p.drawLine(bar.bottomLeft(), bar.bottomRight())

        # Mini dots / brand mark
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(tokens["primary"]))
        p.drawRoundedRect(QRectF(rect.left() + 8, rect.top() + 5, 16, 6), 2.5, 2.5)

        # Mini surface card
        card = QRectF(rect.left() + 10, rect.top() + 24, max(20.0, rect.width() - 20), 42.0)
        p.setBrush(QColor(tokens["surface-raised"]))
        p.setPen(QPen(QColor(tokens["line"]), 1.0))
        p.drawRoundedRect(card, 6.0, 6.0)

        # Mini text bars + marker dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(tokens["ink"]))
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 10, card.width() * 0.48, 4.5), 2.0, 2.0)
        p.setBrush(QColor(tokens["ink-soft"]))
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 20, card.width() * 0.72, 3.5), 1.8, 1.8)
        p.setBrush(QColor(tokens["primary"]))
        p.drawRoundedRect(QRectF(card.left() + 8, card.top() + 29, 28.0, 6.5), 3.0, 3.0)
        p.setBrush(QColor(tokens["marker"]))
        p.drawEllipse(QPointF(card.right() - 12, card.top() + 12), 3.2, 3.2)
        p.restore()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        if self._mode == "daylight":
            self._draw_half(p, rect, DAYLIGHT_TOKENS)
        elif self._mode == "night_desk":
            self._draw_half(p, rect, NIGHT_DESK_TOKENS)
        else:
            half_w = rect.width() / 2.0
            self._draw_half(p, QRectF(rect.left(), rect.top(), half_w, rect.height()), DAYLIGHT_TOKENS)
            self._draw_half(p, QRectF(rect.left() + half_w, rect.top(), half_w, rect.height()), NIGHT_DESK_TOKENS)
            p.setPen(QPen(QColor(get_active_tokens()["line"]), 1.2))
            p.drawLine(QPointF(rect.left() + half_w, rect.top()), QPointF(rect.left() + half_w, rect.bottom()))

        p.setPen(QPen(QColor(get_active_tokens()["line"]), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 7.0, 7.0)


class _ThemeCard(QFrame):
    """Clickable Theme selection card with miniature preview and active check pill."""

    clicked = Signal(str)

    def __init__(self, value: str, title: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.value = value
        self._selected = False
        self.setObjectName("ThemeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{title} theme")

        col = QVBoxLayout(self)
        col.setContentsMargins(12, 12, 12, 12)
        col.setSpacing(8)

        self._preview = _ThemePreviewArt(value, self)
        col.addWidget(self._preview)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        title_lbl = QLabel(title, self)
        title_lbl.setStyleSheet("font-weight: 600; font-size: 14px;")
        self._check_lbl = QLabel(self)
        self._check_lbl.setFixedSize(16, 16)
        self._check_lbl.hide()
        top_row.addWidget(title_lbl, 1)
        top_row.addWidget(self._check_lbl)
        col.addLayout(top_row)

        sub_lbl = QLabel(subtitle, self)
        sub_lbl.setObjectName("SoftText")
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet("font-size: 12px;")
        col.addWidget(sub_lbl)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        tokens = get_active_tokens()
        self._check_lbl.setPixmap(make_check_pixmap(tokens["primary"], 15))
        self._check_lbl.setVisible(selected)
        self._preview.update()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.value)
            event.accept()
            return
        super().mousePressEvent(event)


class SettingsScreen(QWidget):
    """Application settings screen with visual Theme cards, Privacy info, and Advanced OCR."""

    theme_changed = Signal(str)

    def __init__(
        self,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_service = settings_service
        self._theme_cards: dict[str, _ThemeCard] = {}

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root_layout.addWidget(scroll)

        host = QWidget(scroll)
        outer = QVBoxLayout(host)
        outer.setContentsMargins(28, 28, 28, 24)
        outer.setSpacing(18)

        # Max-width editorial column so controls stay balanced on wide monitors
        column = QWidget(host)
        column.setMaximumWidth(860)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("Settings", column)
        title.setObjectName("ScreenTitle")
        subtitle = QLabel("Tune appearance, privacy defaults, and local diagnostics.", column)
        subtitle.setObjectName("SoftText")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        layout.addLayout(hdr)

        # 1. Appearance card with visual theme preview cards
        appearance_panel = QFrame(column)
        appearance_panel.setObjectName("SurfacePanel")
        ap_layout = QVBoxLayout(appearance_panel)
        ap_layout.setContentsMargins(20, 18, 20, 20)
        ap_layout.setSpacing(14)

        ap_title = QLabel("Appearance", appearance_panel)
        ap_title.setStyleSheet("font-weight: 600; font-size: 16px;")
        ap_layout.addWidget(ap_title)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        current_theme = settings_service.get_settings().theme
        for value, label, desc in _THEME_OPTIONS:
            card = _ThemeCard(value, label, desc, appearance_panel)
            card.clicked.connect(self._apply_theme_choice)
            self._theme_cards[value] = card
            cards_row.addWidget(card, 1)
        ap_layout.addLayout(cards_row)
        layout.addWidget(appearance_panel)

        # 2. Privacy & local storage card
        privacy_panel = QFrame(column)
        privacy_panel.setObjectName("SurfacePanel")
        pr_layout = QVBoxLayout(privacy_panel)
        pr_layout.setContentsMargins(20, 18, 20, 18)
        pr_layout.setSpacing(12)

        pr_top = QHBoxLayout()
        pr_top.setSpacing(8)
        self._shield_icon = QLabel(privacy_panel)
        self._shield_icon.setFixedSize(16, 16)
        pr_title = QLabel("Privacy and local data", privacy_panel)
        pr_title.setStyleSheet("font-weight: 600; font-size: 16px;")
        self._cloud_pill = QLabel("Cloud: off", privacy_panel)
        self._cloud_pill.setObjectName("StatusPillOk")
        pr_top.addWidget(self._shield_icon)
        pr_top.addWidget(pr_title)
        pr_top.addStretch(1)
        pr_top.addWidget(self._cloud_pill)
        pr_layout.addLayout(pr_top)

        pr_desc = QLabel(
            "Documents are read, classified, planned, and moved strictly on this PC. "
            "No file contents or names leave your device.",
            privacy_panel,
        )
        pr_desc.setObjectName("SoftText")
        pr_desc.setWordWrap(True)
        pr_layout.addWidget(pr_desc)

        data_row = QHBoxLayout()
        data_row.setSpacing(10)
        data_lbl = QLabel("App data", privacy_panel)
        data_lbl.setObjectName("SectionEyebrow")
        data_path_pill = QLabel(str(get_app_data_dir()), privacy_panel)
        data_path_pill.setObjectName("PathPill")
        data_row.addWidget(data_lbl)
        data_row.addWidget(data_path_pill)
        data_row.addStretch(1)
        pr_layout.addLayout(data_row)
        layout.addWidget(privacy_panel)

        # 3. Collapsible Advanced section (hides OCR internals from everyday users)
        self._advanced_toggle = QPushButton("▸ Advanced", column)
        self._advanced_toggle.setObjectName("AdvancedToggle")
        self._advanced_toggle.setAccessibleName("Toggle advanced settings")
        self._advanced_toggle.setCheckable(True)
        self._advanced_toggle.setChecked(False)
        self._advanced_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._advanced_toggle.toggled.connect(self._on_advanced_toggled)
        layout.addWidget(self._advanced_toggle)

        self._ocr_panel = QFrame(column)
        self._ocr_panel.setObjectName("SurfacePanel")
        ocr_form = QFormLayout(self._ocr_panel)
        ocr_form.setContentsMargins(20, 18, 20, 18)
        ocr_form.setSpacing(12)

        ocr_top = QHBoxLayout()
        ocr_heading = QLabel("OCR (Tesseract)", self._ocr_panel)
        ocr_heading.setStyleSheet("font-weight: 600; font-size: 15px;")
        self._ocr_status_label = QLabel("", self._ocr_panel)
        self._ocr_status_label.setObjectName("StatusPillOk")
        self._ocr_status_label.setAccessibleName("Tesseract OCR status")
        ocr_top.addWidget(ocr_heading)
        ocr_top.addStretch(1)
        ocr_top.addWidget(self._ocr_status_label)
        ocr_form.addRow(ocr_top)

        ocr_note = QLabel(
            "Optional. Scanned PDFs and photos of documents need Tesseract OCR to read their text. "
            "Everything else (normal PDFs, Word, Excel, PowerPoint, text, and CSV) works without it.",
            self._ocr_panel,
        )
        ocr_note.setObjectName("SoftText")
        ocr_note.setWordWrap(True)
        ocr_form.addRow(ocr_note)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self._tesseract_path_edit = QLineEdit(self._ocr_panel)
        self._tesseract_path_edit.setReadOnly(True)
        self._tesseract_path_edit.setPlaceholderText("Auto-detect from PATH or Program Files")
        self._tesseract_path_edit.setAccessibleName("Tesseract executable path")

        browse_btn = QPushButton("Browse…", self._ocr_panel)
        browse_btn.setObjectName("SecondaryButton")
        browse_btn.setAccessibleName("Browse for tesseract.exe")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_tesseract)

        clear_btn = QPushButton("Auto-detect", self._ocr_panel)
        clear_btn.setObjectName("TertiaryButton")
        clear_btn.setAccessibleName("Reset Tesseract path to auto-detect")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_tesseract_path)

        install_btn = QPushButton("How to install", self._ocr_panel)
        install_btn.setObjectName("TertiaryButton")
        install_btn.setAccessibleName("Open Tesseract installation guide in browser")
        install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        install_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(TESSERACT_INSTALL_URL))
        )

        path_row.addWidget(self._tesseract_path_edit, 1)
        path_row.addWidget(browse_btn)
        path_row.addWidget(clear_btn)
        path_row.addWidget(install_btn)
        ocr_form.addRow("Executable", path_row)

        self._ocr_error_label = QLabel("", self._ocr_panel)
        self._ocr_error_label.setObjectName("SoftText")
        self._ocr_error_label.hide()
        ocr_form.addRow("", self._ocr_error_label)

        self._ocr_panel.hide()
        layout.addWidget(self._ocr_panel)

        # 4. About card (version, privacy status, and third-party licences)
        about_panel = QFrame(column)
        about_panel.setObjectName("SurfacePanel")
        ab_layout = QVBoxLayout(about_panel)
        ab_layout.setContentsMargins(20, 18, 20, 18)
        ab_layout.setSpacing(10)

        ab_top = QHBoxLayout()
        ab_title = QLabel("About ClutterAI", about_panel)
        ab_title.setStyleSheet("font-weight: 600; font-size: 16px;")
        ver_pill = QLabel(f"v{__version__}", about_panel)
        ver_pill.setObjectName("FactPill")
        ver_pill.setFixedHeight(26)
        ab_top.addWidget(ab_title)
        ab_top.addStretch(1)
        ab_top.addWidget(ver_pill)
        ab_layout.addLayout(ab_top)

        ab_desc = QLabel(
            "Local-first Windows desktop document organizer. "
            "Cloud AI checking (Groq) is planned, off, and not available in this version.",
            about_panel,
        )
        ab_desc.setObjectName("SoftText")
        ab_desc.setWordWrap(True)
        ab_layout.addWidget(ab_desc)

        lic_eyebrow = QLabel("Open-source components and fonts", about_panel)
        lic_eyebrow.setObjectName("SectionEyebrow")
        ab_layout.addWidget(lic_eyebrow)

        lic_lines = "\n".join(
            f"{name} ({ver})  -  {lic}" for name, ver, lic in _ABOUT_COMPONENTS
        )
        lic_label = QLabel(lic_lines, about_panel)
        lic_label.setObjectName("SoftText")
        lic_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lic_label.setStyleSheet("font-size: 12px;")
        ab_layout.addWidget(lic_label)

        layout.addWidget(about_panel)

        outer.addWidget(column)
        outer.addStretch(1)
        scroll.setWidget(host)

        self._sync_theme_cards(current_theme)
        self.refresh_ocr_status()

    def _sync_theme_cards(self, selected_value: str) -> None:
        tokens = get_active_tokens()
        self._shield_icon.setPixmap(make_shield_pixmap(tokens["ok"], 16))
        for val, card in self._theme_cards.items():
            card.set_selected(val == selected_value)

    def _on_advanced_toggled(self, expanded: bool) -> None:
        self._advanced_toggle.setText("▾ Advanced" if expanded else "▸ Advanced")
        self._ocr_panel.setVisible(expanded)

    def refresh_ocr_status(self) -> None:
        """Reload OCR detection status and cloud indicator via SettingsService."""
        settings = self._settings_service.get_settings()
        self._cloud_pill.setText("Cloud: on" if settings.cloud_enabled else "Cloud: off")
        status = self._settings_service.get_ocr_status()
        self._tesseract_path_edit.setText(settings.tesseract_path or status.path or "")

        if status.found:
            details: list[str] = []
            if status.version:
                details.append(status.version)
            if "eng" in status.languages:
                details.append("eng")
            suffix = f" ({', '.join(details)})" if details else ""
            self._ocr_status_label.setObjectName("StatusPillOk")
            self._ocr_status_label.setText(f"Found{suffix}")
        else:
            self._ocr_status_label.setObjectName("StatusPillMuted")
            self._ocr_status_label.setText("Not found")
        self._ocr_status_label.style().unpolish(self._ocr_status_label)
        self._ocr_status_label.style().polish(self._ocr_status_label)

    def _browse_tesseract(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select tesseract.exe",
            "",
            "Executable (*.exe);;All files (*)",
        )
        if not selected:
            return
        try:
            self._settings_service.set_tesseract_path(selected)
        except ValueError as exc:
            self._ocr_error_label.setText(str(exc))
            self._ocr_error_label.show()
            return
        self._ocr_error_label.hide()
        self.refresh_ocr_status()

    def _clear_tesseract_path(self) -> None:
        self._settings_service.set_tesseract_path(None)
        self._ocr_error_label.hide()
        self.refresh_ocr_status()

    def _apply_theme_choice(self, theme_value: str) -> None:
        self._settings_service.set_theme(theme_value)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, theme_value)
        self._sync_theme_cards(theme_value)
        self.theme_changed.emit(theme_value)
