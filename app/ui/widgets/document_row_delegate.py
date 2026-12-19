"""Custom QStyledItemDelegate for virtualized 44px/32px document and review rows."""

from __future__ import annotations

from PySide6.QtCore import QModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from app.ui.widgets.confidence_mark import paint_confidence_mark
from app.ui.widgets.index_tab import paint_index_tab
from app.ui.widgets.lock_badge import paint_lock_glyph

ROLE_CATEGORY = Qt.ItemDataRole.UserRole + 10
ROLE_SUBCATEGORY = Qt.ItemDataRole.UserRole + 11
ROLE_CONFIDENCE = Qt.ItemDataRole.UserRole + 12
ROLE_NEEDS_REVIEW = Qt.ItemDataRole.UserRole + 13
ROLE_SENSITIVE = Qt.ItemDataRole.UserRole + 14
ROLE_IS_REVIEWED = Qt.ItemDataRole.UserRole + 15

_MARKER_HEX = "#E6F23C"


class DocumentRowDelegate(QStyledItemDelegate):
    """Paints uniform virtualized document and review rows without per-row widgets."""

    def __init__(self, row_height: int = 44, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._row_height = row_height

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        base = super().sizeHint(option, index)
        return QSize(base.width(), self._row_height)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        if opt.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(opt.rect, opt.palette.highlight())
        elif opt.state & QStyle.StateFlag.State_MouseOver:
            hover_pen = QPen(QColor(180, 178, 205, 110))
            hover_pen.setWidth(1)
            painter.setPen(hover_pen)
            painter.drawLine(opt.rect.bottomLeft(), opt.rect.bottomRight())

        needs_review = bool(index.data(ROLE_NEEDS_REVIEW))
        if index.column() == 0 and needs_review:
            marker_rect = QRectF(
                float(opt.rect.left()),
                float(opt.rect.top() + 2),
                4.0,
                float(opt.rect.height() - 4),
            )
            painter.fillRect(marker_rect, QColor(_MARKER_HEX))

        category = index.data(ROLE_CATEGORY)
        confidence = index.data(ROLE_CONFIDENCE)
        sensitive = index.data(ROLE_SENSITIVE)

        if category is not None and index.column() == 1:
            subcategory = str(index.data(ROLE_SUBCATEGORY) or "")
            tab_rect = QRectF(
                float(opt.rect.left() + 6),
                float(opt.rect.top() + (opt.rect.height() - 22) / 2),
                float(max(60, opt.rect.width() - 12)),
                22.0,
            )
            paint_index_tab(painter, tab_rect, str(category), subcategory, show_subcategory=False)
            painter.restore()
            return

        if confidence is not None and index.column() == 2:
            mark_rect = QRectF(
                float(opt.rect.left()),
                float(opt.rect.top()),
                float(opt.rect.width()),
                float(opt.rect.height()),
            )
            paint_confidence_mark(
                painter,
                mark_rect,
                float(confidence),
                needs_review=needs_review,
                ink_color=opt.palette.text().color(),
            )
            painter.restore()
            return

        if sensitive is True and index.column() == 3:
            lock_rect = QRectF(
                float(opt.rect.left()),
                float(opt.rect.top()),
                float(opt.rect.width()),
                float(opt.rect.height()),
            )
            paint_lock_glyph(painter, lock_rect, opt.palette.text().color())
            painter.restore()
            return

        left_pad = 14 if (index.column() == 0 and needs_review) else 10
        text_rect = opt.rect.adjusted(left_pad, 0, -10, 0)
        alignment = Qt.AlignmentFlag(
            index.data(Qt.ItemDataRole.TextAlignmentRole)
            or (Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        )
        painter.setPen(opt.palette.text().color())
        painter.drawText(text_rect, int(alignment), opt.text)
        painter.restore()
