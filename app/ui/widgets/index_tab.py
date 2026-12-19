"""Custom QPainterPath folder-tab category chip widget and shared painter helper."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from app.domain.categories import format_category_label
from app.ui.theme import get_category_tab_colors


def build_folder_tab_path(rect: QRectF, top_radius: float = 8.0) -> QPainterPath:
    """Create a folder-tab path with rounded top corners (8px) and square bottom corners (0px)."""
    r = min(top_radius, rect.width() / 2.0, rect.height())
    path = QPainterPath()
    path.moveTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + r)
    path.quadTo(rect.left(), rect.top(), rect.left() + r, rect.top())
    path.lineTo(rect.right() - r, rect.top())
    path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
    path.lineTo(rect.right(), rect.bottom())
    path.closeSubpath()
    return path


def paint_index_tab(
    painter: QPainter,
    rect: QRectF,
    category: str,
    subcategory: str = "",
    *,
    show_subcategory: bool = False,
) -> None:
    """Paint a category index tab (and optional attached subcategory tab) with QPainter."""
    is_needs_review = category == "Other" and subcategory == "Needs_Review"
    display_cat = "Needs Review" if is_needs_review else format_category_label(category)
    bg_hex, fg_hex = get_category_tab_colors(category, subcategory)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    tab_font = QFont(painter.font())
    tab_font.setPixelSize(12)
    tab_font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(tab_font)
    fm = QFontMetrics(tab_font)

    cat_text_w = fm.horizontalAdvance(display_cat)
    cat_w = min(rect.width(), cat_text_w + 18.0)
    cat_rect = QRectF(rect.left(), rect.top(), cat_w, rect.height())

    cat_path = build_folder_tab_path(cat_rect, top_radius=8.0)
    painter.fillPath(cat_path, QColor(bg_hex))
    if is_needs_review:
        painter.setPen(QPen(QColor("#15133A"), 1.25))
        painter.drawPath(cat_path)

    painter.setPen(QColor(fg_hex))
    painter.drawText(cat_rect, int(Qt.AlignmentFlag.AlignCenter), display_cat)

    if show_subcategory and subcategory and not is_needs_review:
        sub_label = format_category_label(subcategory)
        sub_font = QFont(tab_font)
        sub_font.setPixelSize(11)
        sub_font.setWeight(QFont.Weight.Medium)
        painter.setFont(sub_font)
        sub_fm = QFontMetrics(sub_font)
        sub_w = sub_fm.horizontalAdvance(sub_label) + 14.0
        sub_x = cat_rect.right() + 4.0
        if sub_x + sub_w <= rect.right() + 2.0:
            sub_rect = QRectF(sub_x, rect.top() + 3.0, sub_w, max(16.0, rect.height() - 3.0))
            sub_path = build_folder_tab_path(sub_rect, top_radius=6.0)
            bg_soft = QColor(bg_hex)
            bg_soft.setAlpha(45)
            painter.fillPath(sub_path, bg_soft)
            painter.setPen(QPen(QColor(bg_hex), 1.0))
            painter.drawPath(sub_path)
            painter.setPen(painter.pen().color())
            # Use parent palette text or dark/ink color for high legibility on soft tint
            painter.drawText(sub_rect, int(Qt.AlignmentFlag.AlignCenter), sub_label)

    painter.restore()


class IndexTabWidget(QWidget):
    """Category and subcategory index tab painted in the fixed category colour."""

    def __init__(
        self,
        category: str = "Other",
        subcategory: str = "Needs_Review",
        *,
        show_subcategory: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._category = category
        self._subcategory = subcategory
        self._show_subcategory = show_subcategory
        self.setFixedHeight(26)
        self.set_category(category, subcategory)

    def set_category(self, category: str, subcategory: str = "") -> None:
        """Update displayed category/subcategory and repaint."""
        self._category = category
        self._subcategory = subcategory
        label = (
            "Needs Review"
            if (category == "Other" and subcategory == "Needs_Review")
            else f"{format_category_label(category)} > {format_category_label(subcategory)}"
        )
        self.setAccessibleName(f"Category {label}")
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        is_nr = self._category == "Other" and self._subcategory == "Needs_Review"
        cat_text = "Needs Review" if is_nr else format_category_label(self._category)
        width = fm.horizontalAdvance(cat_text) + 26
        if self._show_subcategory and self._subcategory and not is_nr:
            width += fm.horizontalAdvance(format_category_label(self._subcategory)) + 24
        return QSize(max(80, width), 26)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        rect = QRectF(0.5, 1.0, self.width() - 1.0, self.height() - 1.5)
        paint_index_tab(
            painter,
            rect,
            self._category,
            self._subcategory,
            show_subcategory=self._show_subcategory,
        )
