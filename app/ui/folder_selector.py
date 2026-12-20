"""Drag-and-drop folder selector with animated 3D-tilt archival folder centerpiece."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QFileDialog, QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from app.ui.motion import duration_ms
from app.ui.theme import get_active_tokens


class _FolderStackArt(QWidget):
    """Sculptural QPainter illustration of archival papers fanning out of a folder."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(196, 122)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._open_amount = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)

    def set_expanded(self, expanded: bool) -> None:
        target = 1.0 if expanded else 0.0
        dur = duration_ms(260)
        self._anim.stop()
        if dur <= 0:
            self._open_amount = target
            self.update()
            return
        self._anim.setStartValue(self._open_amount)
        self._anim.setEndValue(target)
        self._anim.setDuration(dur)
        self._anim.start()

    def _on_anim_value(self, value: object) -> None:
        self._open_amount = max(0.0, min(1.0, float(value)))
        self.update()

    def _draw_sheet(
        self,
        painter: QPainter,
        *,
        cx: float,
        cy: float,
        w: float,
        h: float,
        angle_deg: float,
        fill: QColor,
        line: QColor,
        accent: QColor,
        marker_dot: QColor | None = None,
    ) -> None:
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(angle_deg)
        rect = QRectF(-w / 2.0, -h, w, h)

        # Soft grounding shadow
        shadow = QColor(0, 0, 0, 38)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(rect.translated(0, 4), 7, 7)

        # Sheet body
        painter.setBrush(fill)
        painter.setPen(QPen(line, 1.1))
        painter.drawRoundedRect(rect, 7, 7)

        # Minimal document ink bars
        bar_left = rect.left() + 10
        bar_top = rect.top() + 11
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(bar_left, bar_top, w * 0.44, 4.2), 2.1, 2.1)

        if marker_dot is not None:
            painter.setBrush(marker_dot)
            painter.drawRoundedRect(QRectF(rect.right() - 18, bar_top - 1.5, 8, 8), 2, 2)

        muted = QColor(line)
        muted.setAlpha(155)
        painter.setBrush(muted)
        painter.drawRoundedRect(QRectF(bar_left, bar_top + 11, w - 20, 3.0), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(bar_left, bar_top + 18, w - 28, 3.0), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(bar_left, bar_top + 25, w - 24, 3.0), 1.5, 1.5)
        painter.restore()

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        t = self._open_amount
        cx = self.width() / 2.0
        base_y = self.height() - 14.0
        primary = QColor(tokens["primary"])
        line = QColor(tokens["line"])
        surface = QColor(tokens["surface-raised"])
        bg_tint = QColor(tokens["primary-soft"])

        # Back folder plate
        back = QPainterPath()
        bx = cx - 64.0
        by = base_y - 68.0
        back.addRoundedRect(QRectF(bx, by + 10, 128, 58), 11, 11)
        tab = QPainterPath()
        tab.addRoundedRect(QRectF(bx + 6, by, 52, 20), 6, 6)
        back_color = primary.darker(155)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back_color)
        p.drawPath(back.united(tab))

        # Three fanning archival papers
        self._draw_sheet(
            p,
            cx=cx - 12.0 - 16.0 * t,
            cy=base_y - 22.0 - 10.0 * t,
            w=78.0,
            h=66.0,
            angle_deg=-8.0 - 8.5 * t,
            fill=bg_tint,
            line=line,
            accent=primary,
        )
        self._draw_sheet(
            p,
            cx=cx + 12.0 + 16.0 * t,
            cy=base_y - 22.0 - 9.0 * t,
            w=78.0,
            h=66.0,
            angle_deg=8.0 + 8.5 * t,
            fill=QColor(tokens["surface"]),
            line=line,
            accent=QColor("#0E8F8A"),
        )
        self._draw_sheet(
            p,
            cx=cx,
            cy=base_y - 28.0 - 14.0 * t,
            w=86.0,
            h=74.0,
            angle_deg=-1.5 * t,
            fill=surface,
            line=line,
            accent=primary,
            marker_dot=QColor(tokens["marker"]),
        )

        # Front sculptural folder pocket with top specular rim
        front_h = 52.0 - 4.0 * t
        front_rect = QRectF(cx - 70.0, base_y - front_h, 140.0, front_h)
        shadow_grad = QColor(0, 0, 0, 48)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shadow_grad)
        p.drawRoundedRect(front_rect.translated(0, 5), 13, 13)

        grad = QLinearGradient(front_rect.topLeft(), front_rect.bottomRight())
        grad.setColorAt(0.0, primary.lighter(115))
        grad.setColorAt(1.0, primary.darker(145))
        p.setBrush(grad)
        p.setPen(QPen(QColor(255, 255, 255, 85), 1.1))
        p.drawRoundedRect(front_rect, 13, 13)

        # Engraved handle pill on pocket
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 95))
        p.drawRoundedRect(QRectF(cx - 18.0, front_rect.top() + 12.0, 36.0, 3.6), 1.8, 1.8)


class FolderSelector(QFrame):
    """Hero folder drop zone with ambient radial glow, fanning paper art, and Browse trigger."""

    folder_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(252)
        self.setAccessibleName("Folder drop zone")

        self._hovered = False
        self._drag_active = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 26)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._art = _FolderStackArt(self)
        layout.addWidget(self._art, 0, Qt.AlignmentFlag.AlignCenter)

        self._prompt_label = QLabel("Drop a folder here", self)
        self._prompt_label.setStyleSheet("font-weight: 600; font-size: 15px;")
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
        layout.addSpacing(2)
        layout.addWidget(self._browse_btn, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._error_label)

    def paintEvent(self, event) -> None:
        """Paint subtle ambient radial glow behind the folder illustration."""
        tokens = get_active_tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)

        glow_alpha = 72 if (self._hovered or self._drag_active) else 38
        glow = QColor(tokens["primary"])
        glow.setAlpha(glow_alpha)
        grad = QRadialGradient(QPointF(rect.center().x(), rect.top() + 86.0), rect.width() * 0.42)
        grad.setColorAt(0.0, glow)
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(rect, 15, 15)
        p.end()
        super().paintEvent(event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._art.set_expanded(True)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if not self._drag_active:
            self._art.set_expanded(False)
        self.update()
        super().leaveEvent(event)

    def _set_drag_active(self, active: bool) -> None:
        self._drag_active = active
        self._art.set_expanded(active or self._hovered)
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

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
