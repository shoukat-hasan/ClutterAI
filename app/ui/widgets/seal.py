"""Circular 72px press-and-hold Seal approval widget (Design.md 5.6)."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QMessageBox, QWidget

from app.ui.motion import duration_ms

_DIAMETER = 72
_PRIMARY_HEX = "#3A33F2"
_INK_HEX = "#15133A"
_INK_SOFT_HEX = "#5A5877"
_LINE_HEX = "#D2D0E3"
_OK_HEX = "#17936F"
_STAMP_ANGLE_DEG = 3.0


class SealWidget(QWidget):
    """Press-and-hold approval control for committing an organization plan.

    - Mouse press or Space hold fills the ring linearly over `hold_duration_ms`.
    - Releasing early drains the ring over `drain_duration_ms` and emits nothing.
    - Completing the hold stamps the control rotated 3 degrees with a one-time
      `settle_duration_ms` settle and emits `approved`.
    - Pressing Enter/Return opens a plain confirm dialog as an accessible fallback.
    """

    approved = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        hold_duration_ms: int = 1200,
        drain_duration_ms: int = 200,
        settle_duration_ms: int = 120,
    ) -> None:
        super().__init__(parent)
        self._hold_duration_ms = max(1, int(hold_duration_ms))
        self._drain_duration_ms = max(0, int(drain_duration_ms))
        self._settle_duration_ms = max(0, int(settle_duration_ms))

        self._progress = 0.0
        self._stamped = False
        self._holding = False
        self._stamp_scale = 1.0
        self._stamp_angle = 0.0

        self.setFixedSize(_DIAMETER, _DIAMETER)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Apply plan")
        self.setAccessibleDescription("Hold mouse button or Space to approve and move files.")
        self.setToolTip("Hold to apply plan (or press Enter for confirmation dialog)")

        self._ring_anim = QVariantAnimation(self)
        self._ring_anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._ring_anim.valueChanged.connect(self._on_ring_value)
        self._ring_anim.finished.connect(self._on_ring_finished)

        self._settle_anim = QVariantAnimation(self)
        self._settle_anim.setStartValue(0.0)
        self._settle_anim.setEndValue(1.0)
        self._settle_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._settle_anim.valueChanged.connect(self._on_settle_value)

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def is_stamped(self) -> bool:
        return self._stamped

    @property
    def is_holding(self) -> bool:
        return self._holding

    def reset(self) -> None:
        """Reset the seal to its unstamped idle state."""
        self._ring_anim.stop()
        self._settle_anim.stop()
        self._holding = False
        self._stamped = False
        self._progress = 0.0
        self._stamp_scale = 1.0
        self._stamp_angle = 0.0
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(_DIAMETER, _DIAMETER)

    def _begin_hold(self) -> None:
        if not self.isEnabled() or self._stamped or self._holding:
            return
        self._holding = True
        self._ring_anim.stop()
        remaining_fraction = max(0.0, 1.0 - self._progress)
        target_ms = int(round(self._hold_duration_ms * remaining_fraction))
        if target_ms <= 0:
            self._progress = 1.0
            self._complete_stamp()
            return
        self._ring_anim.setStartValue(self._progress)
        self._ring_anim.setEndValue(1.0)
        self._ring_anim.setDuration(target_ms)
        self._ring_anim.start()

    def _release_hold(self) -> None:
        if not self._holding or self._stamped:
            return
        self._holding = False
        self._ring_anim.stop()
        drain_ms = duration_ms(self._drain_duration_ms)
        if drain_ms <= 0 or self._progress <= 0.0:
            self._progress = 0.0
            self.update()
            return
        scaled_ms = max(1, int(round(drain_ms * self._progress)))
        self._ring_anim.setStartValue(self._progress)
        self._ring_anim.setEndValue(0.0)
        self._ring_anim.setDuration(scaled_ms)
        self._ring_anim.start()

    def _on_ring_value(self, value: object) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    def _on_ring_finished(self) -> None:
        if self._holding and not self._stamped and self._progress >= 0.999:
            self._progress = 1.0
            self._complete_stamp()

    def _complete_stamp(self) -> None:
        if self._stamped:
            return
        self._holding = False
        self._stamped = True
        self._progress = 1.0
        self._stamp_angle = _STAMP_ANGLE_DEG
        settle_ms = duration_ms(self._settle_duration_ms)
        if settle_ms <= 0:
            self._stamp_scale = 1.0
            self.update()
        else:
            self._stamp_scale = 1.06
            self._settle_anim.stop()
            self._settle_anim.setDuration(settle_ms)
            self._settle_anim.start()
        self.approved.emit()

    def _on_settle_value(self, value: object) -> None:
        t = max(0.0, min(1.0, float(value)))
        self._stamp_scale = 1.06 - 0.06 * t
        self.update()

    def _confirm_via_dialog(self) -> None:
        if not self.isEnabled() or self._stamped:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Apply plan")
        box.setText("Move files according to this plan?")
        box.setInformativeText("No files will be overwritten or deleted.")
        apply_btn = box.addButton("Apply plan", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(apply_btn)
        box.exec()
        if box.clickedButton() is apply_btn:
            self._complete_stamp()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._begin_hold()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._release_hold()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.isAutoRepeat():
            event.ignore()
            return
        if event.key() == Qt.Key.Key_Space and self.isEnabled():
            self._begin_hold()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.isEnabled():
            self._confirm_via_dialog()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.isAutoRepeat():
            event.ignore()
            return
        if event.key() == Qt.Key.Key_Space:
            self._release_hold()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event) -> None:
        if self._holding:
            self._release_hold()
        super().focusOutEvent(event)

    def setEnabled(self, enabled: bool) -> None:
        if not enabled and self._holding:
            self._release_hold()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        super().setEnabled(enabled)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = (min(self.width(), self.height()) / 2.0) - 4.0

        painter.translate(cx, cy)
        if self._stamped:
            painter.rotate(self._stamp_angle)
            painter.scale(self._stamp_scale, self._stamp_scale)

        circle_rect = QRectF(-radius, -radius, radius * 2.0, radius * 2.0)

        # Base circle fill
        if self._stamped:
            fill_color = QColor(_OK_HEX)
            text_color = QColor("#FFFFFF")
            track_color = QColor(_OK_HEX)
        elif not self.isEnabled():
            fill_color = QColor("#E9E8F2")
            text_color = QColor(_INK_SOFT_HEX)
            track_color = QColor(_LINE_HEX)
        else:
            fill_color = QColor("#F6F5FB")
            text_color = QColor(_INK_HEX)
            track_color = QColor(_LINE_HEX)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_color)
        painter.drawEllipse(circle_rect)

        # Track ring
        track_pen = QPen(track_color, 2.5)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(circle_rect)

        # Active fill ring (clockwise from 12 o'clock)
        if self._progress > 0.0 and not self._stamped:
            ring_pen = QPen(QColor(_PRIMARY_HEX), 4.0)
            ring_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(ring_pen)
            span = int(round(-self._progress * 360.0 * 16.0))
            painter.drawArc(circle_rect, 90 * 16, span)

        # Focus ring when keyboard focused
        if self.hasFocus() and not self._stamped:
            focus_pen = QPen(QColor(_PRIMARY_HEX), 1.5, Qt.PenStyle.DashLine)
            painter.setPen(focus_pen)
            painter.drawEllipse(circle_rect.adjusted(-2.5, -2.5, 2.5, 2.5))

        # Inner label
        font = QFont(self.font())
        font.setPointSize(9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(text_color)
        label = "Applied" if self._stamped else "Hold to\napply"
        painter.drawText(
            circle_rect.adjusted(6, 6, -6, -6),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            label,
        )
