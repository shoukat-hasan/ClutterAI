"""Three-state confidence mark indicator (solid dot, marker highlight dot, dashed circle)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from app.config import CONFIDENCE_HIGH_THRESHOLD, CONFIDENCE_REVIEW_THRESHOLD
from app.ui.theme import get_active_tokens


def confidence_band_label(confidence: float, *, needs_review: bool = False) -> str:
    """Return Design.md 5.2 human label for a confidence score."""
    if needs_review or confidence < CONFIDENCE_REVIEW_THRESHOLD:
        return "Needs your decision"
    if confidence >= CONFIDENCE_HIGH_THRESHOLD:
        return "Confident"
    return "Worth a look"


def paint_confidence_mark(
    painter: QPainter,
    rect: QRectF,
    confidence: float,
    *,
    needs_review: bool = False,
    ink_color: QColor | None = None,
) -> None:
    """Draw the three-state confidence mark inside `rect` using QPainter."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    tokens = get_active_tokens()
    cx = rect.center().x()
    cy = rect.center().y()
    ink = ink_color or QColor(tokens["ink"])

    if needs_review or confidence < CONFIDENCE_REVIEW_THRESHOLD:
        pen = QPen(ink, 1.5, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0))
    elif confidence >= CONFIDENCE_HIGH_THRESHOLD:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(QRectF(cx - 5.0, cy - 5.0, 10.0, 10.0))
    else:
        # Worth a look: citron marker highlight halo behind dark ink dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens["marker"]))
        painter.drawRoundedRect(QRectF(cx - 9.0, cy - 8.0, 18.0, 16.0), 4.0, 4.0)
        painter.setBrush(QColor("#161B1A"))
        painter.drawEllipse(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0))

    painter.restore()


class ConfidenceMarkWidget(QWidget):
    """Visual confidence indicator matching Design.md section 5.2."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._confidence = 0.0
        self._needs_review = True
        self.setFixedSize(26, 22)

    def set_confidence(self, confidence: float, *, needs_review: bool = False) -> None:
        """Update score, state, and exact score tooltip."""
        self._confidence = confidence
        self._needs_review = needs_review
        label = confidence_band_label(confidence, needs_review=needs_review)
        self.setToolTip(f"{label} ({confidence:.0%})")
        self.setAccessibleName(f"Confidence: {label}, {confidence:.0%}")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(26, 22)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        ink = self.palette().text().color()
        paint_confidence_mark(
            painter,
            QRectF(0.0, 0.0, float(self.width()), float(self.height())),
            self._confidence,
            needs_review=self._needs_review,
            ink_color=ink,
        )
