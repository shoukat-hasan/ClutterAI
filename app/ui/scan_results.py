"""Scan progress, Read documents step, and virtualized sortable/filterable results table."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobSignals
from app.services.classification_service import AnalysisSummaryDTO, ClassificationError, ClassificationService
from app.services.scan_service import ScannedFileItem, ScanError, ScanResultPayload, ScanService
from app.ui.widgets.document_row_delegate import DocumentRowDelegate
from app.ui.widgets.scan_dial import ScanDialWidget

_COLUMNS: tuple[str, ...] = ("Name", "Type", "Size", "Modified", "Reading")

_STATUS_LABELS: dict[str, str] = {
    "discovered": "Not read",
    "pending": "Pending…",
    "ok": "Read",
    "ocr": "Read with OCR",
    "no_text": "No text",
    "skipped": "Skipped",
    "failed": "Couldn't read",
}

_STATUS_FILTER_ORDER: tuple[str, ...] = ("ok", "ocr", "no_text", "skipped", "failed")


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def _error_tooltip_for_item(row: ScannedFileItem) -> str:
    """Map extraction error_code to Design.md section 7 user-facing copy."""
    code = row.extraction_error
    if not code:
        return row.original_path
    if code == "password_protected":
        return "Can't read this PDF. It's password protected. It will go to Needs review."
    if code == "ocr_unavailable":
        return "Scanned documents need Tesseract. Install it, then rescan."
    if code == "corrupt":
        return f"Couldn't read {row.filename}. Other files were not affected."
    if code == "no_text":
        return "No readable text found."
    if code == "empty":
        return "This file is empty."
    if code == "cloud_only":
        return "Stored in OneDrive and not downloaded. ClutterAI did not open it."
    if code == "too_large":
        return "This file exceeds the maximum reading size limit."
    return f"Couldn't read {row.filename}. Other files were not affected."


class ScanFileTableModel(QAbstractTableModel):
    """Virtualizable table model backed by ScannedFileItem DTOs."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[ScannedFileItem] = []

    def set_items(self, items: list[ScannedFileItem]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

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
        row = self._items[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.filename
            if col == 1:
                return row.extension.lstrip(".").upper() or "FILE"
            if col == 2:
                return _format_size(row.size_bytes)
            if col == 3:
                return row.modified_at.strftime("%Y-%m-%d %H:%M")
            if col == 4:
                return _STATUS_LABELS.get(row.extraction_status, row.extraction_status.capitalize())

        if role == Qt.ItemDataRole.UserRole:
            if col == 0:
                return row.filename.lower()
            if col == 1:
                return row.extension.lower()
            if col == 2:
                return row.size_bytes
            if col == 3:
                return row.modified_at.timestamp()
            if col == 4:
                return row.extraction_status

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 4 and row.extraction_error:
                return _error_tooltip_for_item(row)
            return row.original_path

        if role == Qt.ItemDataRole.TextAlignmentRole and col == 2:
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)

        return None


class ScanFilterProxyModel(QSortFilterProxyModel):
    """Filters table rows by extension or extraction status and sorts using UserRole."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filter_kind: str | None = None  # "ext" | "status" | None
        self._filter_value: str | None = None
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def set_extension_filter(self, extension: str | None) -> None:
        """Filter rows to a single lowercase extension, or clear if None."""
        self.set_filter("ext" if extension else None, extension.lower() if extension else None)

    def set_status_filter(self, status: str | None) -> None:
        """Filter rows to a single extraction_status value, or clear if None."""
        self.set_filter("status" if status else None, status)

    def set_filter(self, kind: str | None, value: str | None) -> None:
        """Apply extension or status filter using Qt 6 beginFilterChange/endFilterChange."""
        self.beginFilterChange()
        self._filter_kind = kind if value else None
        self._filter_value = value
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        if not self._filter_kind or not self._filter_value:
            return True
        col = 1 if self._filter_kind == "ext" else 4
        idx = self.sourceModel().index(source_row, col, source_parent)
        cell_val = self.sourceModel().data(idx, Qt.ItemDataRole.UserRole)
        return cell_val == self._filter_value


class ScanResultsScreen(QWidget):
    """Displays scan progress, Read documents extraction step, and results table."""

    back_to_dashboard = Signal()
    scan_started = Signal()
    scan_completed = Signal(object)  # ScanResultPayload
    scan_stopped = Signal()
    extraction_started = Signal()
    extraction_completed = Signal(object)  # AnalysisSummaryDTO
    extraction_stopped = Signal()

    def __init__(
        self,
        scan_service: ScanService,
        classification_service: ClassificationService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._scan_service = scan_service
        self._classification_service = classification_service
        self._current_session_id: int | None = None
        self._current_skipped_count = 0
        self._current_skipped_projects = 0
        self._current_skipped_reasons: dict[str, int] = {}
        self._current_unsupported_files = 0
        self._current_top_unsupported_extensions: tuple[tuple[str, int], ...] = ()
        self._active_signals: JobSignals | None = None
        self._active_token: CancelToken | None = None
        self._extract_signals: JobSignals | None = None
        self._extract_token: CancelToken | None = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 24, 24, 24)
        root_layout.setSpacing(16)

        # Header row
        header = QHBoxLayout()
        self._title_label = QLabel("Scan results", self)
        self._title_label.setObjectName("ScreenTitle")
        self._folder_label = QLabel("", self)
        self._folder_label.setObjectName("MonoPath")

        self._unsupported_note_label = QLabel("", self)
        self._unsupported_note_label.setObjectName("SoftText")
        self._unsupported_note_label.setAccessibleName("Unsupported files skipped note")
        self._unsupported_note_label.hide()

        self._read_docs_btn = QPushButton("Read documents", self)
        self._read_docs_btn.setObjectName("PrimaryButton")
        self._read_docs_btn.setAccessibleName("Read documents")
        self._read_docs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._read_docs_btn.clicked.connect(self._start_extraction)
        self._read_docs_btn.hide()

        self._back_btn = QPushButton("Scan another folder", self)
        self._back_btn.setObjectName("SecondaryButton")
        self._back_btn.clicked.connect(self.back_to_dashboard.emit)

        header_text = QVBoxLayout()
        header_text.setSpacing(2)
        header_text.addWidget(self._title_label)
        header_text.addWidget(self._folder_label)
        header_text.addWidget(self._unsupported_note_label)
        header.addLayout(header_text, 1)
        header.addWidget(self._read_docs_btn)
        header.addWidget(self._back_btn)
        root_layout.addLayout(header)

        self._view_stack = QStackedWidget(self)
        root_layout.addWidget(self._view_stack, 1)

        self._progress_page = self._build_progress_page()
        self._view_stack.addWidget(self._progress_page)

        self._results_page = self._build_results_page()
        self._view_stack.addWidget(self._results_page)

        self._empty_page = self._build_empty_page()
        self._view_stack.addWidget(self._empty_page)

    def _build_progress_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(14)

        self._scan_dial = ScanDialWidget(page)
        layout.addWidget(self._scan_dial, 0, Qt.AlignmentFlag.AlignCenter)

        # Kept in sync (hidden) for screen readers / compatibility
        self._live_count_label = QLabel("0", page)
        self._live_count_label.setAccessibleName("Supported documents found count")
        self._live_count_label.hide()

        self._live_item_label = QLabel("Scanning…", page)
        self._live_item_label.setObjectName("PathPill")
        self._live_item_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._live_item_label.setMaximumWidth(620)
        layout.addWidget(self._live_item_label, 0, Qt.AlignmentFlag.AlignCenter)

        self._live_ext_row = QHBoxLayout()
        self._live_ext_row.setSpacing(8)
        self._live_ext_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._live_ext_counts: Counter[str] = Counter()
        layout.addLayout(self._live_ext_row)

        cancel_btn = QPushButton("Cancel", page)
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self._cancel_active_scan)

        layout.addSpacing(4)
        layout.addWidget(cancel_btn, 0, Qt.AlignmentFlag.AlignCenter)
        return page

    def _clear_live_ext_chips(self) -> None:
        self._live_ext_counts.clear()
        while self._live_ext_row.count():
            item = self._live_ext_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _update_live_ext_chips(self, current_item: str) -> None:
        ext = Path(current_item).suffix.lower()
        if not ext:
            return
        self._live_ext_counts[ext] += 1
        while self._live_ext_row.count():
            item = self._live_ext_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for e, c in self._live_ext_counts.most_common(5):
            chip = QLabel(f"{e.lstrip('.').upper()}  {c:,}", self._progress_page)
            chip.setObjectName("ExtChip")
            chip.setFixedHeight(26)
            self._live_ext_row.addWidget(chip)

    def _build_results_page(self) -> QWidget:
        page = QWidget(self)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        # Inline extraction progress bar (visible only while reading documents)
        self._extract_bar = QFrame(page)
        self._extract_bar.setObjectName("SurfacePanel")
        extract_layout = QHBoxLayout(self._extract_bar)
        extract_layout.setContentsMargins(16, 10, 16, 10)
        extract_layout.setSpacing(12)

        self._extract_progress_label = QLabel("Reading documents…", self._extract_bar)
        self._extract_file_label = QLabel("", self._extract_bar)
        self._extract_file_label.setObjectName("MonoPath")
        self._extract_cancel_btn = QPushButton("Cancel", self._extract_bar)
        self._extract_cancel_btn.setObjectName("SecondaryButton")
        self._extract_cancel_btn.clicked.connect(self._cancel_active_extraction)

        extract_layout.addWidget(self._extract_progress_label)
        extract_layout.addWidget(self._extract_file_label, 1)
        extract_layout.addWidget(self._extract_cancel_btn)
        self._extract_bar.hide()
        outer.addWidget(self._extract_bar)

        # Summary line above the results split
        self._summary_label = QLabel("", page)
        self._summary_label.setObjectName("SoftText")
        self._summary_label.hide()
        outer.addWidget(self._summary_label)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)

        # Left filter rail
        rail_col = QVBoxLayout()
        rail_col.setSpacing(8)

        self._filter_rail = QListWidget(page)
        self._filter_rail.setObjectName("FilterRail")
        self._filter_rail.setFixedWidth(210)
        self._filter_rail.setAccessibleName("File type and reading filter rail")
        self._filter_rail.currentItemChanged.connect(self._on_filter_changed)
        rail_col.addWidget(self._filter_rail, 1)

        self._skipped_label = QLabel("Skipped: 0", page)
        self._skipped_label.setObjectName("SoftText")
        self._skipped_label.setWordWrap(True)
        rail_col.addWidget(self._skipped_label)

        self._skipped_projects_label = QLabel("", page)
        self._skipped_projects_label.setObjectName("SoftText")
        self._skipped_projects_label.setWordWrap(True)
        self._skipped_projects_label.setToolTip(
            "Looks like a software project. Moving files out could break it."
        )
        self._skipped_projects_label.hide()
        rail_col.addWidget(self._skipped_projects_label)
        body.addLayout(rail_col)

        # Right virtualized results table
        self._table_model = ScanFileTableModel(page)
        self._proxy_model = ScanFilterProxyModel(page)
        self._proxy_model.setSourceModel(self._table_model)

        self._table_view = QTableView(page)
        self._table_view.setModel(self._proxy_model)
        self._table_view.setItemDelegate(DocumentRowDelegate(row_height=44, parent=self._table_view))
        self._table_view.setSortingEnabled(True)
        self._table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table_view.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self._table_view.setAlternatingRowColors(False)
        self._table_view.setShowGrid(False)
        self._table_view.verticalHeader().setVisible(False)
        self._table_view.verticalHeader().setDefaultSectionSize(44)
        self._table_view.horizontalHeader().setStretchLastSection(False)
        self._table_view.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table_view.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._table_view.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table_view.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table_view.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table_view.setAccessibleName("Scanned documents table")

        body.addWidget(self._table_view, 1)
        outer.addLayout(body, 1)
        return page

    def _build_empty_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)

        self._empty_title_label = QLabel("", page)
        self._empty_title_label.setStyleSheet("font-weight: 600; font-size: 20px;")
        self._empty_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title_label.setWordWrap(True)
        self._empty_title_label.setMaximumWidth(520)

        self._empty_label = QLabel(
            "No supported documents here. ClutterAI reads PDF, Word, Excel, PowerPoint, text, CSV and document images.",
            page,
        )
        self._empty_label.setObjectName("SoftText")
        self._empty_label.setWordWrap(True)
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setMaximumWidth(520)

        self._empty_ext_label = QLabel("", page)
        self._empty_ext_label.setObjectName("MonoPath")
        self._empty_ext_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_ext_label.setWordWrap(True)
        self._empty_ext_label.setMaximumWidth(520)
        self._empty_ext_label.hide()

        layout.addWidget(self._empty_title_label)
        layout.addWidget(self._empty_label)
        layout.addWidget(self._empty_ext_label)
        return page

    def _show_empty_state(
        self,
        *,
        title: str = "",
        body: str,
        extensions_line: str = "",
    ) -> None:
        self._empty_title_label.setText(title)
        self._empty_title_label.setVisible(bool(title))
        self._empty_label.setText(body)
        self._empty_ext_label.setText(extensions_line)
        self._empty_ext_label.setVisible(bool(extensions_line))
        self._unsupported_note_label.hide()
        self._view_stack.setCurrentWidget(self._empty_page)

    def begin_scan(self, folder_path: str) -> None:
        """Start scanning `folder_path` asynchronously and show live progress."""
        self._current_session_id = None
        self._title_label.setText("Scanning folder")
        self._folder_label.setText(folder_path)
        self._live_count_label.setText("0")
        self._scan_dial.set_count(0)
        self._scan_dial.start()
        self._clear_live_ext_chips()
        self._live_item_label.setText("Starting…")
        self._read_docs_btn.hide()
        self._extract_bar.hide()
        self._back_btn.setEnabled(False)
        self._view_stack.setCurrentWidget(self._progress_page)
        self.scan_started.emit()

        try:
            signals, token = self._scan_service.start_scan(folder_path)
        except ScanError as exc:
            self._back_btn.setEnabled(True)
            self._show_empty_state(body=str(exc))
            self.scan_stopped.emit()
            return

        self._active_signals = signals
        self._active_token = token
        signals.progress.connect(self._on_progress)
        signals.finished.connect(self._on_finished)
        signals.failed.connect(self._on_failed)
        signals.cancelled.connect(self._on_cancelled)

    def load_session(self, session_id: int) -> None:
        """Load an already-completed scan session from SQLite into the results table."""
        summary = self._scan_service.get_session_summary(session_id)
        if summary is None:
            self._current_session_id = None
            self._read_docs_btn.hide()
            self._show_empty_state(body="No supported documents here.")
            return

        self._current_session_id = session_id
        self._current_skipped_count = summary.skipped_files
        self._current_skipped_projects = summary.skipped_projects
        self._current_skipped_reasons = {}
        self._current_unsupported_files = 0
        self._current_top_unsupported_extensions = ()
        self._title_label.setText(f"Scan results: {Path(summary.root_path).name or summary.root_path}")
        self._folder_label.setText(summary.root_path)
        items = self._scan_service.list_files(session_id)
        self._populate_results(
            items,
            skipped_count=summary.skipped_files,
            skipped_projects=summary.skipped_projects,
            skipped_reasons={},
            total_entries_seen=(summary.total_files + summary.skipped_files + summary.skipped_projects),
        )

    def _cancel_active_scan(self) -> None:
        self._scan_service.cancel()

    def _on_progress(self, done: int, _total: int, current_item: str) -> None:
        self._live_count_label.setText(f"{done:,}")
        self._scan_dial.set_count(done)
        self._live_item_label.setText(current_item)
        self._update_live_ext_chips(current_item)

    def _on_finished(self, payload: ScanResultPayload) -> None:
        self._scan_dial.stop()
        self._back_btn.setEnabled(True)
        self._current_session_id = payload.session_id
        self._current_skipped_count = payload.skipped_files
        self._current_skipped_projects = payload.skipped_projects
        self._current_skipped_reasons = payload.skipped_reasons
        self._current_unsupported_files = payload.unsupported_files
        self._current_top_unsupported_extensions = payload.top_unsupported_extensions
        self._title_label.setText(f"Scan results: {Path(payload.root_path).name or payload.root_path}")
        items = self._scan_service.list_files(payload.session_id)
        self._populate_results(
            items,
            skipped_count=payload.skipped_files,
            skipped_projects=payload.skipped_projects,
            skipped_reasons=payload.skipped_reasons,
            total_entries_seen=payload.total_entries_seen,
            unsupported_files=payload.unsupported_files,
            top_unsupported_extensions=payload.top_unsupported_extensions,
        )
        self.scan_completed.emit(payload)

    def _on_failed(self, error_message: str) -> None:
        self._scan_dial.stop()
        self._back_btn.setEnabled(True)
        self._read_docs_btn.hide()
        self._title_label.setText("Scan could not finish")
        self._show_empty_state(body=error_message)
        self.scan_stopped.emit()

    def _on_cancelled(self) -> None:
        self._scan_dial.stop()
        self._back_btn.setEnabled(True)
        self._read_docs_btn.hide()
        self._title_label.setText("Scan cancelled")
        self._show_empty_state(body="Scan cancelled. No files were changed.")
        self.scan_stopped.emit()

    def _start_extraction(self) -> None:
        if self._current_session_id is None:
            return
        self._read_docs_btn.setEnabled(False)
        self._back_btn.setEnabled(False)
        self._extract_progress_label.setText("Reading documents…")
        self._extract_file_label.setText("Starting…")
        self._extract_bar.show()
        self.extraction_started.emit()

        try:
            signals, token = self._classification_service.analyze_session(self._current_session_id)
        except ClassificationError as exc:
            self._extract_bar.hide()
            self._read_docs_btn.setEnabled(True)
            self._back_btn.setEnabled(True)
            self._summary_label.setText(str(exc))
            self._summary_label.show()
            self.extraction_stopped.emit()
            return

        self._extract_signals = signals
        self._extract_token = token
        signals.progress.connect(self._on_extraction_progress)
        signals.finished.connect(self._on_extraction_finished)
        signals.failed.connect(self._on_extraction_failed)
        signals.cancelled.connect(self._on_extraction_cancelled)

    def _cancel_active_extraction(self) -> None:
        self._classification_service.cancel()

    def _on_extraction_progress(self, done: int, total: int, current_item: str) -> None:
        self._extract_progress_label.setText(f"Reading {done:,} of {total:,}")
        self._extract_file_label.setText(current_item)

    def _on_extraction_finished(self, summary: AnalysisSummaryDTO) -> None:
        self._extract_bar.hide()
        self._read_docs_btn.setEnabled(True)
        self._back_btn.setEnabled(True)
        if self._current_session_id is not None:
            items = self._scan_service.list_files(self._current_session_id)
            self._populate_results(
                items,
                skipped_count=self._current_skipped_count,
                skipped_projects=self._current_skipped_projects,
                skipped_reasons=self._current_skipped_reasons,
                unsupported_files=self._current_unsupported_files,
                top_unsupported_extensions=self._current_top_unsupported_extensions,
            )
        self.extraction_completed.emit(summary)

    def _on_extraction_failed(self, error_message: str) -> None:
        self._extract_bar.hide()
        self._read_docs_btn.setEnabled(True)
        self._back_btn.setEnabled(True)
        self._summary_label.setText(error_message)
        self._summary_label.show()
        self.extraction_stopped.emit()

    def _on_extraction_cancelled(self) -> None:
        self._extract_bar.hide()
        self._read_docs_btn.setEnabled(True)
        self._back_btn.setEnabled(True)
        if self._current_session_id is not None:
            items = self._scan_service.list_files(self._current_session_id)
            self._populate_results(
                items,
                skipped_count=self._current_skipped_count,
                skipped_projects=self._current_skipped_projects,
                skipped_reasons=self._current_skipped_reasons,
                unsupported_files=self._current_unsupported_files,
                top_unsupported_extensions=self._current_top_unsupported_extensions,
            )
        self.extraction_stopped.emit()

    def _update_summary_line(self, items: list[ScannedFileItem]) -> None:
        status_counts = Counter(item.extraction_status for item in items)
        parts: list[str] = []
        for status_key in _STATUS_FILTER_ORDER:
            count = status_counts.get(status_key, 0)
            if count > 0:
                parts.append(f"{_STATUS_LABELS[status_key]}: {count:,}")
        if parts:
            self._summary_label.setText(", ".join(parts))
            self._summary_label.show()
        else:
            self._summary_label.hide()

    def _populate_results(
        self,
        items: list[ScannedFileItem],
        *,
        skipped_count: int,
        skipped_projects: int = 0,
        skipped_reasons: dict[str, int],
        total_entries_seen: int = 0,
        unsupported_files: int = 0,
        top_unsupported_extensions: tuple[tuple[str, int], ...] = (),
    ) -> None:
        self._table_model.set_items(items)
        self._proxy_model.set_filter(None, None)

        if not items:
            self._read_docs_btn.hide()
            self._summary_label.hide()
            if total_entries_seen == 0 and skipped_count == 0 and skipped_projects == 0:
                self._show_empty_state(
                    title="This folder is empty.",
                    body="Nothing to organise here. Pick another folder.",
                )
            elif unsupported_files > 0:
                noun = "file" if unsupported_files == 1 else "files"
                ext_text = ", ".join(
                    f"{ext if ext else '(no extension)'} {count:,}"
                    for ext, count in top_unsupported_extensions[:3]
                )
                self._show_empty_state(
                    title=f"{unsupported_files:,} {noun} here, but none are types ClutterAI reads.",
                    body="ClutterAI reads PDF, Word, Excel, PowerPoint, text, CSV and document images.",
                    extensions_line=ext_text,
                )
            else:
                self._show_empty_state(
                    body=(
                        "No supported documents here. ClutterAI reads PDF, Word, Excel, "
                        "PowerPoint, text, CSV and document images."
                    ),
                )
            return

        self._read_docs_btn.setEnabled(True)
        self._read_docs_btn.show()
        self._update_summary_line(items)

        self._filter_rail.blockSignals(True)
        self._filter_rail.clear()

        all_item = QListWidgetItem(f"All  {len(items):,}")
        all_item.setData(Qt.ItemDataRole.UserRole, (None, None))
        self._filter_rail.addItem(all_item)

        ext_counts = Counter(item.extension.lower() for item in items)
        for ext, count in sorted(ext_counts.items(), key=lambda pair: (-pair[1], pair[0])):
            label = f"{ext.lstrip('.').upper() or 'FILE'}  {count:,}"
            list_item = QListWidgetItem(label)
            list_item.setData(Qt.ItemDataRole.UserRole, ("ext", ext))
            self._filter_rail.addItem(list_item)

        status_counts = Counter(item.extraction_status for item in items)
        for status_key in _STATUS_FILTER_ORDER:
            count = status_counts.get(status_key, 0)
            if count > 0:
                list_item = QListWidgetItem(f"{_STATUS_LABELS[status_key]}  {count:,}")
                list_item.setData(Qt.ItemDataRole.UserRole, ("status", status_key))
                self._filter_rail.addItem(list_item)

        self._filter_rail.setCurrentRow(0)
        self._filter_rail.blockSignals(False)

        if skipped_reasons:
            reason_parts = ", ".join(f"{k}: {v}" for k, v in sorted(skipped_reasons.items()))
            self._skipped_label.setText(f"Skipped {skipped_count:,} ({reason_parts})")
        else:
            self._skipped_label.setText(f"Skipped {skipped_count:,}")

        if skipped_projects > 0:
            noun = "folder" if skipped_projects == 1 else "folders"
            self._skipped_projects_label.setText(
                f"Skipped {skipped_projects:,} software project {noun}"
            )
            self._skipped_projects_label.show()
        else:
            self._skipped_projects_label.clear()
            self._skipped_projects_label.hide()

        if unsupported_files > 0:
            noun = "file" if unsupported_files == 1 else "files"
            ext_parts = ", ".join(
                f"{ext} {count:,}"
                for ext, count in top_unsupported_extensions[:3]
            )
            suffix = f" ({ext_parts})" if ext_parts else ""
            self._unsupported_note_label.setText(
                f"{unsupported_files:,} unsupported {noun} skipped{suffix}"
            )
            self._unsupported_note_label.show()
        else:
            self._unsupported_note_label.clear()
            self._unsupported_note_label.hide()

        self._view_stack.setCurrentWidget(self._results_page)

    def _on_filter_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        data = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or len(data) != 2:
            self._proxy_model.set_filter(None, None)
            return
        kind, value = data
        self._proxy_model.set_filter(kind, value)
