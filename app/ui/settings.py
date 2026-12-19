"""Settings screen (Appearance theme override and OCR Tesseract configuration)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services.settings_service import SettingsService
from app.ui.theme import apply_theme

_THEME_OPTIONS: tuple[tuple[str, str], ...] = (
    ("Follow Windows", "system"),
    ("Daylight (light)", "daylight"),
    ("Night desk (dark)", "night_desk"),
)


class SettingsScreen(QWidget):
    """Application settings screen (Appearance and OCR configuration)."""

    def __init__(
        self,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_service = settings_service

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Settings", self)
        title.setObjectName("ScreenTitle")
        layout.addWidget(title)

        # Appearance panel
        appearance_panel = QFrame(self)
        appearance_panel.setObjectName("SurfacePanel")
        appearance_form = QFormLayout(appearance_panel)
        appearance_form.setContentsMargins(20, 20, 20, 20)
        appearance_form.setSpacing(12)

        appearance_heading = QLabel("Appearance", appearance_panel)
        appearance_heading.setStyleSheet("font-weight: 600; font-size: 16px;")
        appearance_form.addRow(appearance_heading)

        self._theme_combo = QComboBox(appearance_panel)
        self._theme_combo.setAccessibleName("Theme selection")
        for label, value in _THEME_OPTIONS:
            self._theme_combo.addItem(label, userData=value)

        current_theme = settings_service.get_settings().theme
        idx = self._theme_combo.findData(current_theme)
        if idx >= 0:
            self._theme_combo.setCurrentIndex(idx)

        self._theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        appearance_form.addRow("Theme", self._theme_combo)
        layout.addWidget(appearance_panel)

        # OCR panel
        ocr_panel = QFrame(self)
        ocr_panel.setObjectName("SurfacePanel")
        ocr_form = QFormLayout(ocr_panel)
        ocr_form.setContentsMargins(20, 20, 20, 20)
        ocr_form.setSpacing(12)

        ocr_heading = QLabel("OCR", ocr_panel)
        ocr_heading.setStyleSheet("font-weight: 600; font-size: 16px;")
        ocr_form.addRow(ocr_heading)

        self._ocr_status_label = QLabel("", ocr_panel)
        self._ocr_status_label.setAccessibleName("Tesseract OCR status")
        ocr_form.addRow("Tesseract status", self._ocr_status_label)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self._tesseract_path_edit = QLineEdit(ocr_panel)
        self._tesseract_path_edit.setReadOnly(True)
        self._tesseract_path_edit.setPlaceholderText("Auto-detect from PATH or Program Files")
        self._tesseract_path_edit.setAccessibleName("Tesseract executable path")

        browse_btn = QPushButton("Browse…", ocr_panel)
        browse_btn.setObjectName("SecondaryButton")
        browse_btn.setAccessibleName("Browse for tesseract.exe")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_tesseract)

        clear_btn = QPushButton("Auto-detect", ocr_panel)
        clear_btn.setObjectName("TertiaryButton")
        clear_btn.setAccessibleName("Reset Tesseract path to auto-detect")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_tesseract_path)

        path_row.addWidget(self._tesseract_path_edit, 1)
        path_row.addWidget(browse_btn)
        path_row.addWidget(clear_btn)
        ocr_form.addRow("Executable", path_row)

        self._ocr_error_label = QLabel("", ocr_panel)
        self._ocr_error_label.setObjectName("SoftText")
        self._ocr_error_label.hide()
        ocr_form.addRow("", self._ocr_error_label)

        layout.addWidget(ocr_panel)
        layout.addStretch(1)

        self.refresh_ocr_status()

    def refresh_ocr_status(self) -> None:
        """Reload OCR detection status via SettingsService."""
        status = self._settings_service.get_ocr_status()
        configured = self._settings_service.get_settings().tesseract_path
        self._tesseract_path_edit.setText(configured or status.path or "")

        if status.found:
            details: list[str] = []
            if status.version:
                details.append(status.version)
            if "eng" in status.languages:
                details.append("eng")
            suffix = f" ({', '.join(details)})" if details else ""
            self._ocr_status_label.setText(f"Found{suffix}")
        else:
            self._ocr_status_label.setText("Not found")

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

    def _on_theme_changed(self, index: int) -> None:
        theme_value = self._theme_combo.itemData(index)
        if not theme_value:
            return
        self._settings_service.set_theme(str(theme_value))
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, str(theme_value))
