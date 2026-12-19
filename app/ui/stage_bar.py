"""Sequential stage navigation bar (Scan, Review, Plan, Apply + History, Settings)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

SEQUENCE_STAGES: tuple[tuple[str, str], ...] = (
    ("scan", "Scan"),
    ("review", "Review"),
    ("plan", "Plan"),
    ("apply", "Apply"),
)

UTILITY_TABS: tuple[tuple[str, str], ...] = (
    ("history", "History"),
    ("settings", "Settings"),
)


class StageBar(QWidget):
    """Stage navigation replacing a sidebar; enforces sequential stage availability."""

    stage_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        self._active_stage = "scan"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        for key, label in SEQUENCE_STAGES:
            btn = self._make_button(key, label)
            # In Sprint 1, Review / Plan / Apply are disabled until prior stage outputs exist.
            if key != "scan":
                btn.setEnabled(False)
            layout.addWidget(btn)

        layout.addStretch(1)

        for key, label in UTILITY_TABS:
            btn = self._make_button(key, label)
            layout.addWidget(btn)

        self.set_active_stage("scan")

    def _make_button(self, key: str, label: str) -> QPushButton:
        btn = QPushButton(label, self)
        btn.setObjectName("StageButton")
        btn.setAccessibleName(f"{label} stage")
        btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _checked=False, k=key: self._on_clicked(k))
        self._buttons[key] = btn
        return btn

    def _on_clicked(self, key: str) -> None:
        self.set_active_stage(key)
        self.stage_selected.emit(key)

    def set_stage_enabled(self, stage: str, enabled: bool) -> None:
        """Enable or disable a stage button."""
        btn = self._buttons.get(stage)
        if btn is not None:
            btn.setEnabled(enabled)

    def is_stage_enabled(self, stage: str) -> bool:
        """Return whether the specified stage button is currently enabled."""
        btn = self._buttons.get(stage)
        return btn.isEnabled() if btn is not None else False

    def set_active_stage(self, stage: str) -> None:
        """Highlight the active stage with a bottom ink underline."""
        self._active_stage = stage
        for key, btn in self._buttons.items():
            btn.setProperty("active", key == stage)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    @property
    def active_stage(self) -> str:
        return self._active_stage
