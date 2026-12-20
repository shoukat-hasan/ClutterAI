"""Sculptural Activity History & Rewind timeline screen with non-blocking hash check."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPointF,
    QRectF,
    QRunnable,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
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
from app.ui.theme import get_active_tokens

_COLUMNS: tuple[str, ...] = ("File change", "Status", "Integrity")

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
    return "Undo available"


class _HashCheckSignals(QObject):
    finished = Signal(int, object)  # op_id, dict[int, bool]


class _HashCheckTask(QRunnable):
    """Background SHA-256 verification worker so History never freezes the UI thread."""

    def __init__(self, history_service: HistoryService, op_id: int) -> None:
        super().__init__()
        self._service = history_service
        self._op_id = op_id
        self.signals = _HashCheckSignals()

    def run(self) -> None:
        try:
            results = self._service.verify_operation_hashes(self._op_id)
        except Exception:
            results = {}
        self.signals.finished.emit(self._op_id, results)


class OperationTimelineWidget(QWidget):
    """Custom-painted sculptural horizontal timeline with glowing active milestone node."""

    operation_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ops: list[OperationSummaryDTO] = []
        self._selected_id: int | None = None
        self._hovered_id: int | None = None
        self._tick_positions: list[tuple[float, int]] = []
        self.setMinimumHeight(86)
        self.setMaximumHeight(92)
        self.setMouseTracking(True)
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

    def _hit_test(self, x: float) -> int | None:
        if not self._tick_positions:
            return None
        closest_x, closest_id = min(self._tick_positions, key=lambda pair: abs(pair[0] - x))
        if abs(closest_x - x) <= 52.0 or len(self._tick_positions) == 1:
            return closest_id
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hit = self._hit_test(float(event.position().x()))
        if hit != self._hovered_id:
            self._hovered_id = hit
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_id is not None:
            self._hovered_id = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(float(event.position().x()))
            if hit is not None:
                self._selected_id = hit
                self.update()
                self.operation_selected.emit(hit)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        primary = QColor(tokens["primary"])
        ok = QColor(tokens["ok"])
        line = QColor(tokens["line"])
        ink = QColor(tokens["ink"])
        ink_soft = QColor(tokens["ink-soft"])
        raised = QColor(tokens["surface-raised"])

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        line_y = 30.0
        pad_x = 64.0

        self._tick_positions.clear()
        if not self._ops:
            p.setPen(ink_soft)
            p.drawText(
                QRectF(0, 0, w, h),
                int(Qt.AlignmentFlag.AlignCenter),
                "No operations recorded yet.",
            )
            return

        axis_end = max(pad_x, w - pad_x)
        # Base track rail
        p.setPen(QPen(line, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(pad_x, line_y), QPointF(axis_end, line_y))

        count = len(self._ops)
        span = max(1.0, axis_end - pad_x)
        positions: list[tuple[float, OperationSummaryDTO]] = []
        for idx, op in enumerate(self._ops):
            x = pad_x + span / 2.0 if count == 1 else pad_x + (span * idx / (count - 1))
            self._tick_positions.append((x, op.id))
            positions.append((x, op))

        # Active progress rail up to selected node
        selected_x = next(
            (x for x, op in positions if op.id == self._selected_id),
            None,
        )
        if selected_x is not None and count > 1:
            accent_rail = QColor(primary)
            accent_rail.setAlpha(155)
            p.setPen(QPen(accent_rail, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(pad_x, line_y), QPointF(selected_x, line_y))

        for x, op in positions:
            selected = op.id == self._selected_id
            hovered = op.id == self._hovered_id

            if selected:
                halo = QRadialGradient(QPointF(x, line_y), 19.0)
                c = QColor(primary)
                c.setAlpha(95)
                halo.setColorAt(0.0, c)
                halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(halo)
                p.drawEllipse(QPointF(x, line_y), 19.0, 19.0)

                p.setBrush(primary)
                p.setPen(QPen(raised, 2.5))
                p.drawEllipse(QPointF(x, line_y), 8.5, 8.5)
            elif op.undo_state == "undone":
                p.setPen(QPen(ok, 2.2))
                p.setBrush(raised)
                p.drawEllipse(QPointF(x, line_y), 7.0 if hovered else 6.2, 7.0 if hovered else 6.2)
            else:
                p.setPen(QPen(primary if hovered else ink, 2.0))
                p.setBrush(raised)
                p.drawEllipse(QPointF(x, line_y), 7.0 if hovered else 6.0, 7.0 if hovered else 6.0)

            folder_name = Path(op.root_folder).name or f"Run {op.id}"
            date_text = op.started_at.strftime("%d %b")
            label_rect = QRectF(x - 64.0, line_y + 15.0, 128.0, 38.0)

            name_font = QFont(self.font())
            name_font.setPointSize(9)
            name_font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Medium)
            p.setFont(name_font)
            p.setPen(primary if selected else ink)
            p.drawText(
                QRectF(label_rect.left(), label_rect.top(), label_rect.width(), 18.0),
                int(Qt.AlignmentFlag.AlignCenter),
                p.fontMetrics().elidedText(folder_name, Qt.TextElideMode.ElideRight, 118),
            )

            sub_font = QFont(self.font())
            sub_font.setPointSize(8)
            p.setFont(sub_font)
            p.setPen(ink_soft)
            p.drawText(
                QRectF(label_rect.left(), label_rect.top() + 18.0, label_rect.width(), 16.0),
                int(Qt.AlignmentFlag.AlignCenter),
                f"{date_text}, {op.moved_count:,} moved",
            )


class HistoryTableModel(QAbstractTableModel):
    """Table model backed by HistoryItemDTO rows with live hash-check updates."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[HistoryItemDTO] = []

    def set_items(self, items: list[HistoryItemDTO]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def apply_hash_results(self, results: dict[int, bool]) -> None:
        if not results:
            return
        from dataclasses import replace

        changed = False
        for idx, item in enumerate(self._items):
            if item.id in results and item.verified != results[item.id]:
                self._items[idx] = replace(item, verified=results[item.id])
                changed = True
        if changed:
            self.dataChanged.emit(
                self.index(0, 2),
                self.index(len(self._items) - 1, 2),
            )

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
    """Paints theme-aware mono path diffs, status pills, and conflict danger underlines."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex):
        from PySide6.QtCore import QSize

        base = super().sizeHint(option, index)
        col = index.column()
        if col == 1:
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            f = QFont(option.font)
            f.setPointSize(9)
            f.setWeight(QFont.Weight.DemiBold)
            w = max(84, option.fontMetrics.horizontalAdvance(text) + 34)
            return QSize(w, max(52, base.height()))
        if col == 2:
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            eligible = bool(index.data(_ROLE_ELIGIBLE))
            conflict_name = index.data(_ROLE_CONFLICT_NAME)
            if eligible and not conflict_name:
                probe = f"Will return ({text})" if text else "Will return"
                text = probe if len(probe) > len(text) else text
            w = option.fontMetrics.horizontalAdvance(text) + 32
            return QSize(max(120, w), max(52, base.height()))
        return QSize(base.width(), max(52, base.height()))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = get_active_tokens()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        item: HistoryItemDTO | None = index.data(_ROLE_ITEM)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(opt.rect, QColor(tokens["primary-soft"]))
        elif hovered:
            hover_bg = QColor(tokens["bg"])
            hover_bg.setAlpha(120)
            painter.fillRect(opt.rect, hover_bg)

        # Subtle bottom hairline divider
        divider = QColor(tokens["line"])
        divider.setAlpha(130)
        painter.setPen(QPen(divider, 1.0))
        painter.drawLine(opt.rect.bottomLeft(), opt.rect.bottomRight())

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

            line1_rect = opt.rect.adjusted(14, 5, -10, -opt.rect.height() // 2)
            line2_rect = opt.rect.adjusted(14, opt.rect.height() // 2, -10, -5)

            painter.setPen(QColor(tokens["ink-soft"]))
            src_prefix = fm.elidedText(
                common, Qt.TextElideMode.ElideLeft, max(40, line1_rect.width() // 2)
            )
            painter.drawText(
                line1_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                f"{src_prefix}{src_tail}",
            )

            dst_prefix = fm.elidedText(
                common, Qt.TextElideMode.ElideLeft, max(40, line2_rect.width() // 2)
            )
            prefix_w = fm.horizontalAdvance(dst_prefix)
            tail_w = fm.horizontalAdvance(dst_tail)
            painter.setPen(QColor(tokens["ink-soft"]))
            painter.drawText(
                line2_rect,
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                dst_prefix,
            )
            seg_w = min(tail_w + 10, max(0, line2_rect.width() - prefix_w))
            seg_rect = QRectF(
                float(line2_rect.left() + prefix_w),
                float(line2_rect.top() + 1),
                float(seg_w),
                float(line2_rect.height() - 2),
            )
            pill_bg = QColor(tokens["primary-soft"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pill_bg)
            painter.drawRoundedRect(seg_rect, 4.0, 4.0)
            painter.setPen(QColor(tokens["ink"]))
            painter.drawText(
                seg_rect.adjusted(5, 0, -5, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                fm.elidedText(dst_tail, Qt.TextElideMode.ElideMiddle, max(20, int(seg_w - 10))),
            )

            if conflict_name and eligible:
                painter.setPen(QPen(QColor(tokens["danger"]), 1.5))
                y = int(seg_rect.bottom()) + 2
                painter.drawLine(int(seg_rect.left()) + 2, y, int(seg_rect.right()) - 2, y)

        elif col == 1:
            status_text = opt.text
            if status_text == "Restored":
                fg, bg_c = QColor(tokens["ok"]), QColor(tokens["ok"])
                bg_c.setAlpha(30)
            elif status_text == "Failed":
                fg, bg_c = QColor(tokens["danger"]), QColor(tokens["danger"])
                bg_c.setAlpha(30)
            elif status_text == "Moved":
                fg, bg_c = QColor(tokens["primary"]), QColor(tokens["primary-soft"])
            else:
                fg, bg_c = QColor(tokens["ink-soft"]), QColor(tokens["bg"])

            badge_w = min(opt.rect.width() - 12, max(68, painter.fontMetrics().horizontalAdvance(status_text) + 18))
            badge_rect = QRectF(
                float(opt.rect.left() + 8),
                float(opt.rect.center().y() - 11.0),
                float(badge_w),
                22.0,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg_c)
            painter.drawRoundedRect(badge_rect, 11.0, 11.0)
            f = QFont(painter.font())
            f.setPointSize(9)
            f.setWeight(QFont.Weight.DemiBold)
            painter.setFont(f)
            painter.setPen(fg)
            painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), status_text)

        elif col == 2:
            text = opt.text
            if selected and eligible and not conflict_name:
                text = f"Will return ({text})" if text else "Will return"
            if conflict_name and eligible:
                painter.setPen(QColor(tokens["danger"]))
            elif index.data(_ROLE_VERIFIED) and text.startswith("Verified"):
                painter.setPen(QColor(tokens["ok"]))
            else:
                painter.setPen(QColor(tokens["ink-soft"]))
            painter.drawText(
                opt.rect.adjusted(10, 0, -10, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                text,
            )
            if conflict_name and eligible:
                painter.setPen(QPen(QColor(tokens["danger"]), 1.5))
                fm = painter.fontMetrics()
                y = opt.rect.center().y() + fm.ascent() // 2 + 3
                tw = fm.horizontalAdvance(text)
                painter.drawLine(
                    opt.rect.left() + 10,
                    y,
                    min(opt.rect.right() - 10, opt.rect.left() + 10 + tw),
                    y,
                )

        painter.restore()


class ActivityHistoryScreen(QWidget):
    """History/Rewind screen with custom timeline, KPI pills, non-blocking hash checks, and Undo."""

    undo_operation_requested = Signal(int)
    undo_items_requested = Signal(int, object)

    def __init__(self, history_service: HistoryService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history_service = history_service
        self._operations: list[OperationSummaryDTO] = []
        self._selected_op_id: int | None = None
        self._pool = QThreadPool.globalInstance()

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 20)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        title = QLabel("History", self)
        title.setObjectName("ScreenTitle")
        subtitle = QLabel("Rewind any completed run or inspect file integrity without touching originals.", self)
        subtitle.setObjectName("SoftText")
        hdr_col.addWidget(title)
        hdr_col.addWidget(subtitle)
        hdr.addLayout(hdr_col, 1)
        root.addLayout(hdr)

        self._view_stack = QStackedWidget(self)
        root.addWidget(self._view_stack, 1)

        # Empty state page
        empty_page = QFrame(self)
        empty_page.setObjectName("SurfacePanel")
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(8)
        empty_title = QLabel("No runs yet.", empty_page)
        empty_title.setStyleSheet("font-weight: 600; font-size: 20px;")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_body = QLabel(
            "Once you approve and apply a plan, every move appears here with one-click Undo.",
            empty_page,
        )
        empty_body.setObjectName("SoftText")
        empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_body)
        self._view_stack.addWidget(empty_page)

        # Main history page
        content = QWidget(self)
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(14)

        timeline_panel = QFrame(content)
        timeline_panel.setObjectName("SurfacePanel")
        tl_layout = QVBoxLayout(timeline_panel)
        tl_layout.setContentsMargins(16, 10, 16, 10)
        self._timeline = OperationTimelineWidget(timeline_panel)
        self._timeline.operation_selected.connect(self.select_operation)
        tl_layout.addWidget(self._timeline)
        c_layout.addWidget(timeline_panel)

        # KPI summary pills + action buttons
        bar = QHBoxLayout()
        bar.setSpacing(10)

        self._summary_label = QLabel("No operations recorded yet.", content)
        self._summary_label.setStyleSheet("font-weight: 600; font-size: 14px;")
        self._summary_label.hide()

        self._pill_run = QLabel("", content)
        self._pill_run.setObjectName("FactPill")
        self._pill_moved = QLabel("", content)
        self._pill_moved.setObjectName("FactPill")
        self._pill_restored = QLabel("", content)
        self._pill_restored.setObjectName("FactPillOk")
        self._pill_state = QLabel("", content)
        self._pill_state.setObjectName("StatusPill")
        for p in (self._pill_run, self._pill_moved, self._pill_restored, self._pill_state):
            p.setFixedHeight(28)
            bar.addWidget(p, 0, Qt.AlignmentFlag.AlignVCenter)

        bar.addStretch(1)

        self._verify_btn = QPushButton("Verify hashes", content)
        self._verify_btn.setObjectName("TertiaryButton")
        self._verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._verify_btn.clicked.connect(self._on_verify_hashes)

        self._undo_plan_btn = QPushButton("Undo this plan", content)
        self._undo_plan_btn.setObjectName("SecondaryButton")
        self._undo_plan_btn.setAccessibleName("Undo this plan")
        self._undo_plan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_plan_btn.setEnabled(False)
        self._undo_plan_btn.clicked.connect(self._on_undo_plan)

        self._undo_selected_btn = QPushButton("Undo selected files", content)
        self._undo_selected_btn.setObjectName("SecondaryButton")
        self._undo_selected_btn.setAccessibleName("Undo selected files")
        self._undo_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_selected_btn.setEnabled(False)
        self._undo_selected_btn.clicked.connect(self._on_undo_selected)

        bar.addWidget(self._verify_btn)
        bar.addWidget(self._undo_plan_btn)
        bar.addWidget(self._undo_selected_btn)
        c_layout.addLayout(bar)

        self._model = HistoryTableModel(content)
        self._table = QTableView(content)
        self._table.setModel(self._model)
        self._table.setItemDelegate(_HistoryRowDelegate(self._table))
        self._table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self._table.setMouseTracking(True)
        self._table.setAlternatingRowColors(False)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(52)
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
        c_layout.addWidget(self._table, 1)

        self._view_stack.addWidget(content)
        self._content_page = content
        self._empty_page = empty_page

    def refresh(self, select_op_id: int | None = None) -> None:
        """Reload operations newest-first without blocking on SHA-256 disk hashing."""
        self._operations = self._history_service.list_operations()
        if not self._operations:
            self._selected_op_id = None
            self._timeline.set_operations([], None)
            self._model.set_items([])
            self._summary_label.setText("No operations recorded yet.")
            self._undo_plan_btn.setEnabled(False)
            self._undo_selected_btn.setEnabled(False)
            self._view_stack.setCurrentWidget(self._empty_page)
            return

        self._view_stack.setCurrentWidget(self._content_page)
        target_id = select_op_id if select_op_id is not None else self._selected_op_id
        valid_ids = {op.id for op in self._operations}
        if target_id not in valid_ids:
            target_id = self._operations[0].id

        self._timeline.set_operations(self._operations, target_id)
        self.select_operation(target_id)

    def select_operation(self, op_id: int) -> None:
        """Load detail rows instantaneously using fast metadata checks."""
        self._selected_op_id = op_id
        self._timeline.set_selected(op_id)
        self._verify_btn.setEnabled(True)
        self._verify_btn.setText("Verify hashes")

        detail = self._history_service.get_operation(op_id, verify_hashes=False)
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
        self._pill_run.setText(f"Run {s.id}, {folder_name}, {date_str}")
        self._pill_moved.setText(f"{s.moved_count:,} moved")
        self._pill_restored.setText(f"{s.restored_count:,} restored")
        self._pill_restored.setVisible(s.restored_count > 0)
        self._pill_state.setText(_undo_state_label(s.undo_state))

        self._model.set_items(list(detail.items))
        self._undo_plan_btn.setEnabled(s.eligible_undo_count > 0)
        self._update_selected_button()

    def _on_verify_hashes(self) -> None:
        if self._selected_op_id is None:
            return
        op_id = self._selected_op_id
        self._verify_btn.setEnabled(False)
        self._verify_btn.setText("Checking…")
        task = _HashCheckTask(self._history_service, op_id)
        task.signals.finished.connect(self._on_hashes_verified)
        self._pool.start(task)

    def _on_hashes_verified(self, op_id: int, results: object) -> None:
        if op_id == self._selected_op_id and isinstance(results, dict):
            self._model.apply_hash_results(results)
        self._verify_btn.setEnabled(True)
        self._verify_btn.setText("Hashes checked")

    def selected_eligible_item_ids(self) -> list[int]:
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
