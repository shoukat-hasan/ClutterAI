"""Activity history and Rewind timeline screen with undo controls (Design.md 6.6)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.services.history_service import (
    HistoryItemDTO,
    HistoryService,
    OperationSummaryDTO,
)

_PRIMARY_HEX = "#3A33F2"
_PRIMARY_SOFT_HEX = "#DCDAFD"
_INK_HEX = "#15133A"
_INK_SOFT_HEX = "#5A5877"
_LINE_HEX = "#D2D0E3"
_OK_HEX = "#17936F"
_DANGER_HEX = "#D1306A"

_COLUMNS: tuple[str, ...] = ("File change", "Status", "Check")

_ROLE_ITEM = Qt.ItemDataRole.UserRole + 40
_ROLE_CONFLICT_NAME = Qt.ItemDataRole.UserRole + 41
_ROLE_ELIGIBLE = Qt.ItemDataRole.UserRole + 42
_ROLE_VERIFIED = Qt.ItemDataRole.UserRole + 43


def _split_common_prefix(a: str, b: str) -> tuple[str, str, str]:
    """Return (common_prefix, a_tail, b_tail) for highlighting the changed path segment."""
    prefix_len = 0
    limit = min(len(a), len(b))
    for i in range(limit):
        if a[i].lower() == b[i].lower():
            prefix_len = i + 1
        else:
            break
    # Back up to last separator so segments stay readable
    last_sep = max(a.rfind("\\", 0, prefix_len), a.rfind("/", 0, prefix_len))
    cut = last_sep + 1 if last_sep >= 0 else 0
    return a[:cut], a[cut:], b[cut:]


def _item_status_label(item: HistoryItemDTO) -> str:
    if item.reversal_status == "done":
        return "Restored"
    if item.reversal_status == "failed":
        return "Failed"
    if item.reversal_status == "in_progress":
        return "Restoring"
    if item.status == "done":
        return "Moved"
    if item.status == "failed":
        return "Failed"
    if item.status == "not_started":
        return "Not started"
    return "Pending"


def _undo_state_label(undo_state: str) -> str:
    if undo_state == "undone":
        return "Undone"
    if undo_state == "partially_undone":
        return "Partially undone"
    return "Available"


class OperationTimelineWidget(QWidget):
    """Custom-painted horizontal timeline with one clickable tick per operation."""

    operation_selected = Signal(int)  # operation_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ops: list[OperationSummaryDTO] = []  # oldest -> newest for left-to-right display
        self._selected_id: int | None = None
        self._tick_positions: list[tuple[float, int]] = []
        self.setMinimumHeight(74)
        self.setMaximumHeight(82)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Operation history timeline")

    def set_operations(
        self, ops_newest_first: list[OperationSummaryDTO], selected_id: int | None
    ) -> None:
        self._ops = list(reversed(ops_newest_first))
        self._selected_id = selected_id
        self.update()

    def set_selected(self, op_id: int | None) -> None:
        self._selected_id = op_id
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._tick_positions:
            click_x = float(event.position().x())
            closest_x, closest_id = min(
                self._tick_positions, key=lambda pair: abs(pair[0] - click_x)
            )
            if abs(closest_x - click_x) <= 44.0 or len(self._tick_positions) == 1:
                self._selected_id = closest_id
                self.update()
                self.operation_selected.emit(closest_id)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        line_y = 28.0
        pad_x = 48.0

        self._tick_positions.clear()
        if not self._ops:
            painter.setPen(QColor(_INK_SOFT_HEX))
            painter.drawText(
                QRectF(0, 0, w, h),
                int(Qt.AlignmentFlag.AlignCenter),
                "No operations recorded yet.",
            )
            return

        # Base horizontal axis
        painter.setPen(QPen(QColor(_LINE_HEX), 2.0))
        painter.drawLine(QPointF(pad_x, line_y), QPointF(max(pad_x, w - pad_x), line_y))

        count = len(self._ops)
        span = max(1.0, w - pad_x * 2.0)

        for idx, op in enumerate(self._ops):
            x = pad_x + span / 2.0 if count == 1 else pad_x + (span * idx / (count - 1))
            self._tick_positions.append((x, op.id))
            selected = op.id == self._selected_id

            if selected:
                painter.setPen(QPen(QColor(_PRIMARY_HEX), 2.5))
                painter.setBrush(QColor(_PRIMARY_HEX))
                painter.drawEllipse(QPointF(x, line_y), 7.5, 7.5)
            elif op.undo_state == "undone":
                painter.setPen(QPen(QColor(_OK_HEX), 2.0))
                painter.setBrush(QColor("#F6F5FB"))
                painter.drawEllipse(QPointF(x, line_y), 6.0, 6.0)
            else:
                painter.setPen(QPen(QColor(_INK_HEX), 1.8))
                painter.setBrush(QColor("#F6F5FB"))
                painter.drawEllipse(QPointF(x, line_y), 5.5, 5.5)

            folder_name = Path(op.root_folder).name or f"Run {op.id}"
            date_text = op.started_at.strftime("%d %b")
            label_rect = QRectF(x - 56.0, line_y + 12.0, 112.0, 34.0)
            font = QFont(self.font())
            font.setPointSize(9)
            font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(_PRIMARY_HEX if selected else _INK_SOFT_HEX))
            painter.drawText(
                label_rect,
                int(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter),
                f"{folder_name}\n{date_text}",
            )


class HistoryTableModel(QAbstractTableModel):
    """Table model backed by HistoryItemDTO rows with selection preview support."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[HistoryItemDTO] = []

    def set_items(self, items: list[HistoryItemDTO]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def item_at(self, row: int) -> HistoryItemDTO | None:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(_COLUMNS):
                return _COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        item = self._items[index.row()]
        col = index.column()

        if role == _ROLE_ITEM:
            return item
        if role == _ROLE_ELIGIBLE:
            return item.eligible_for_undo
        if role == _ROLE_VERIFIED:
            return item.verified
        if role == _ROLE_CONFLICT_NAME:
            return Path(item.restore_conflict_path).name if item.restore_conflict_path else None

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return f"{item.source_path}  ->  {item.destination_path}"
            if col == 1:
                return _item_status_label(item)
            if col == 2:
                if item.restore_conflict_path and item.eligible_for_undo:
                    return f"Restore beside it as {Path(item.restore_conflict_path).name}"
                if item.note:
                    return item.note
                if item.verified:
                    return "Verified"
                return ""

        if role == Qt.ItemDataRole.ToolTipRole:
            parts = [f"From: {item.source_path}", f"To: {item.destination_path}"]
            if item.restore_conflict_path:
                parts.append(
                    f"Restore beside it as {Path(item.restore_conflict_path).name}"
                )
            if item.note:
                parts.append(item.note)
            return "\n".join(parts)

        return None


class _HistoryRowDelegate(QStyledItemDelegate):
    """Paints mono path diffs with changed-segment highlight and conflict danger underlines."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        item: HistoryItemDTO | None = index.data(_ROLE_ITEM)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        if selected:
            painter.fillRect(opt.rect, QColor(_PRIMARY_SOFT_HEX))

        conflict_name: str | None = index.data(_ROLE_CONFLICT_NAME)
        eligible = bool(index.data(_ROLE_ELIGIBLE))
        col = index.column()

        if col == 0 and item is not None:
            common, src_tail, dst_tail = _split_common_prefix(
                item.source_path, item.destination_path
            )
            mono_font = QFont("JetBrains Mono", 9)
            painter.setFont(mono_font)
            fm = painter.fontMetrics()

            line1_rect = opt.rect.adjusted(10, 4, -8, -opt.rect.height() // 2)
            line2_rect = opt.rect.adjusted(10, opt.rect.height() // 2, -8, -4)

            # Line 1: original path
            painter.setPen(QColor(_INK_SOFT_HEX))
            src_prefix = fm.elidedText(common, Qt.TextElideMode.ElideLeft, max(40, line1_rect.width() // 2))
            painter.drawText(
                line1_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                f"{src_prefix}{src_tail}",
            )

            # Line 2: current/destination path with changed segment highlighted
            dst_prefix = fm.elidedText(common, Qt.TextElideMode.ElideLeft, max(40, line2_rect.width() // 2))
            prefix_w = fm.horizontalAdvance(dst_prefix)
            tail_w = fm.horizontalAdvance(dst_tail)
            painter.setPen(QColor(_INK_SOFT_HEX))
            painter.drawText(
                line2_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                dst_prefix,
            )
            seg_rect = QRectF(
                float(line2_rect.left() + prefix_w),
                float(line2_rect.top() + 1),
                float(min(tail_w + 6, max(0, line2_rect.width() - prefix_w))),
                float(line2_rect.height() - 2),
            )
            painter.fillRect(seg_rect, QColor(_PRIMARY_SOFT_HEX))
            painter.setPen(QColor(_INK_HEX))
            painter.drawText(
                seg_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                fm.elidedText(dst_tail, Qt.TextElideMode.ElideMiddle, max(20, int(seg_rect.width()))),
            )

            if conflict_name and eligible:
                painter.setPen(QPen(QColor(_DANGER_HEX), 1.5))
                y = opt.rect.bottom() - 2
                painter.drawLine(line2_rect.left(), y, line2_rect.right(), y)
        elif col == 1:
            painter.setPen(
                QColor(_OK_HEX)
                if opt.text == "Restored"
                else (QColor(_DANGER_HEX) if opt.text == "Failed" else QColor(_INK_HEX))
            )
            painter.drawText(
                opt.rect.adjusted(8, 0, -8, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                opt.text,
            )
        elif col == 2:
            text = opt.text
            if selected and eligible and not conflict_name:
                text = f"Will return  ({text})" if text else "Will return"
            if conflict_name and eligible:
                painter.setPen(QColor(_DANGER_HEX))
            elif index.data(_ROLE_VERIFIED) and text.startswith("Verified"):
                painter.setPen(QColor(_OK_HEX))
            else:
                painter.setPen(QColor(_INK_SOFT_HEX))
            painter.drawText(
                opt.rect.adjusted(8, 0, -8, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                text,
            )
            if conflict_name and eligible:
                painter.setPen(QPen(QColor(_DANGER_HEX), 1.5))
                y = opt.rect.bottom() - 2
                painter.drawLine(opt.rect.left() + 8, y, opt.rect.right() - 8, y)

        painter.restore()


class ActivityHistoryScreen(QWidget):
    """History/Rewind screen with custom timeline, operation details, and Undo buttons."""

    undo_operation_requested = Signal(int)        # operation_id
    undo_items_requested = Signal(int, object)    # operation_id, list[int]

    def __init__(self, history_service: HistoryService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history_service = history_service
        self._operations: list[OperationSummaryDTO] = []
        self._selected_op_id: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(14)

        title = QLabel("History", self)
        title.setObjectName("ScreenTitle")
        root.addWidget(title)

        # Horizontal timeline panel
        timeline_panel = QFrame(self)
        timeline_panel.setObjectName("SurfacePanel")
        tl_layout = QVBoxLayout(timeline_panel)
        tl_layout.setContentsMargins(12, 8, 12, 8)
        self._timeline = OperationTimelineWidget(timeline_panel)
        self._timeline.operation_selected.connect(self.select_operation)
        tl_layout.addWidget(self._timeline)
        root.addWidget(timeline_panel)

        # Summary header + Undo action buttons
        detail_bar = QHBoxLayout()
        detail_bar.setSpacing(12)
        self._summary_label = QLabel("No operations recorded yet.", self)
        self._summary_label.setStyleSheet("font-weight: 500;")
        self._summary_label.setWordWrap(True)

        self._undo_plan_btn = QPushButton("Undo this plan", self)
        self._undo_plan_btn.setObjectName("SecondaryButton")
        self._undo_plan_btn.setAccessibleName("Undo this plan")
        self._undo_plan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_plan_btn.setEnabled(False)
        self._undo_plan_btn.clicked.connect(self._on_undo_plan)

        self._undo_selected_btn = QPushButton("Undo selected files", self)
        self._undo_selected_btn.setObjectName("SecondaryButton")
        self._undo_selected_btn.setAccessibleName("Undo selected files")
        self._undo_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_selected_btn.setEnabled(False)
        self._undo_selected_btn.clicked.connect(self._on_undo_selected)

        detail_bar.addWidget(self._summary_label, 1)
        detail_bar.addWidget(self._undo_plan_btn)
        detail_bar.addWidget(self._undo_selected_btn)
        root.addLayout(detail_bar)

        # Operation detail table
        self._model = HistoryTableModel(self)
        self._table = QTableView(self)
        self._table.setModel(self._model)
        self._table.setItemDelegate(_HistoryRowDelegate(self._table))
        self._table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self._table.setAlternatingRowColors(False)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(48)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self._table.setAccessibleName("Operation items history table")
        self._table.selectionModel().selectionChanged.connect(
            lambda _sel, _desel: self._update_selected_button()
        )
        root.addWidget(self._table, 1)

    def refresh(self, select_op_id: int | None = None) -> None:
        """Reload operations newest-first from HistoryService and display details."""
        self._operations = self._history_service.list_operations()
        if not self._operations:
            self._selected_op_id = None
            self._timeline.set_operations([], None)
            self._model.set_items([])
            self._summary_label.setText("No operations recorded yet.")
            self._undo_plan_btn.setEnabled(False)
            self._undo_selected_btn.setEnabled(False)
            return

        target_id = select_op_id if select_op_id is not None else self._selected_op_id
        valid_ids = {op.id for op in self._operations}
        if target_id not in valid_ids:
            target_id = self._operations[0].id

        self._timeline.set_operations(self._operations, target_id)
        self.select_operation(target_id)

    def select_operation(self, op_id: int) -> None:
        """Load detail rows for `op_id` into the table and update Undo buttons."""
        self._selected_op_id = op_id
        self._timeline.set_selected(op_id)
        detail = self._history_service.get_operation(op_id)
        if detail is None:
            self._model.set_items([])
            self._summary_label.setText("Operation not found.")
            self._undo_plan_btn.setEnabled(False)
            self._undo_selected_btn.setEnabled(False)
            return

        s = detail.summary
        folder_name = Path(s.root_folder).name or s.root_folder
        date_str = s.started_at.strftime("%d %b %Y")
        self._summary_label.setText(
            f"Run {s.id}, {folder_name}, {s.moved_count:,} moved, "
            f"{s.restored_count:,} restored, {date_str} ({_undo_state_label(s.undo_state)})"
        )
        self._model.set_items(list(detail.items))
        self._undo_plan_btn.setEnabled(s.eligible_undo_count > 0)
        self._update_selected_button()

    def selected_eligible_item_ids(self) -> list[int]:
        """Return ids of currently selected rows eligible for undo."""
        ids: list[int] = []
        for idx in self._table.selectionModel().selectedRows():
            item = self._model.item_at(idx.row())
            if item is not None and item.eligible_for_undo:
                ids.append(item.id)
        return ids

    def _update_selected_button(self) -> None:
        self._undo_selected_btn.setEnabled(len(self.selected_eligible_item_ids()) > 0)

    def _on_undo_plan(self) -> None:
        if self._selected_op_id is not None:
            self.undo_operation_requested.emit(self._selected_op_id)

    def _on_undo_selected(self) -> None:
        if self._selected_op_id is None:
            return
        ids = self.selected_eligible_item_ids()
        if ids:
            self.undo_items_requested.emit(self._selected_op_id, ids)

    @property
    def timeline(self) -> OperationTimelineWidget:
        return self._timeline

    @property
    def table(self) -> QTableView:
        return self._table

    @property
    def model(self) -> HistoryTableModel:
        return self._model

    @property
    def undo_plan_button(self) -> QPushButton:
        return self._undo_plan_btn

    @property
    def undo_selected_button(self) -> QPushButton:
        return self._undo_selected_btn
