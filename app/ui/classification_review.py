"""Two-pane master/detail classification review screen (Design.md 6.3, services only)."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.domain.categories import format_category_label, iter_menu_categories
from app.services.classification_service import ClassificationService, ReviewItemDTO
from app.services.extraction_service import ExtractionService
from app.ui.widgets.confidence_mark import ConfidenceMarkWidget, confidence_band_label
from app.ui.widgets.document_row_delegate import (
    ROLE_CATEGORY,
    ROLE_CONFIDENCE,
    ROLE_IS_REVIEWED,
    ROLE_NEEDS_REVIEW,
    ROLE_SENSITIVE,
    ROLE_SUBCATEGORY,
    DocumentRowDelegate,
)
from app.ui.widgets.index_tab import IndexTabWidget
from app.ui.widgets.lock_badge import LockBadgeWidget

_REVIEW_COLUMNS: tuple[str, ...] = ("Document", "Category", "Confidence", "Privacy", "Review")

_FILTER_OPTIONS: tuple[tuple[str, str], ...] = (
    ("All", "all"),
    ("Confident", "confident"),
    ("Worth a look", "worth_a_look"),
    ("Needs review", "needs_review"),
    ("Couldn't read", "failed"),
)


class ReviewTableModel(QAbstractTableModel):
    """Virtualizable table model backed by ReviewItemDTO records."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[ReviewItemDTO] = []

    def set_items(self, items: list[ReviewItemDTO]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def item_at(self, row: int) -> ReviewItemDTO | None:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def update_item(self, updated: ReviewItemDTO) -> None:
        for idx, item in enumerate(self._items):
            if item.file_id == updated.file_id:
                self._items[idx] = updated
                top_left = self.index(idx, 0)
                bottom_right = self.index(idx, self.columnCount() - 1)
                self.dataChanged.emit(top_left, bottom_right)
                return

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_REVIEW_COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(_REVIEW_COLUMNS):
                return _REVIEW_COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        item = self._items[index.row()]
        col = index.column()
        is_needs_review = item.confidence_band in {"needs_review", "failed"}

        if role == ROLE_NEEDS_REVIEW:
            return is_needs_review
        if role == ROLE_CATEGORY and col == 1:
            return item.category
        if role == ROLE_SUBCATEGORY and col == 1:
            return item.subcategory
        if role == ROLE_CONFIDENCE and col == 2:
            return item.confidence
        if role == ROLE_SENSITIVE and col == 3:
            return item.sensitive
        if role == ROLE_IS_REVIEWED:
            return item.is_reviewed

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return item.filename
            if col == 1:
                return format_category_label(item.category)
            if col == 2:
                return confidence_band_label(item.confidence, needs_review=is_needs_review)
            if col == 3:
                return "Stays on PC" if item.sensitive else ""
            if col == 4:
                if item.source == "manual":
                    return "Set by you"
                return "Accepted" if item.is_reviewed else "Pending"

        if role == Qt.ItemDataRole.UserRole:
            if col == 0:
                return item.filename.lower()
            if col == 1:
                return item.category.lower()
            if col == 2:
                return item.confidence
            if col == 3:
                return 1 if item.sensitive else 0
            if col == 4:
                return item.confidence_band

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 2:
                label = confidence_band_label(item.confidence, needs_review=is_needs_review)
                return f"{label} ({item.confidence:.0%})"
            if col == 3 and item.sensitive:
                return "Sensitive document: stays on this PC"
            return item.reason

        return None


class ReviewFilterProxyModel(QSortFilterProxyModel):
    """Filters ReviewTableModel items by confidence/status bucket."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._band_filter = "all"
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def set_band_filter(self, band: str) -> None:
        self.beginFilterChange()
        self._band_filter = band or "all"
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        if self._band_filter == "all":
            return True
        idx = self.sourceModel().index(source_row, 4, source_parent)
        band = str(self.sourceModel().data(idx, Qt.ItemDataRole.UserRole) or "")
        if self._band_filter == "needs_review":
            return band in {"needs_review", "failed"}
        return band == self._band_filter


class ClassificationReviewScreen(QWidget):
    """Master/detail review screen with keyboard-first flow and on-demand previews."""

    review_updated = Signal()
    build_plan_requested = Signal()

    def __init__(
        self,
        classification_service: ClassificationService,
        extraction_service: ExtractionService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._classification_service = classification_service
        self._extraction_service = extraction_service
        self._session_id: int | None = None
        self._selected_file_id: int | None = None
        self._preview_visible = True

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Review documents", self)
        title.setObjectName("ScreenTitle")
        self._counts_label = QLabel("No analyzed session loaded.", self)
        self._counts_label.setObjectName("SoftText")
        title_col.addWidget(title)
        title_col.addWidget(self._counts_label)

        self._accept_all_btn = QPushButton("Accept all 0 confident files", self)
        self._accept_all_btn.setObjectName("PrimaryButton")
        self._accept_all_btn.setAccessibleName("Accept all confident files")
        self._accept_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._accept_all_btn.clicked.connect(self._on_accept_all_confident)
        self._accept_all_btn.setEnabled(False)

        self._build_plan_btn = QPushButton("Build plan", self)
        self._build_plan_btn.setObjectName("PrimaryButton")
        self._build_plan_btn.setAccessibleName("Build organization plan")
        self._build_plan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._build_plan_btn.clicked.connect(self.build_plan_requested.emit)
        self._build_plan_btn.setEnabled(False)

        header.addLayout(title_col, 1)
        header.addWidget(self._accept_all_btn)
        header.addWidget(self._build_plan_btn)
        root.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        root.addWidget(splitter, 1)

        # Left pane: filter + virtualized document table
        left_pane = QWidget(splitter)
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(10)

        filter_row = QHBoxLayout()
        filter_label = QLabel("Filter:", left_pane)
        filter_label.setObjectName("SoftText")
        self._filter_combo = QComboBox(left_pane)
        self._filter_combo.setAccessibleName("Review filter")
        for label, key in _FILTER_OPTIONS:
            self._filter_combo.addItem(label, userData=key)
        self._filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_row.addWidget(filter_label)
        filter_row.addWidget(self._filter_combo, 1)
        left_layout.addLayout(filter_row)

        self._table_model = ReviewTableModel(left_pane)
        self._proxy_model = ReviewFilterProxyModel(left_pane)
        self._proxy_model.setSourceModel(self._table_model)

        self._table_view = QTableView(left_pane)
        self._table_view.setModel(self._proxy_model)
        self._table_view.setItemDelegate(DocumentRowDelegate(row_height=44, parent=self._table_view))
        self._table_view.setSortingEnabled(True)
        self._table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self._table_view.setAlternatingRowColors(False)
        self._table_view.setShowGrid(False)
        self._table_view.verticalHeader().setVisible(False)
        self._table_view.verticalHeader().setDefaultSectionSize(44)
        self._table_view.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table_view.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self._table_view.setColumnWidth(1, 130)
        self._table_view.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._table_view.setColumnWidth(2, 40)
        self._table_view.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table_view.setColumnWidth(3, 36)
        self._table_view.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table_view.setAccessibleName("Classification review list")
        self._table_view.selectionModel().currentRowChanged.connect(self._on_current_row_changed)
        left_layout.addWidget(self._table_view, 1)

        # Right pane: document preview + classification detail + actions
        right_panel = QFrame(splitter)
        right_panel.setObjectName("SurfacePanel")
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(20, 20, 20, 20)
        right_layout.setSpacing(12)

        detail_top = QHBoxLayout()
        self._detail_filename = QLabel("Select a document", right_panel)
        self._detail_filename.setStyleSheet("font-weight: 600; font-size: 16px;")
        self._detail_filename.setWordWrap(True)
        self._confidence_mark = ConfidenceMarkWidget(right_panel)
        self._lock_badge = LockBadgeWidget(right_panel)
        self._lock_badge.hide()

        detail_top.addWidget(self._detail_filename, 1)
        detail_top.addWidget(self._confidence_mark)
        detail_top.addWidget(self._lock_badge)
        right_layout.addLayout(detail_top)

        self._preview_container = QFrame(right_panel)
        self._preview_container.setObjectName("SurfacePanel")
        preview_layout = QVBoxLayout(self._preview_container)
        preview_layout.setContentsMargins(12, 12, 12, 12)
        preview_layout.setSpacing(8)

        self._preview_image_scroll = QScrollArea(self._preview_container)
        self._preview_image_scroll.setWidgetResizable(True)
        self._preview_image_label = QLabel(self._preview_image_scroll)
        self._preview_image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_image_scroll.setWidget(self._preview_image_label)
        self._preview_image_scroll.hide()

        self._preview_text = QTextEdit(self._preview_container)
        self._preview_text.setReadOnly(True)
        self._preview_text.setMinimumHeight(180)
        self._preview_text.setAccessibleName("Document text excerpt preview")

        preview_layout.addWidget(self._preview_image_scroll, 1)
        preview_layout.addWidget(self._preview_text, 1)
        right_layout.addWidget(self._preview_container, 1)

        looks_row = QHBoxLayout()
        looks_row.setSpacing(10)
        self._looks_like_label = QLabel("Looks like:", right_panel)
        self._looks_like_label.setWordWrap(True)
        self._index_tab = IndexTabWidget(parent=right_panel)
        looks_row.addWidget(self._index_tab)
        looks_row.addWidget(self._looks_like_label, 1)
        right_layout.addLayout(looks_row)

        self._because_label = QLabel("", right_panel)
        self._because_label.setObjectName("SoftText")
        self._because_label.setWordWrap(True)
        right_layout.addWidget(self._because_label)

        self._source_label = QLabel("Matched on this PC", right_panel)
        self._source_label.setObjectName("SoftText")
        right_layout.addWidget(self._source_label)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)
        self._accept_btn = QPushButton("Accept", right_panel)
        self._accept_btn.setObjectName("PrimaryButton")
        self._accept_btn.setAccessibleName("Accept classification")
        self._accept_btn.clicked.connect(self._on_accept_current)

        self._change_btn = QPushButton("Change category", right_panel)
        self._change_btn.setObjectName("SecondaryButton")
        self._change_btn.setAccessibleName("Change category")
        self._change_btn.clicked.connect(self._open_category_menu)

        self._toggle_preview_btn = QPushButton("Hide preview", right_panel)
        self._toggle_preview_btn.setObjectName("TertiaryButton")
        self._toggle_preview_btn.clicked.connect(self._toggle_preview)

        actions_row.addWidget(self._accept_btn)
        actions_row.addWidget(self._change_btn)
        actions_row.addStretch(1)
        actions_row.addWidget(self._toggle_preview_btn)
        right_layout.addLayout(actions_row)

        splitter.addWidget(left_pane)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 5)

        self._setup_shortcuts()

    def _setup_shortcuts(self) -> None:
        accept_enter = QShortcut(QKeySequence(Qt.Key.Key_Return), self)
        accept_enter.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        accept_enter.activated.connect(self._on_accept_current)

        change_cat = QShortcut(QKeySequence(Qt.Key.Key_C), self)
        change_cat.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        change_cat.activated.connect(self._open_category_menu)

        toggle_prev = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        toggle_prev.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        toggle_prev.activated.connect(self._toggle_preview)

    def load_session(self, session_id: int) -> None:
        """Load current classifications and counts for `session_id` via ClassificationService."""
        self._session_id = session_id
        items = self._classification_service.list_items(session_id)
        self._table_model.set_items(items)
        self._refresh_counts()

        if self._proxy_model.rowCount() > 0:
            self._table_view.selectRow(0)
            self._show_item_details(self._get_selected_item())
        else:
            self._selected_file_id = None
            self._detail_filename.setText("No documents to review")
            self._preview_text.clear()

    def _refresh_counts(self) -> None:
        if self._session_id is None:
            return
        counts = self._classification_service.get_counts(self._session_id)
        confident_n = counts.get("confident", 0)
        worth_n = counts.get("worth_a_look", 0)
        review_n = counts.get("needs_review", 0)
        failed_n = counts.get("failed", 0)

        self._counts_label.setText(
            f"Confident: {confident_n:,}  |  Worth a look: {worth_n:,}  |  "
            f"Needs review: {review_n:,}  |  Couldn't read: {failed_n:,}"
        )
        self._accept_all_btn.setText(f"Accept all {confident_n:,} confident files")
        self._accept_all_btn.setEnabled(confident_n > 0)
        self._build_plan_btn.setEnabled(counts.get("all", 0) > 0)

        filter_counts = {
            "all": counts.get("all", 0),
            "confident": confident_n,
            "worth_a_look": worth_n,
            "needs_review": review_n,
            "failed": failed_n,
        }
        for idx in range(self._filter_combo.count()):
            key = str(self._filter_combo.itemData(idx))
            base_label = dict((k, lbl) for lbl, k in _FILTER_OPTIONS)[key]
            self._filter_combo.setItemText(idx, f"{base_label} ({filter_counts.get(key, 0):,})")

    def _get_selected_item(self) -> ReviewItemDTO | None:
        current = self._table_view.currentIndex()
        if not current.isValid():
            return None
        source_idx = self._proxy_model.mapToSource(current)
        return self._table_model.item_at(source_idx.row())

    def _on_filter_changed(self, index: int) -> None:
        band = str(self._filter_combo.itemData(index) or "all")
        self._proxy_model.set_band_filter(band)
        if self._proxy_model.rowCount() > 0:
            self._table_view.selectRow(0)
            self._show_item_details(self._get_selected_item())

    def _on_current_row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            return
        source_idx = self._proxy_model.mapToSource(current)
        item = self._table_model.item_at(source_idx.row())
        self._show_item_details(item)

    def _show_item_details(self, item: ReviewItemDTO | None) -> None:
        if item is None:
            self._selected_file_id = None
            return
        self._selected_file_id = item.file_id
        is_nr = item.confidence_band in {"needs_review", "failed"}

        self._detail_filename.setText(item.filename)
        self._confidence_mark.set_confidence(item.confidence, needs_review=is_nr)
        self._lock_badge.setVisible(item.sensitive)
        self._index_tab.set_category(item.category, item.subcategory)

        cat_label = format_category_label(item.category)
        sub_label = format_category_label(item.subcategory)
        self._looks_like_label.setText(
            f"Looks like: {cat_label} > {sub_label} > {item.document_type}"
        )
        self._because_label.setText(f"Because: {item.reason}")
        if item.source == "manual":
            source_text = "Set by you"
        elif item.source == "ai":
            source_text = "Checked with Groq"
        else:
            source_text = "Matched on this PC"
        self._source_label.setText(source_text)
        self._accept_btn.setText("Accepted" if item.is_reviewed else "Accept")
        self._load_preview(item.file_id)

    def _load_preview(self, file_id: int) -> None:
        if not self._preview_visible:
            return
        try:
            preview = self._extraction_service.get_preview(file_id)
        except Exception:
            self._preview_image_scroll.hide()
            self._preview_text.setPlainText("Preview unavailable.")
            self._preview_text.show()
            return

        if preview.thumbnail_png:
            pixmap = QPixmap()
            if pixmap.loadFromData(preview.thumbnail_png, "PNG"):
                self._preview_image_label.setPixmap(pixmap)
                self._preview_image_scroll.show()
            else:
                self._preview_image_scroll.hide()
        else:
            self._preview_image_scroll.hide()

        if preview.text_excerpt:
            self._preview_text.setPlainText(preview.text_excerpt)
            self._preview_text.show()
        elif preview.warning:
            self._preview_text.setPlainText(preview.warning)
            self._preview_text.show()
        else:
            self._preview_text.setPlainText("No text excerpt available.")
            self._preview_text.show()

    def _toggle_preview(self) -> None:
        self._preview_visible = not self._preview_visible
        self._preview_container.setVisible(self._preview_visible)
        self._toggle_preview_btn.setText("Hide preview" if self._preview_visible else "Show preview")
        if self._preview_visible and self._selected_file_id is not None:
            self._load_preview(self._selected_file_id)

    def _on_accept_current(self) -> None:
        item = self._get_selected_item()
        if item is None:
            return
        if self._classification_service.accept(item.file_id):
            updated = ReviewItemDTO(
                file_id=item.file_id,
                filename=item.filename,
                extension=item.extension,
                size_bytes=item.size_bytes,
                modified_at=item.modified_at,
                original_path=item.original_path,
                extraction_status=item.extraction_status,
                extraction_error=item.extraction_error,
                used_ocr=item.used_ocr,
                category=item.category,
                subcategory=item.subcategory,
                document_type=item.document_type,
                confidence=item.confidence,
                confidence_band=item.confidence_band,
                source=item.source,
                suggested_filename=item.suggested_filename,
                reason=item.reason,
                sensitive=item.sensitive,
                is_reviewed=True,
            )
            self._table_model.update_item(updated)
            self._show_item_details(updated)
            self._refresh_counts()
            self.review_updated.emit()

    def _on_accept_all_confident(self) -> None:
        if self._session_id is None:
            return
        self._classification_service.accept_all_confident(self._session_id)
        self.load_session(self._session_id)
        self.review_updated.emit()

    def _open_category_menu(self) -> None:
        item = self._get_selected_item()
        if item is None:
            return
        menu = QMenu(self)
        for category, subcategories in iter_menu_categories():
            if category == "Other" and subcategories == ("Needs_Review",):
                action = menu.addAction("Needs Review")
                action.triggered.connect(
                    lambda _checked=False, fid=item.file_id: self._apply_category(
                        fid, "Other", "Needs_Review"
                    )
                )
                continue
            sub_menu = menu.addMenu(format_category_label(category))
            for sub in subcategories:
                action = sub_menu.addAction(format_category_label(sub))
                action.triggered.connect(
                    lambda _checked=False, fid=item.file_id, c=category, s=sub: self._apply_category(
                        fid, c, s
                    )
                )
        menu.exec(self._change_btn.mapToGlobal(self._change_btn.rect().bottomLeft()))

    def _apply_category(self, file_id: int, category: str, subcategory: str) -> None:
        updated = self._classification_service.set_category(file_id, category, subcategory)
        self._table_model.update_item(updated)
        self._show_item_details(updated)
        self._refresh_counts()
        self.review_updated.emit()
