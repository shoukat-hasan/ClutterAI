"""Organization preview (Drift view: Now vs After trees, curved connector, drag/menu reassign)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import (
    QAbstractItemModel,
    QEasingCurve,
    QMimeData,
    QModelIndex,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from app.config import OUTPUT_DIR_NAME
from app.domain.categories import format_category_label, iter_menu_categories
from app.domain.enums import ItemAction, PlanStatus
from app.services.plan_service import PlanDTO, PlanItemDTO, PlanService
from app.ui.motion import animations_enabled, duration_ms
from app.ui.theme import get_active_tokens
from app.ui.widgets.index_tab import paint_index_tab
from app.ui.widgets.seal import SealWidget

_DRIFT_MIME = "application/x-clutterai-plan-item-id"

_ROLE_ITEM_ID = Qt.ItemDataRole.UserRole + 20
_ROLE_FILE_ID = Qt.ItemDataRole.UserRole + 21
_ROLE_NODE_KIND = Qt.ItemDataRole.UserRole + 22  # "root" | "folder" | "file"
_ROLE_CATEGORY = Qt.ItemDataRole.UserRole + 23
_ROLE_SUBCATEGORY = Qt.ItemDataRole.UserRole + 24
_ROLE_IS_NEEDS_REVIEW = Qt.ItemDataRole.UserRole + 25
_ROLE_CONFLICT_NOTE = Qt.ItemDataRole.UserRole + 26
_ROLE_COUNT = Qt.ItemDataRole.UserRole + 27


@dataclass
class _TreeNode:
    label: str
    kind: str  # "root" | "folder" | "file"
    parent: _TreeNode | None = None
    row: int = 0
    children: list[_TreeNode] = field(default_factory=list)
    item: PlanItemDTO | None = None
    category: str = ""
    subcategory: str = ""
    is_needs_review: bool = False
    file_count: int = 0


class _BasePlanTreeModel(QAbstractItemModel):
    """Virtualizable tree model backed by lightweight _TreeNode objects."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root = _TreeNode(label="root", kind="root")
        self._index_by_file_id: dict[int, QModelIndex] = {}

    def _rebuild_file_index(self) -> None:
        self._index_by_file_id.clear()
        stack = [self._root]
        while stack:
            node = stack.pop()
            for child in node.children:
                if child.kind == "file" and child.item is not None:
                    self._index_by_file_id[child.item.file_id] = self.createIndex(
                        child.row, 0, child
                    )
                elif child.children:
                    stack.append(child)

    def index_for_file_id(self, file_id: int) -> QModelIndex:
        return self._index_by_file_id.get(file_id, QModelIndex())

    def index(
        self, row: int, column: int, parent: QModelIndex = QModelIndex()
    ) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        parent_node = parent.internalPointer() if parent.isValid() else self._root
        if 0 <= row < len(parent_node.children):
            return self.createIndex(row, column, parent_node.children[row])
        return QModelIndex()

    def parent(self, child: QModelIndex) -> QModelIndex:
        if not child.isValid():
            return QModelIndex()
        node: _TreeNode = child.internalPointer()
        parent_node = node.parent
        if parent_node is None or parent_node is self._root:
            return QModelIndex()
        return self.createIndex(parent_node.row, 0, parent_node)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        parent_node = parent.internalPointer() if parent.isValid() else self._root
        return len(parent_node.children)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        node: _TreeNode = index.internalPointer()

        if role == _ROLE_NODE_KIND:
            return node.kind
        if role == _ROLE_CATEGORY:
            return node.category
        if role == _ROLE_SUBCATEGORY:
            return node.subcategory
        if role == _ROLE_IS_NEEDS_REVIEW:
            return node.is_needs_review
        if role == _ROLE_COUNT:
            return node.file_count
        if node.item is not None:
            if role == _ROLE_ITEM_ID:
                return node.item.id
            if role == _ROLE_FILE_ID:
                return node.item.file_id
            if role == _ROLE_CONFLICT_NOTE:
                return node.item.conflict_note

        if role == Qt.ItemDataRole.DisplayRole:
            if node.kind == "folder":
                return f"{node.label} ({node.file_count:,})"
            return node.label

        if role == Qt.ItemDataRole.ToolTipRole and node.item is not None:
            if node.item.conflict_note:
                return f"{node.item.source_path}\n{node.item.conflict_note}"
            return node.item.destination_path

        return None


class NowTreeModel(_BasePlanTreeModel):
    """Left 'Now' tree grouping source files by their original folder."""

    def load_plan(self, plan: PlanDTO) -> None:
        self.beginResetModel()
        root_name = Path(plan.root_path).name or plan.root_path
        root_node = _TreeNode(label=f"{root_name}/", kind="root")

        grouped: dict[str, list[PlanItemDTO]] = defaultdict(list)
        for item in plan.items:
            grouped[item.source_rel_dir].append(item)

        for rel_dir in sorted(grouped.keys(), key=lambda s: (s != ".", s.lower())):
            folder_label = f"{root_name}/" if rel_dir == "." else f"{rel_dir}/"
            folder_items = sorted(grouped[rel_dir], key=lambda i: i.filename.lower())
            folder_node = _TreeNode(
                label=folder_label,
                kind="folder",
                parent=root_node,
                row=len(root_node.children),
                file_count=len(folder_items),
            )
            for item in folder_items:
                folder_node.children.append(
                    _TreeNode(
                        label=item.filename,
                        kind="file",
                        parent=folder_node,
                        row=len(folder_node.children),
                        item=item,
                    )
                )
            root_node.children.append(folder_node)

        self._root = root_node
        self.endResetModel()
        self._rebuild_file_index()


class AfterTreeModel(_BasePlanTreeModel):
    """Right 'After' tree showing ClutterAI_Organized folders with drag-and-drop reassignment."""

    reassign_requested = Signal(int, str, str)  # plan_item_id, category, subcategory

    def load_plan(self, plan: PlanDTO) -> None:
        self.beginResetModel()
        root_node = _TreeNode(label=f"{OUTPUT_DIR_NAME}/", kind="root")

        grouped: dict[tuple[str, str], list[PlanItemDTO]] = defaultdict(list)
        skipped_items: list[PlanItemDTO] = []

        for item in plan.items:
            if item.action == ItemAction.SKIP.value:
                skipped_items.append(item)
            elif item.is_needs_review:
                grouped[("Other", "Needs_Review")].append(item)
            else:
                grouped[(item.category, item.subcategory)].append(item)

        # Put Needs_Review at the end after organized category folders
        ordered_keys = sorted(
            grouped.keys(),
            key=lambda k: (1 if (k == ("Other", "Needs_Review")) else 0, k[0].lower(), k[1].lower()),
        )

        for cat, sub in ordered_keys:
            items = sorted(grouped[(cat, sub)], key=lambda i: i.suggested_filename.lower())
            is_nr = cat == "Other" and sub == "Needs_Review"
            label = "Needs_Review/" if is_nr else f"{format_category_label(cat)} / {format_category_label(sub)}/"
            folder_node = _TreeNode(
                label=label,
                kind="folder",
                parent=root_node,
                row=len(root_node.children),
                category=cat,
                subcategory=sub,
                is_needs_review=is_nr,
                file_count=len(items),
            )
            for item in items:
                folder_node.children.append(
                    _TreeNode(
                        label=item.suggested_filename,
                        kind="file",
                        parent=folder_node,
                        row=len(folder_node.children),
                        item=item,
                        category=cat,
                        subcategory=sub,
                        is_needs_review=is_nr,
                    )
                )
            root_node.children.append(folder_node)

        if skipped_items:
            skip_node = _TreeNode(
                label="Skipped (stays in place)/",
                kind="folder",
                parent=root_node,
                row=len(root_node.children),
                file_count=len(skipped_items),
            )
            for item in sorted(skipped_items, key=lambda i: i.filename.lower()):
                skip_node.children.append(
                    _TreeNode(
                        label=item.filename,
                        kind="file",
                        parent=skip_node,
                        row=len(skip_node.children),
                        item=item,
                    )
                )
            root_node.children.append(skip_node)

        self._root = root_node
        self.endResetModel()
        self._rebuild_file_index()

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        base = super().flags(index)
        if not index.isValid():
            return base
        node: _TreeNode = index.internalPointer()
        if node.kind == "file" and node.item is not None:
            return base | Qt.ItemFlag.ItemIsDragEnabled
        if node.kind == "folder" and node.category and node.subcategory:
            return base | Qt.ItemFlag.ItemIsDropEnabled
        return base

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:
        return [_DRIFT_MIME]

    def mimeData(self, indexes: list[QModelIndex]) -> QMimeData:
        mime = QMimeData()
        for idx in indexes:
            if idx.isValid():
                item_id = idx.data(_ROLE_ITEM_ID)
                if item_id is not None:
                    mime.setData(_DRIFT_MIME, str(item_id).encode("utf-8"))
                    break
        return mime

    def dropMimeData(
        self,
        data: QMimeData,
        action: Qt.DropAction,
        row: int,
        column: int,
        parent: QModelIndex,
    ) -> bool:
        if not data.hasFormat(_DRIFT_MIME) or not parent.isValid():
            return False
        node: _TreeNode = parent.internalPointer()
        if node.kind != "folder" or not node.category or not node.subcategory:
            return False
        try:
            plan_item_id = int(bytes(data.data(_DRIFT_MIME)).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        self.reassign_requested.emit(plan_item_id, node.category, node.subcategory)
        return True


class _DriftRowDelegate(QStyledItemDelegate):
    """Paints dense Now/After tree rows with index tabs, marker edge, and conflict underline."""

    def __init__(self, *, is_after: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._is_after = is_after

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        tokens = get_active_tokens()

        is_selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        if is_selected:
            painter.fillRect(opt.rect, QColor(tokens["primary-soft"]))

        kind = index.data(_ROLE_NODE_KIND)
        is_nr = bool(index.data(_ROLE_IS_NEEDS_REVIEW))

        if self._is_after and is_nr:
            painter.fillRect(
                QRectF(float(opt.rect.left()), float(opt.rect.top() + 1), 4.0, float(opt.rect.height() - 2)),
                QColor(tokens["marker"]),
            )

        text_color = QColor(tokens["ink"])

        if self._is_after and kind == "folder" and index.data(_ROLE_CATEGORY):
            cat = str(index.data(_ROLE_CATEGORY))
            sub = str(index.data(_ROLE_SUBCATEGORY) or "")
            count = int(index.data(_ROLE_COUNT) or 0)
            tab_rect = QRectF(float(opt.rect.left() + 8), float(opt.rect.top() + 3), 130.0, float(opt.rect.height() - 6))
            paint_index_tab(painter, tab_rect, cat, sub, show_subcategory=False)

            text_x = int(tab_rect.right() + 10)
            label_text = (
                f"({count:,})"
                if is_nr
                else f"{format_category_label(sub)} ({count:,})"
            )
            painter.setPen(text_color)
            painter.drawText(
                QRectF(float(text_x), float(opt.rect.top()), float(opt.rect.right() - text_x), float(opt.rect.height())),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                label_text,
            )
            painter.restore()
            return

        left_pad = 10 if (self._is_after and is_nr) else 6
        text_rect = opt.rect.adjusted(left_pad, 0, -6, 0)
        painter.setPen(text_color)
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            opt.text,
        )

        conflict_note = index.data(_ROLE_CONFLICT_NOTE)
        if self._is_after and conflict_note and str(conflict_note).startswith("Renamed to "):
            text_width = painter.fontMetrics().horizontalAdvance(opt.text)
            pen = QPen(QColor(tokens["danger"]), 1.5)
            painter.setPen(pen)
            y = opt.rect.bottom() - 2
            end_x = min(text_rect.right(), text_rect.left() + text_width)
            painter.drawLine(text_rect.left(), y, end_x, y)

        painter.restore()


class _DriftConnectorOverlay(QWidget):
    """Transparent overlay drawing a glowing flowing Bezier ribbon between Now and After."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._start: QPointF | None = None
        self._end: QPointF | None = None
        self._progress = 1.0
        self._dash_offset = 0.0
        self._flow_timer = QTimer(self)
        self._flow_timer.setInterval(40)
        self._flow_timer.timeout.connect(self._tick_flow)

    def _tick_flow(self) -> None:
        self._dash_offset = (self._dash_offset - 1.4) % 18.0
        self.update()

    def set_points(self, start: QPointF | None, end: QPointF | None) -> None:
        self._start = start
        self._end = end
        if start is not None and end is not None and animations_enabled():
            if not self._flow_timer.isActive():
                self._flow_timer.start()
        else:
            self._flow_timer.stop()
        self.update()

    def hideEvent(self, event) -> None:
        self._flow_timer.stop()
        super().hideEvent(event)

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, _event) -> None:
        if self._start is None or self._end is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        primary = QColor(get_active_tokens()["primary"])

        end_x = self._start.x() + (self._end.x() - self._start.x()) * self._progress
        end_y = self._start.y() + (self._end.y() - self._start.y()) * self._progress
        end_pt = QPointF(end_x, end_y)
        mid_x = (self._start.x() + end_pt.x()) / 2.0

        path = QPainterPath(self._start)
        path.cubicTo(
            QPointF(mid_x, self._start.y()),
            QPointF(mid_x, end_pt.y()),
            end_pt,
        )

        # Soft outer glow halo
        halo = QColor(primary)
        halo.setAlpha(48)
        painter.setPen(QPen(halo, 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # Base solid crisp ribbon
        base = QColor(primary)
        base.setAlpha(135)
        painter.setPen(QPen(base, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(path)

        # Flowing luminous dash overlay
        if animations_enabled():
            flow_pen = QPen(primary, 2.4, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
            flow_pen.setDashPattern([6.0, 12.0])
            flow_pen.setDashOffset(self._dash_offset)
            painter.setPen(flow_pen)
            painter.drawPath(path)

        # Glowing anchor dots
        dot_halo = QColor(primary)
        dot_halo.setAlpha(85)
        painter.setPen(Qt.PenStyle.NoPen)
        for pt in (self._start, end_pt):
            painter.setBrush(dot_halo)
            painter.drawEllipse(pt, 7.0, 7.0)
            painter.setBrush(primary)
            painter.drawEllipse(pt, 3.8, 3.8)


class OrganizationPreviewScreen(QWidget):
    """Drift view showing messy Now tree vs organized After tree with reassignment."""

    plan_cancelled = Signal(str)
    apply_requested = Signal(int)  # plan_id

    def __init__(self, plan_service: PlanService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plan_service = plan_service
        self._plan: PlanDTO | None = None
        self._selected_file_id: int | None = None
        self._has_animated_once = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Organization plan", self)
        title.setObjectName("ScreenTitle")
        self._subtitle = QLabel("Inspect where every file will move before anything changes.", self)
        self._subtitle.setObjectName("SoftText")
        title_col.addWidget(title)
        title_col.addWidget(self._subtitle)
        header.addLayout(title_col, 1)
        root.addLayout(header)

        # Dual-pane Drift area + connector overlay
        self._drift_area = QWidget(self)
        drift_layout = QHBoxLayout(self._drift_area)
        drift_layout.setContentsMargins(0, 0, 0, 0)
        drift_layout.setSpacing(28)

        now_panel = QFrame(self._drift_area)
        now_panel.setObjectName("SurfacePanel")
        now_col = QVBoxLayout(now_panel)
        now_col.setContentsMargins(12, 12, 12, 12)
        now_col.setSpacing(8)
        now_hdr = QLabel("Now", now_panel)
        now_hdr.setStyleSheet("font-weight: 600; font-size: 15px;")
        now_col.addWidget(now_hdr)

        self._now_model = NowTreeModel(now_panel)
        self._now_tree = QTreeView(now_panel)
        self._now_tree.setModel(self._now_model)
        self._now_tree.setHeaderHidden(True)
        self._now_tree.setUniformRowHeights(True)
        self._now_tree.setItemDelegate(_DriftRowDelegate(is_after=False, parent=self._now_tree))
        self._now_tree.setAccessibleName("Current folder structure")
        self._now_tree.selectionModel().currentChanged.connect(self._on_now_selected)
        self._now_tree.expanded.connect(lambda _i: self._update_connector())
        self._now_tree.collapsed.connect(lambda _i: self._update_connector())
        now_col.addWidget(self._now_tree, 1)

        after_panel = QFrame(self._drift_area)
        after_panel.setObjectName("SurfacePanel")
        after_col = QVBoxLayout(after_panel)
        after_col.setContentsMargins(12, 12, 12, 12)
        after_col.setSpacing(8)
        after_hdr = QLabel("After", after_panel)
        after_hdr.setStyleSheet("font-weight: 600; font-size: 15px;")
        after_col.addWidget(after_hdr)

        self._after_model = AfterTreeModel(after_panel)
        self._after_model.reassign_requested.connect(self._on_reassign_requested)
        self._after_tree = QTreeView(after_panel)
        self._after_tree.setModel(self._after_model)
        self._after_tree.setHeaderHidden(True)
        self._after_tree.setUniformRowHeights(True)
        self._after_tree.setDragEnabled(True)
        self._after_tree.setAcceptDrops(True)
        self._after_tree.setDropIndicatorShown(True)
        self._after_tree.setDragDropMode(QTreeView.DragDropMode.InternalMove)
        self._after_tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._after_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._after_tree.customContextMenuRequested.connect(self._open_after_context_menu)
        self._after_tree.setItemDelegate(_DriftRowDelegate(is_after=True, parent=self._after_tree))
        self._after_tree.setAccessibleName("Proposed organized folder structure")
        self._after_tree.selectionModel().currentChanged.connect(self._on_after_selected)
        self._after_tree.expanded.connect(lambda _i: self._update_connector())
        self._after_tree.collapsed.connect(lambda _i: self._update_connector())
        after_col.addWidget(self._after_tree, 1)

        drift_layout.addWidget(now_panel, 1)
        drift_layout.addWidget(after_panel, 1)

        self._overlay = _DriftConnectorOverlay(self._drift_area)
        self._overlay.raise_()

        root.addWidget(self._drift_area, 1)

        # Summary, Cancel & Seal bar
        footer = QHBoxLayout()
        footer.setSpacing(16)

        self._summary_label = QLabel("0 files", self)
        self._summary_label.setAccessibleName("Plan summary counts")
        self._summary_label.hide()

        pills_row = QHBoxLayout()
        pills_row.setSpacing(8)
        self._pill_total = QLabel("0 files", self)
        self._pill_total.setObjectName("FactPill")
        self._pill_move = QLabel("0 will move", self)
        self._pill_move.setObjectName("FactPill")
        self._pill_review = QLabel("0 need review", self)
        self._pill_review.setObjectName("FactPill")
        self._pill_overwritten = QLabel("0 will be overwritten", self)
        self._pill_overwritten.setObjectName("FactPillOk")
        for pill in (self._pill_total, self._pill_move, self._pill_review, self._pill_overwritten):
            pill.setFixedHeight(28)
            pills_row.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        pills_row.addStretch(1)

        cancel_col = QVBoxLayout()
        cancel_col.setSpacing(2)
        self._cancel_btn = QPushButton("Cancel plan", self)
        self._cancel_btn.setObjectName("TertiaryButton")
        self._cancel_btn.setAccessibleName("Cancel plan")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._on_cancel_plan)

        nothing_moved = QLabel("Nothing will be moved.", self)
        nothing_moved.setObjectName("SoftText")
        cancel_col.addWidget(self._cancel_btn)
        cancel_col.addWidget(nothing_moved)

        self._seal = SealWidget(self)
        self._seal.setEnabled(False)
        self._seal.approved.connect(self._on_seal_approved)

        footer.addLayout(pills_row, 1)
        footer.addLayout(cancel_col)
        footer.addWidget(self._seal, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        root.addLayout(footer)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(lambda v: self._overlay.set_progress(float(v)))

        move_shortcut = QShortcut(QKeySequence(Qt.Key.Key_M), self._after_tree)
        move_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        move_shortcut.activated.connect(self._open_move_menu_for_selection)

    def load_plan(self, plan: PlanDTO) -> None:
        """Populate Now/After trees and summary bar from a PlanDTO."""
        self._plan = plan
        self._now_model.load_plan(plan)
        self._after_model.load_plan(plan)

        if plan.stats.total <= 5000:
            self._now_tree.expandAll()
            self._after_tree.expandAll()
        else:
            self._now_tree.expandToDepth(0)
            self._after_tree.expandToDepth(0)

        s = plan.stats
        self._summary_label.setText(
            f"{s.total:,} files  {s.will_move:,} will move  "
            f"{s.needs_review:,} need review  {s.overwritten:,} will be overwritten"
        )
        self._pill_total.setText(f"{s.total:,} files")
        self._pill_move.setText(f"{s.will_move:,} will move")
        self._pill_review.setText(f"{s.needs_review:,} need review")
        self._pill_overwritten.setText(f"{s.overwritten:,} will be overwritten")
        can_cancel = plan.status in {
            PlanStatus.DRAFT.value,
            PlanStatus.AWAITING_APPROVAL.value,
            PlanStatus.APPROVED.value,
        }
        self._cancel_btn.setEnabled(can_cancel)

        can_apply = plan.status == PlanStatus.AWAITING_APPROVAL.value
        self._seal.reset()
        self._seal.setEnabled(can_apply)

        if plan.items:
            target_fid = self._selected_file_id or plan.items[0].file_id
            self._select_file_in_both(target_fid)
        else:
            self._overlay.set_points(None, None)

        if not self._has_animated_once:
            self._has_animated_once = True
            dur = duration_ms(600)
            if dur > 0:
                self._anim.setDuration(dur)
                self._anim.start()
            else:
                self._overlay.set_progress(1.0)

    def _select_file_in_both(self, file_id: int) -> None:
        self._selected_file_id = file_id
        now_idx = self._now_model.index_for_file_id(file_id)
        after_idx = self._after_model.index_for_file_id(file_id)
        if now_idx.isValid():
            self._now_tree.selectionModel().blockSignals(True)
            self._now_tree.setCurrentIndex(now_idx)
            self._now_tree.scrollTo(now_idx)
            self._now_tree.selectionModel().blockSignals(False)
        if after_idx.isValid():
            self._after_tree.selectionModel().blockSignals(True)
            self._after_tree.setCurrentIndex(after_idx)
            self._after_tree.scrollTo(after_idx)
            self._after_tree.selectionModel().blockSignals(False)
        self._update_connector()

    def _on_now_selected(self, current: QModelIndex, _previous: QModelIndex) -> None:
        fid = current.data(_ROLE_FILE_ID)
        if fid is not None:
            self._select_file_in_both(int(fid))

    def _on_after_selected(self, current: QModelIndex, _previous: QModelIndex) -> None:
        fid = current.data(_ROLE_FILE_ID)
        if fid is not None:
            self._select_file_in_both(int(fid))

    def _update_connector(self) -> None:
        if self._selected_file_id is None:
            self._overlay.set_points(None, None)
            return
        now_idx = self._now_model.index_for_file_id(self._selected_file_id)
        after_idx = self._after_model.index_for_file_id(self._selected_file_id)
        if not now_idx.isValid() or not after_idx.isValid():
            self._overlay.set_points(None, None)
            return
        now_rect = self._now_tree.visualRect(now_idx)
        after_rect = self._after_tree.visualRect(after_idx)
        if now_rect.isEmpty() or after_rect.isEmpty():
            self._overlay.set_points(None, None)
            return

        start_global = self._now_tree.viewport().mapTo(
            self._drift_area,
            now_rect.topRight().toPoint() if hasattr(now_rect.topRight(), "toPoint") else now_rect.center(),
        )
        start_pt = QPointF(
            float(self._now_tree.viewport().mapTo(self._drift_area, now_rect.topRight()).x()),
            float(self._now_tree.viewport().mapTo(self._drift_area, now_rect.center()).y()),
        )
        end_pt = QPointF(
            float(self._after_tree.viewport().mapTo(self._drift_area, after_rect.topLeft()).x()),
            float(self._after_tree.viewport().mapTo(self._drift_area, after_rect.center()).y()),
        )
        _ = start_global
        self._overlay.set_points(start_pt, end_pt)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._overlay.setGeometry(self._drift_area.rect())
        self._update_connector()

    def _on_reassign_requested(self, plan_item_id: int, category: str, subcategory: str) -> None:
        updated = self._plan_service.reassign_item(plan_item_id, category, subcategory)
        self.load_plan(updated)

    def _on_exclude_toggled(self, plan_item_id: int, currently_skipped: bool) -> None:
        updated = (
            self._plan_service.include_item(plan_item_id)
            if currently_skipped
            else self._plan_service.exclude_item(plan_item_id)
        )
        self.load_plan(updated)

    def _open_move_menu_for_selection(self) -> None:
        idx = self._after_tree.currentIndex()
        if idx.isValid():
            rect = self._after_tree.visualRect(idx)
            self._show_menu_for_index(idx, self._after_tree.viewport().mapToGlobal(rect.center()))

    def _open_after_context_menu(self, pos) -> None:
        idx = self._after_tree.indexAt(pos)
        if idx.isValid():
            self._show_menu_for_index(idx, self._after_tree.viewport().mapToGlobal(pos))

    def _show_menu_for_index(self, idx: QModelIndex, global_pos) -> None:
        item_id = idx.data(_ROLE_ITEM_ID)
        if item_id is None:
            return
        plan_item_id = int(item_id)
        node: _TreeNode = idx.internalPointer()
        is_skipped = node.item is not None and node.item.action == ItemAction.SKIP.value

        menu = QMenu(self)
        move_menu = menu.addMenu("Move to…")
        for category, subcategories in iter_menu_categories():
            if category == "Other" and subcategories == ("Needs_Review",):
                action = move_menu.addAction("Needs Review")
                action.triggered.connect(
                    lambda _checked=False, pid=plan_item_id: self._on_reassign_requested(
                        pid, "Other", "Needs_Review"
                    )
                )
                continue
            sub_menu = move_menu.addMenu(format_category_label(category))
            for sub in subcategories:
                action = sub_menu.addAction(format_category_label(sub))
                action.triggered.connect(
                    lambda _checked=False, pid=plan_item_id, c=category, s=sub: self._on_reassign_requested(
                        pid, c, s
                    )
                )

        toggle_label = "Include in plan" if is_skipped else "Skip (keep in place)"
        toggle_action = menu.addAction(toggle_label)
        toggle_action.triggered.connect(
            lambda _checked=False, pid=plan_item_id, sk=is_skipped: self._on_exclude_toggled(pid, sk)
        )
        menu.exec(global_pos)

    def _on_cancel_plan(self) -> None:
        if self._plan is None:
            return
        cancelled = self._plan_service.cancel_plan(self._plan.id)
        self.load_plan(cancelled)
        self.plan_cancelled.emit(cancelled.message or "Plan cancelled. No files were moved.")

    def _on_seal_approved(self) -> None:
        if self._plan is None:
            return
        if self._plan.status != PlanStatus.AWAITING_APPROVAL.value:
            return
        self.apply_requested.emit(self._plan.id)

    @property
    def seal(self) -> SealWidget:
        return self._seal
