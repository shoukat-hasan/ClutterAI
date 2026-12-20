"""Crisp DPI-independent QPainterPath vector icons (1.5px stroke, square/round caps)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _render_icon_pixmap(draw_fn, size: int = 16, dpr: float = 2.0) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw_fn(painter, float(size))
    painter.end()
    return pm


def make_brand_mark(
    primary_hex: str,
    ink_hex: str,
    marker_hex: str,
    size: int = 22,
) -> QPixmap:
    """Compact folder-with-marker brand mark matching the ClutterAI concept."""

    def _draw(p: QPainter, s: float) -> None:
        scale = s / 24.0
        p.scale(scale, scale)
        path = QPainterPath()
        path.moveTo(3, 6.5)
        path.quadTo(3, 4.5, 5, 4.5)
        path.lineTo(9.4, 4.5)
        path.lineTo(11.3, 6.7)
        path.lineTo(19, 6.7)
        path.quadTo(21, 6.7, 21, 8.7)
        path.lineTo(21, 17.5)
        path.quadTo(21, 19.5, 19, 19.5)
        path.lineTo(5, 19.5)
        path.quadTo(3, 19.5, 3, 17.5)
        path.closeSubpath()

        fill = QColor(primary_hex)
        fill.setAlpha(36)
        p.fillPath(path, fill)
        p.setPen(QPen(QColor(primary_hex), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

        p.setPen(QPen(QColor(ink_hex), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(7.4, 13.4), QPointF(16.6, 13.4))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(marker_hex))
        p.drawEllipse(QPointF(16.6, 10.2), 1.7, 1.7)

    return _render_icon_pixmap(_draw, size=size)


def make_folder_icon(color_hex: str, size: int = 16) -> QIcon:
    """Outlined folder-with-tab icon."""

    def _draw(p: QPainter, s: float) -> None:
        scale = s / 24.0
        p.scale(scale, scale)
        path = QPainterPath()
        path.moveTo(3, 6.5)
        path.quadTo(3, 5, 4.5, 5)
        path.lineTo(9.2, 5)
        path.lineTo(11.2, 7.3)
        path.lineTo(19.5, 7.3)
        path.quadTo(21, 7.3, 21, 8.8)
        path.lineTo(21, 17.5)
        path.quadTo(21, 19, 19.5, 19)
        path.lineTo(4.5, 19)
        path.quadTo(3, 19, 3, 17.5)
        path.closeSubpath()

        fill = QColor(color_hex)
        fill.setAlpha(30)
        p.fillPath(path, fill)
        p.setPen(QPen(QColor(color_hex), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

    return QIcon(_render_icon_pixmap(_draw, size=size))


def make_shield_pixmap(color_hex: str, size: int = 14) -> QPixmap:
    """Minimal on-device shield glyph."""

    def _draw(p: QPainter, s: float) -> None:
        scale = s / 24.0
        p.scale(scale, scale)
        path = QPainterPath()
        path.moveTo(12, 3)
        path.lineTo(4.5, 6.3)
        path.lineTo(4.5, 12.2)
        path.cubicTo(4.5, 16.9, 7.8, 20.4, 12, 21.6)
        path.cubicTo(16.2, 20.4, 19.5, 16.9, 19.5, 12.2)
        path.lineTo(19.5, 6.3)
        path.closeSubpath()
        p.setPen(QPen(QColor(color_hex), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

    return _render_icon_pixmap(_draw, size=size)


def make_check_pixmap(color_hex: str, size: int = 14) -> QPixmap:
    """Crisp single-stroke check glyph."""

    def _draw(p: QPainter, s: float) -> None:
        scale = s / 24.0
        p.scale(scale, scale)
        path = QPainterPath()
        path.moveTo(5, 12.5)
        path.lineTo(9.8, 17.2)
        path.lineTo(19, 7.2)
        p.setPen(QPen(QColor(color_hex), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

    return _render_icon_pixmap(_draw, size=size)


def make_rewind_pixmap(color_hex: str, size: int = 14) -> QPixmap:
    """Clean reversible rewind arc icon."""

    def _draw(p: QPainter, s: float) -> None:
        scale = s / 24.0
        p.scale(scale, scale)
        pen = QPen(QColor(color_hex), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 140 * 16, -280 * 16)
        p.drawLine(QPointF(5.5, 5.2), QPointF(5.5, 9.8))
        p.drawLine(QPointF(5.5, 9.8), QPointF(10.1, 9.8))

    return _render_icon_pixmap(_draw, size=size)


def make_window_glyph_icon(kind: str, color_hex: str, size: int = 12) -> QIcon:
    """Geometric minimize, maximize, restore, or close icon."""

    def _draw(p: QPainter, s: float) -> None:
        pen = QPen(QColor(color_hex), 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        if kind == "minimize":
            p.drawLine(QPointF(1.5, s / 2.0), QPointF(s - 1.5, s / 2.0))
        elif kind == "maximize":
            p.drawRoundedRect(QRectF(1.8, 1.8, s - 3.6, s - 3.6), 1.0, 1.0)
        elif kind == "restore":
            p.drawRoundedRect(QRectF(3.2, 1.6, s - 4.8, s - 4.8), 0.8, 0.8)
            p.drawRoundedRect(QRectF(1.6, 3.2, s - 4.8, s - 4.8), 0.8, 0.8)
        elif kind == "close":
            p.drawLine(QPointF(2.2, 2.2), QPointF(s - 2.2, s - 2.2))
            p.drawLine(QPointF(s - 2.2, 2.2), QPointF(2.2, s - 2.2))

    return QIcon(_render_icon_pixmap(_draw, size=size))
