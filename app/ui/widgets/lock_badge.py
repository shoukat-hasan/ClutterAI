"""On-device privacy lock glyph painted with QPainter (no external image assets)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget


def paint_lock_glyph(painter: QPainter, rect: QRectF, stroke_color: QColor) -> None:
    """Draw a 1.5px stroke lock-on-device icon inside `rect`."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(stroke_color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    cx = rect.center().x()
    cy = rect.center().y()
    # Shackle arc
    painter.drawArc(QRectF(cx - 3.5, cy - 7.0, 7.0, 7.0), 0, 180 * 16)
    # Lock body
    painter.drawRoundedRect(QRectF(cx - 5.0, cy - 3.5, 10.0, 8.0), 1.5, 1.5)
    painter.restore()


class LockBadgeWidget(QWidget):
    """Displays the QPainter lock glyph and 'Stays on this PC' label for sensitive files."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(22)
        self.setAccessibleName("Stays on this PC")
        self.setToolTip("Sensitive document: stays on this PC.")

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance("Stays on this PC") + 28, 22)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ink = self.palette().text().color()
        paint_lock_glyph(painter, QRectF(2.0, 1.0, 16.0, 20.0), ink)

        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(
            QRectF(22.0, 0.0, self.width() - 22.0, float(self.height())),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "Stays on this PC",
        )
