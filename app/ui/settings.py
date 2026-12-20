"""Sculptural Settings screen with visual Theme Preview Cards, Privacy card, and Advanced OCR."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.config import DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES, get_app_data_dir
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


class _ConsentDialog(QDialog):
    """Plain-language opt-in consent dialog shown before enabling Groq checking."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Check uncertain documents with Groq?")
        self.setModal(True)
        self.setMinimumWidth(500)
        tokens = get_active_tokens()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        shield = QLabel(self)
        shield.setFixedSize(20, 20)
        shield.setPixmap(make_shield_pixmap(tokens["primary"], 20))
        heading = QLabel("Before turning on Groq checking", self)
        heading.setStyleSheet("font-weight: 600; font-size: 18px;")
        hdr.addWidget(shield)
        hdr.addWidget(heading, 1)
        layout.addLayout(hdr)

        sent_card = QFrame(self)
        sent_card.setObjectName("SurfacePanel")
        sc_layout = QVBoxLayout(sent_card)
        sc_layout.setContentsMargins(16, 12, 16, 12)
        sc_layout.setSpacing(4)
        sc_title = QLabel("What is sent", sent_card)
        sc_title.setObjectName("SectionEyebrow")
        sc_body = QLabel(
            "Only when a document is uncertain, ClutterAI sends a short excerpt of up to "
            "2,000 characters with CNIC, IBAN, emails, phone numbers, and long digit runs "
            "masked. The file itself is never uploaded.",
            sent_card,
        )
        sc_body.setObjectName("SoftText")
        sc_body.setWordWrap(True)
        sc_layout.addWidget(sc_title)
        sc_layout.addWidget(sc_body)
        layout.addWidget(sent_card)

        never_card = QFrame(self)
        never_card.setObjectName("SurfacePanel")
        nc_layout = QVBoxLayout(never_card)
        nc_layout.setContentsMargins(16, 12, 16, 12)
        nc_layout.setSpacing(4)
        nc_title = QLabel("What is never sent", never_card)
        nc_title.setObjectName("SectionEyebrow")
        nc_body = QLabel(
            "Sensitive categories (Bank Statements, Identity Documents, Tax Documents, "
            "Medical Reports, Prescriptions, Lab Reports) and any file ClutterAI detects "
            "as sensitive on this PC.",
            never_card,
        )
        nc_body.setObjectName("SoftText")
        nc_body.setWordWrap(True)
        nc_layout.addWidget(nc_title)
        nc_layout.addWidget(nc_body)
        layout.addWidget(never_card)

        off_note = QLabel("You can turn this off at any time in Settings.", self)
        off_note.setObjectName("SoftText")
        layout.addWidget(off_note)

        buttons = QDialogButtonBox(self)
        self._cancel_btn = buttons.addButton("Keep off", QDialogButtonBox.ButtonRole.RejectRole)
        self._cancel_btn.setObjectName("SecondaryButton")
        self._accept_btn = buttons.addButton("Turn on Groq", QDialogButtonBox.ButtonRole.AcceptRole)
        self._accept_btn.setObjectName("PrimaryButton")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class _CloudAuditDialog(QDialog):
    """Themed cloud_audit dialog (file name, time, character count) with zero document text."""

    def __init__(self, settings_service: SettingsService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("View what was sent")
        self.setMinimumSize(620, 400)
        self.resize(660, 430)
        tokens = get_active_tokens()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        rows = settings_service.list_cloud_audit()

        # Header row matching the rest of ClutterAI
        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        icon_lbl = QLabel(self)
        icon_lbl.setFixedSize(22, 22)
        icon_lbl.setPixmap(make_shield_pixmap(tokens["ok"], 22))
        hdr.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("What was sent", self)
        title_lbl.setStyleSheet("font-weight: 600; font-size: 20px;")
        subtitle_lbl = QLabel(
            "ClutterAI records only the file name, time, and masked excerpt length. "
            "No document text is stored.",
            self,
        )
        subtitle_lbl.setObjectName("SoftText")
        subtitle_lbl.setWordWrap(True)
        title_col.addWidget(title_lbl)
        title_col.addWidget(subtitle_lbl)
        hdr.addLayout(title_col, 1)

        count_text = "1 excerpt" if len(rows) == 1 else f"{len(rows):,} excerpts"
        count_pill = QLabel(count_text, self)
        count_pill.setObjectName("FactPill" if rows else "StatusPillMuted")
        count_pill.setFixedHeight(26)
        hdr.addWidget(count_pill, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(hdr)

        # Table card (always created so programmatic checks work)
        self._table = QTableWidget(len(rows), 3, self)
        self._table.setHorizontalHeaderLabels(["File name", "Time", "Characters"])
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(40)
        self._table.setShowGrid(False)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._table.setAccessibleName("Cloud audit log table")

        for idx, entry in enumerate(rows):
            name_item = QTableWidgetItem(entry.filename)
            time_item = QTableWidgetItem(entry.sent_at.strftime("%Y-%m-%d %H:%M"))
            chars_item = QTableWidgetItem(f"{entry.excerpt_chars:,}")
            chars_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(idx, 0, name_item)
            self._table.setItem(idx, 1, time_item)
            self._table.setItem(idx, 2, chars_item)

        if rows:
            layout.addWidget(self._table, 1)
        else:
            self._table.hide()
            empty_panel = QFrame(self)
            empty_panel.setObjectName("SurfacePanel")
            ep_layout = QVBoxLayout(empty_panel)
            ep_layout.setContentsMargins(28, 36, 28, 36)
            ep_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ep_layout.setSpacing(6)

            empty_icon = QLabel(empty_panel)
            empty_icon.setFixedSize(28, 28)
            empty_icon.setPixmap(make_check_pixmap(tokens["ok"], 26))
            empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

            empty_title = QLabel("Nothing has been sent yet.", empty_panel)
            empty_title.setStyleSheet("font-weight: 600; font-size: 16px;")
            empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

            empty_body = QLabel(
                "Only masked excerpts of uncertain, non-sensitive documents will appear here.",
                empty_panel,
            )
            empty_body.setObjectName("SoftText")
            empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_body.setWordWrap(True)

            ep_layout.addWidget(empty_icon, 0, Qt.AlignmentFlag.AlignCenter)
            ep_layout.addSpacing(4)
            ep_layout.addWidget(empty_title)
            ep_layout.addWidget(empty_body)
            layout.addWidget(empty_panel, 1)

        btn_row = QHBoxLayout()
        footer_note = QLabel("Sensitive files and file contents never leave this PC.", self)
        footer_note.setObjectName("SoftText")
        footer_note.setStyleSheet("font-size: 12px;")
        close_btn = QPushButton("Close", self)
        close_btn.setObjectName("SecondaryButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setMinimumWidth(88)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(footer_note)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)


class SettingsScreen(QWidget):
    """Application settings screen with Appearance, Privacy and cloud, Advanced OCR, and About."""

    theme_changed = Signal(str)
    cloud_settings_changed = Signal(bool)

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

        # 2. Privacy and cloud card (Design.md 6.7)
        privacy_panel = QFrame(column)
        privacy_panel.setObjectName("SurfacePanel")
        pr_layout = QVBoxLayout(privacy_panel)
        pr_layout.setContentsMargins(20, 18, 20, 18)
        pr_layout.setSpacing(12)

        pr_top = QHBoxLayout()
        pr_top.setSpacing(8)
        self._shield_icon = QLabel(privacy_panel)
        self._shield_icon.setFixedSize(16, 16)
        pr_title = QLabel("Privacy and cloud", privacy_panel)
        pr_title.setStyleSheet("font-weight: 600; font-size: 16px;")
        self._cloud_pill = QLabel("Cloud: off", privacy_panel)
        self._cloud_pill.setObjectName("StatusPillOk")
        pr_top.addWidget(self._shield_icon)
        pr_top.addWidget(pr_title)
        pr_top.addStretch(1)
        pr_top.addWidget(self._cloud_pill)
        pr_layout.addLayout(pr_top)

        pr_desc = QLabel(
            "Off by default. Everything runs locally on this PC unless you opt in to check "
            "uncertain documents with Groq.",
            privacy_panel,
        )
        pr_desc.setObjectName("SoftText")
        pr_desc.setWordWrap(True)
        pr_layout.addWidget(pr_desc)

        self._cloud_toggle = QCheckBox("Check uncertain documents with Groq", privacy_panel)
        self._cloud_toggle.setAccessibleName("Check uncertain documents with Groq")
        self._cloud_toggle.setChecked(bool(settings_service.get_settings().cloud_enabled))
        self._cloud_toggle.toggled.connect(self._on_cloud_toggle_requested)
        pr_layout.addWidget(self._cloud_toggle)

        local_only_lbl = QLabel("Keep strictly on this PC", privacy_panel)
        local_only_lbl.setObjectName("SectionEyebrow")
        pr_layout.addWidget(local_only_lbl)

        self._category_checks: dict[str, QCheckBox] = {}
        configured_local = set(settings_service.get_settings().cloud_local_only_categories)
        cat_grid = QGridLayout()
        cat_grid.setHorizontalSpacing(18)
        cat_grid.setVerticalSpacing(6)
        for idx, cat_name in enumerate(DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES):
            cb = QCheckBox(cat_name, privacy_panel)
            cb.setChecked(cat_name in configured_local)
            cb.toggled.connect(self._on_local_categories_changed)
            self._category_checks[cat_name] = cb
            cat_grid.addWidget(cb, idx // 3, idx % 3)
        pr_layout.addLayout(cat_grid)

        # API key row (strictly keyring-backed, masked, cleared after save)
        key_form = QFormLayout()
        key_form.setContentsMargins(0, 4, 0, 0)
        key_form.setSpacing(10)

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self._api_key_edit = QLineEdit(privacy_panel)
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_key_edit.setPlaceholderText("Enter Groq API key (stored in Credential Manager)")
        self._api_key_edit.setAccessibleName("Groq API key")

        self._save_key_btn = QPushButton("Save key", privacy_panel)
        self._save_key_btn.setObjectName("SecondaryButton")
        self._save_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_key_btn.clicked.connect(self._save_api_key)

        self._clear_key_btn = QPushButton("Remove", privacy_panel)
        self._clear_key_btn.setObjectName("TertiaryButton")
        self._clear_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_key_btn.clicked.connect(self._remove_api_key)

        key_row.addWidget(self._api_key_edit, 1)
        key_row.addWidget(self._save_key_btn)
        key_row.addWidget(self._clear_key_btn)
        key_form.addRow("API key", key_row)

        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self._model_edit = QLineEdit(privacy_panel)
        self._model_edit.setText(settings_service.get_settings().groq_model)
        self._model_edit.setAccessibleName("Groq model identifier")
        self._model_edit.editingFinished.connect(self._save_model)

        self._test_conn_btn = QPushButton("Test connection", privacy_panel)
        self._test_conn_btn.setObjectName("SecondaryButton")
        self._test_conn_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._test_conn_btn.clicked.connect(self._test_connection)

        self._view_audit_btn = QPushButton("View what was sent", privacy_panel)
        self._view_audit_btn.setObjectName("TertiaryButton")
        self._view_audit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._view_audit_btn.clicked.connect(self._open_audit_dialog)

        model_row.addWidget(self._model_edit, 1)
        model_row.addWidget(self._test_conn_btn)
        model_row.addWidget(self._view_audit_btn)
        key_form.addRow("Model", model_row)
        pr_layout.addLayout(key_form)

        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self._key_status_label = QLabel("", privacy_panel)
        self._key_status_label.setObjectName("SoftText")
        self._conn_status_label = QLabel("", privacy_panel)
        self._conn_status_label.setObjectName("SoftText")
        self._conn_status_label.setWordWrap(True)
        status_row.addWidget(self._key_status_label)
        status_row.addWidget(self._conn_status_label, 1)
        pr_layout.addLayout(status_row)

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
            "Cloud checking with Groq is off by default and strictly opt-in.",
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

    def _confirm_cloud_consent(self) -> bool:
        """Open the consent dialog and return True only if the user accepts."""
        dlg = _ConsentDialog(self)
        return dlg.exec() == int(QDialog.DialogCode.Accepted)

    def _on_cloud_toggle_requested(self, checked: bool) -> None:
        if checked:
            if not self._confirm_cloud_consent():
                self._cloud_toggle.blockSignals(True)
                self._cloud_toggle.setChecked(False)
                self._cloud_toggle.blockSignals(False)
                return
            self._settings_service.set_cloud_enabled(True, record_consent=True)
        else:
            self._settings_service.set_cloud_enabled(False)
        self.refresh_ocr_status()
        self.cloud_settings_changed.emit(bool(self._settings_service.get_settings().cloud_enabled))

    def _on_local_categories_changed(self) -> None:
        selected = [
            name for name, cb in self._category_checks.items() if cb.isChecked()
        ]
        self._settings_service.set_cloud_local_only_categories(selected)

    def _save_api_key(self) -> None:
        raw_key = self._api_key_edit.text().strip()
        self._api_key_edit.clear()
        if not raw_key:
            self._conn_status_label.setText("Enter a Groq API key before saving.")
            return
        try:
            self._settings_service.save_groq_api_key(raw_key)
        except Exception as exc:
            self._conn_status_label.setText(f"Could not save key: {exc}")
            return
        self._conn_status_label.setText("API key saved securely in Windows Credential Manager.")
        self.refresh_ocr_status()

    def _remove_api_key(self) -> None:
        self._api_key_edit.clear()
        self._settings_service.clear_groq_api_key()
        self._conn_status_label.setText("API key removed from Credential Manager.")
        self.refresh_ocr_status()

    def _save_model(self) -> None:
        model_id = self._model_edit.text().strip()
        if not model_id:
            self._model_edit.setText(self._settings_service.get_settings().groq_model)
            return
        self._settings_service.set_groq_model(model_id)

    def _test_connection(self) -> None:
        self._save_model()
        ok, message = self._settings_service.test_groq_connection()
        self._conn_status_label.setText(message if ok else message)

    def _open_audit_dialog(self) -> None:
        dlg = _CloudAuditDialog(self._settings_service, self)
        dlg.exec()

    def refresh_ocr_status(self) -> None:
        """Reload OCR detection status, keyring state, and cloud indicator via SettingsService."""
        settings = self._settings_service.get_settings()
        self._cloud_pill.setText(
            "Cloud: on, sensitive files excluded" if settings.cloud_enabled else "Cloud: off"
        )
        self._cloud_toggle.blockSignals(True)
        self._cloud_toggle.setChecked(bool(settings.cloud_enabled))
        self._cloud_toggle.blockSignals(False)
        self._key_status_label.setText(
            "Key saved" if self._settings_service.has_groq_api_key() else "Key not set"
        )
        self._key_status_label.setObjectName(
            "StatusPillOk" if self._settings_service.has_groq_api_key() else "StatusPillMuted"
        )
        self._key_status_label.style().unpolish(self._key_status_label)
        self._key_status_label.style().polish(self._key_status_label)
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
