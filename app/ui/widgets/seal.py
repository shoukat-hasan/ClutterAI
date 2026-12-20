"""Sculptural 84px press-and-hold Seal approval medallion (Design.md 5.6 + tactile concept)."""

from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QMessageBox, QWidget

from app.ui.motion import duration_ms
from app.ui.theme import get_active_tokens

_DIAMETER = 84
_STAMP_ANGLE_DEG = 3.0


class SealWidget(QWidget):
    """Tactile press-and-hold ceramic medallion for approving an organization plan.

    - Mouse press or Space hold presses the medallion inward (0.93x) and fills
      the luminous progress ring linearly over `hold_duration_ms`.
    - Releasing early drains the ring over `drain_duration_ms` and emits nothing.
    - Completing the hold stamps the medallion rotated 3 degrees with a one-time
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
        self._hovered = False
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

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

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
        self.update()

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
        self.update()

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
            self._stamp_scale = 1.08
            self._settle_anim.stop()
            self._settle_anim.setDuration(settle_ms)
            self._settle_anim.start()
        self.approved.emit()

    def _on_settle_value(self, value: object) -> None:
        t = max(0.0, min(1.0, float(value)))
        self._stamp_scale = 1.08 - 0.08 * t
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
        tokens = get_active_tokens()

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = (min(self.width(), self.height()) / 2.0) - 6.0

        primary = QColor(tokens["primary"])
        ok = QColor(tokens["ok"])
        line = QColor(tokens["line"])
        ink = QColor(tokens["ink"])
        ink_soft = QColor(tokens["ink-soft"])
        raised = QColor(tokens["surface-raised"])
        surface = QColor(tokens["surface"])
        bg = QColor(tokens["bg"])

        painter.translate(cx, cy)

        # Ambient outer glow on hover / hold / stamped
        if self._stamped or self._holding or (self._hovered and self.isEnabled()):
            glow_color = ok if self._stamped else primary
            glow_alpha = 88 if self._holding else (72 if self._stamped else 44)
            halo = QRadialGradient(QPointF(0, 0), radius + 7.0)
            c0 = QColor(glow_color)
            c0.setAlpha(glow_alpha)
            halo.setColorAt(0.55, c0)
            halo.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(0, 0), radius + 6.5, radius + 6.5)

        if self._stamped:
            painter.rotate(self._stamp_angle)
            painter.scale(self._stamp_scale, self._stamp_scale)
        elif self._holding:
            painter.scale(0.93, 0.93)

        circle_rect = QRectF(-radius, -radius, radius * 2.0, radius * 2.0)

        # Sculptural 3D radial ceramic face gradient
        if self._stamped:
            face = QRadialGradient(QPointF(-radius * 0.35, -radius * 0.4), radius * 1.45)
            face.setColorAt(0.0, ok.lighter(128))
            face.setColorAt(0.65, ok)
            face.setColorAt(1.0, ok.darker(125))
            text_color = QColor("#FFFFFF")
            rim_color = QColor(255, 255, 255, 110)
        elif not self.isEnabled():
            face = QRadialGradient(QPointF(-radius * 0.3, -radius * 0.35), radius * 1.4)
            face.setColorAt(0.0, surface)
            face.setColorAt(1.0, bg)
            text_color = ink_soft
            rim_color = line
        else:
            face = QRadialGradient(QPointF(-radius * 0.35, -radius * 0.4), radius * 1.45)
            face.setColorAt(0.0, raised.lighter(116))
            face.setColorAt(0.62, surface)
            face.setColorAt(1.0, bg.darker(112))
            text_color = ink
            rim_color = QColor(primary if self._hovered else line)

        # Grounded drop shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 42 if not self._holding else 20))
        painter.drawEllipse(circle_rect.translated(0, 3 if not self._holding else 1))

        # Face fill & rim
        painter.setBrush(face)
        painter.setPen(QPen(rim_color, 1.5))
        painter.drawEllipse(circle_rect)

        # Inner engraved radial tick marks
        if not self._stamped:
            tick_color = QColor(line)
            tick_color.setAlpha(190 if self.isEnabled() else 100)
            painter.setPen(QPen(tick_color, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for deg in range(0, 360, 15):
                rad = math.radians(deg)
                r_in = radius - 6.8 if deg % 45 == 0 else radius - 5.2
                r_out = radius - 2.6
                painter.drawLine(
                    QPointF(math.cos(rad) * r_in, math.sin(rad) * r_in),
                    QPointF(math.cos(rad) * r_out, math.sin(rad) * r_out),
                )

        # Top-left specular highlight sheen
        sheen = QRadialGradient(QPointF(-radius * 0.38, -radius * 0.42), radius * 0.8)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 58 if self.isEnabled() else 20))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sheen)
        painter.drawEllipse(circle_rect.adjusted(2, 2, -2, -2))

        # Active hold progress arc (clockwise from 12 o'clock)
        if self._progress > 0.0 and not self._stamped:
            arc_glow = QPen(QColor(primary.red(), primary.green(), primary.blue(), 80), 8.0)
            arc_glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_glow)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            span = int(round(-self._progress * 360.0 * 16.0))
            painter.drawArc(circle_rect, 90 * 16, span)

            ring_pen = QPen(primary, 3.8)
            ring_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(ring_pen)
            painter.drawArc(circle_rect, 90 * 16, span)

        # Focus ring when keyboard focused
        if self.hasFocus() and not self._stamped:
            focus_pen = QPen(primary, 1.5, Qt.PenStyle.DashLine)
            painter.setPen(focus_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(circle_rect.adjusted(-3.5, -3.5, 3.5, 3.5))

        # Inner label
        font = QFont(self.font())
        font.setPointSize(9)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(text_color)
        label = "Applied" if self._stamped else "Hold to\napply"
        painter.drawText(
            circle_rect.adjusted(8, 8, -8, -8),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            label,
        )
