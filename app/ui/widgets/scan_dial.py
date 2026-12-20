"""Sculptural concentric Scan Dial widget with luminous rotating sweep arc."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from app.ui.motion import animations_enabled
from app.ui.theme import get_active_tokens

_SIZE = 224


class ScanDialWidget(QWidget):
    """Tactile concentric radar/ceramic dial displaying the live discovered file count."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(_SIZE, _SIZE)
        self._count = 0
        self._angle = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)  # ~33 fps smooth sweep
        self._timer.timeout.connect(self._tick)

    def sizeHint(self) -> QSize:
        return QSize(_SIZE, _SIZE)

    def start(self) -> None:
        """Start the rotating sweep arc if OS animations are enabled."""
        if animations_enabled() and not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        """Stop the rotating sweep timer."""
        if self._timer.isActive():
            self._timer.stop()

    def set_count(self, count: int) -> None:
        """Update the centered hero counter."""
        self._count = max(0, int(count))
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 4.2) % 360.0
        self.update()

    def hideEvent(self, event) -> None:
        self.stop()
        super().hideEvent(event)

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        primary = QColor(tokens["primary"])
        line = QColor(tokens["line"])
        raised = QColor(tokens["surface-raised"])
        surface = QColor(tokens["surface"])
        ink = QColor(tokens["ink"])
        ink_soft = QColor(tokens["ink-soft"])

        # Ambient halo behind dial
        halo = QColor(primary)
        halo.setAlpha(38)
        bg_grad = QRadialGradient(QPointF(cx, cy), 108.0)
        bg_grad.setColorAt(0.0, halo)
        bg_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg_grad)
        p.drawEllipse(QPointF(cx, cy), 108.0, 108.0)

        # Outer recessed ceramic ring
        p.setBrush(raised)
        p.setPen(QPen(line, 1.5))
        p.drawEllipse(QPointF(cx, cy), 96.0, 96.0)

        # Delicate radial tick marks around track
        tick_pen = QPen(line, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(tick_pen)
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            inner_r = 79.0 if deg % 30 == 0 else 82.0
            outer_r = 87.0
            p.drawLine(
                QPointF(cx + math.cos(rad) * inner_r, cy + math.sin(rad) * inner_r),
                QPointF(cx + math.cos(rad) * outer_r, cy + math.sin(rad) * outer_r),
            )

        # Inner surface dish
        p.setBrush(surface)
        p.setPen(QPen(line, 1.0))
        p.drawEllipse(QPointF(cx, cy), 68.0, 68.0)

        # Luminous rotating sweep arc
        arc_rect = QRectF(cx - 83.0, cy - 83.0, 166.0, 166.0)
        glow_pen = QPen(QColor(primary.red(), primary.green(), primary.blue(), 70), 9.0)
        glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(glow_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(arc_rect, int(round(-self._angle * 16)), int(round(-90 * 16)))

        arc_pen = QPen(primary, 4.2)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(arc_pen)
        p.drawArc(arc_rect, int(round(-self._angle * 16)), int(round(-90 * 16)))

        # Leading glowing dot
        head_rad = math.radians(self._angle + 90.0)
        hx = cx + math.cos(head_rad) * 83.0
        hy = cy + math.sin(head_rad) * 83.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(primary.red(), primary.green(), primary.blue(), 90))
        p.drawEllipse(QPointF(hx, hy), 8.5, 8.5)
        p.setBrush(primary)
        p.drawEllipse(QPointF(hx, hy), 4.2, 4.2)

        # Center counter
        count_font = QFont(self.font())
        count_font.setPointSize(30)
        count_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(count_font)
        p.setPen(ink)
        p.drawText(
            QRectF(cx - 60, cy - 26, 120, 42),
            int(Qt.AlignmentFlag.AlignCenter),
            f"{self._count:,}",
        )

        sub_font = QFont(self.font())
        sub_font.setPointSize(9)
        p.setFont(sub_font)
        p.setPen(ink_soft)
        p.drawText(
            QRectF(cx - 60, cy + 16, 120, 20),
            int(Qt.AlignmentFlag.AlignCenter),
            "documents found",
        )
