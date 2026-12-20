"""Frameless application shell with custom title bar, Win32 edge resize, StageBar, and ModeStrip."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.context import AppContext
from app.domain.enums import PlanStatus
from app.services.classification_service import AnalysisSummaryDTO
from app.services.execution_service import ExecutionError
from app.services.scan_service import ScanResultPayload
from app.services.undo_service import UndoError
from app.ui.activity_history import ActivityHistoryScreen
from app.ui.classification_review import ClassificationReviewScreen
from app.ui.dashboard import DashboardScreen
from app.ui.execution_progress import ExecutionProgressScreen
from app.ui.mode_strip import ModeStrip
from app.ui.organization_preview import OrganizationPreviewScreen
from app.ui.scan_results import ScanResultsScreen
from app.ui.settings import SettingsScreen
from app.ui.stage_bar import StageBar
from app.ui.theme import get_active_tokens
from app.ui.widgets.icons import make_brand_mark, make_window_glyph_icon

_RESIZE_MARGIN = 6
_WM_NCHITTEST = 0x0084
_HTLEFT = 10
_HTRIGHT = 11
_HTTOP = 12
_HTTOPLEFT = 13
_HTTOPRIGHT = 14
_HTBOTTOM = 15
_HTBOTTOMLEFT = 16
_HTBOTTOMRIGHT = 17


class _WinMSG(ctypes.Structure):
    """Win32 MSG struct layout for WM_NCHITTEST nativeEvent inspection."""

    _fields_ = [
        ("hwnd", ctypes.wintypes.HWND),
        ("message", ctypes.wintypes.UINT),
        ("wParam", ctypes.wintypes.WPARAM),
        ("lParam", ctypes.wintypes.LPARAM),
        ("time", ctypes.wintypes.DWORD),
        ("pt", ctypes.wintypes.POINT),
    ]


class _PlaceholderScreen(QWidget):
    """Calm placeholder shown for non-Sprint-1 utility views like History."""

    def __init__(self, title: str, subtitle: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        heading = QLabel(title, self)
        heading.setObjectName("ScreenTitle")
        desc = QLabel(subtitle, self)
        desc.setObjectName("SoftText")
        layout.addWidget(heading)
        layout.addWidget(desc)
        layout.addStretch(1)


class MainWindow(QMainWindow):
    """Frameless desktop window (min 1100x700) hosting stages, screens, and ModeStrip."""

    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title_bar: QWidget | None = None
        self._context = context

        self.setWindowTitle("ClutterAI")
        self.setMinimumSize(1100, 700)
        self.resize(1200, 780)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)

        shell = QWidget(self)
        shell.setObjectName("MainShell")
        self.setCentralWidget(shell)

        root_layout = QVBoxLayout(shell)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._title_bar = self._build_title_bar()
        self._title_bar.installEventFilter(self)
        root_layout.addWidget(self._title_bar)

        self._title_progress = QProgressBar(self)
        self._title_progress.setObjectName("TitleProgress")
        self._title_progress.setTextVisible(False)
        self._title_progress.setRange(0, 0)
        progress_policy = self._title_progress.sizePolicy()
        progress_policy.setRetainSizeWhenHidden(True)
        self._title_progress.setSizePolicy(progress_policy)
        self._title_progress.hide()
        root_layout.addWidget(self._title_progress)

        self._stack = QStackedWidget(self)
        root_layout.addWidget(self._stack, 1)

        self._analyzed_session_id: int | None = None
        self._active_plan_id: int | None = None
        self._last_op_id: int | None = None
        self._exec_signals = None
        self._exec_token = None
        self._undo_signals = None
        self._undo_token = None
        self._exec_total = 0

        self._dashboard = DashboardScreen(context.scan_service, context.settings_service, self)
        self._scan_results = ScanResultsScreen(
            context.scan_service, context.classification_service, self
        )
        self._review_screen = ClassificationReviewScreen(
            context.classification_service, context.extraction_service, self
        )
        self._plan_preview = OrganizationPreviewScreen(context.plan_service, self)
        self._execution_screen = ExecutionProgressScreen(self)
        self._history_screen = ActivityHistoryScreen(context.history_service, self)
        self._settings_screen = SettingsScreen(context.settings_service, self)

        self._stack.addWidget(self._dashboard)
        self._stack.addWidget(self._scan_results)
        self._stack.addWidget(self._review_screen)
        self._stack.addWidget(self._plan_preview)
        self._stack.addWidget(self._execution_screen)
        self._stack.addWidget(self._history_screen)
        self._stack.addWidget(self._settings_screen)

        self._mode_strip = ModeStrip(self)
        root_layout.addWidget(self._mode_strip)

        self._wire_signals()
        self._dashboard.refresh_sessions()
        self._mode_strip.set_state(
            "read_only",
            cloud_enabled=context.settings.cloud_enabled,
        )
        # Ensure nothing starts focused on initial window display
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if context.history_service.recovery_reports:
            QTimer.singleShot(0, self.show_recovery_prompt_if_needed)

    def _build_title_bar(self) -> QWidget:
        """Build custom title bar widget containing wordmark, StageBar, and window buttons."""
        bar = QWidget(self)
        bar.setObjectName("TitleBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(48)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(24, 0, 12, 0)
        layout.setSpacing(12)

        from PySide6.QtCore import QSize

        self._brand_icon = QLabel(bar)
        self._brand_icon.setFixedSize(22, 22)
        layout.addWidget(self._brand_icon)

        wordmark = QLabel("ClutterAI", bar)
        wordmark.setObjectName("Wordmark")
        layout.addWidget(wordmark)

        self._stage_bar = StageBar(bar)
        layout.addWidget(self._stage_bar, 1)

        self._min_btn = QPushButton("", bar)
        self._min_btn.setObjectName("WindowControl")
        self._min_btn.setAccessibleName("Minimize window")
        self._min_btn.setIconSize(QSize(12, 12))
        self._min_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._min_btn.clicked.connect(self.showMinimized)

        self._max_btn = QPushButton("", bar)
        self._max_btn.setObjectName("WindowControl")
        self._max_btn.setAccessibleName("Maximize or restore window")
        self._max_btn.setIconSize(QSize(12, 12))
        self._max_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._max_btn.clicked.connect(self._toggle_maximize)

        self._close_btn = QPushButton("", bar)
        self._close_btn.setObjectName("WindowCloseControl")
        self._close_btn.setAccessibleName("Close window")
        self._close_btn.setIconSize(QSize(12, 12))
        self._close_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._close_btn.clicked.connect(self.close)

        layout.addWidget(self._min_btn)
        layout.addWidget(self._max_btn)
        layout.addWidget(self._close_btn)
        self._refresh_titlebar_icons()
        return bar

    def _refresh_titlebar_icons(self) -> None:
        tokens = get_active_tokens()
        self._brand_icon.setPixmap(
            make_brand_mark(tokens["primary"], tokens["ink"], tokens["marker"], 22)
        )
        self._min_btn.setIcon(make_window_glyph_icon("minimize", tokens["ink-soft"], 12))
        self._max_btn.setIcon(
            make_window_glyph_icon(
                "restore" if self.isMaximized() else "maximize", tokens["ink-soft"], 12
            )
        )
        self._close_btn.setIcon(make_window_glyph_icon("close", tokens["ink-soft"], 12))

    def _wire_signals(self) -> None:
        self._stage_bar.stage_selected.connect(self._on_stage_selected)
        self._dashboard.folder_chosen.connect(self._start_folder_scan)
        self._dashboard.recent_session_chosen.connect(self._open_existing_session)
        self._dashboard.open_settings_requested.connect(lambda: self._open_utility("settings"))
        self._scan_results.back_to_dashboard.connect(self._show_dashboard)
        self._scan_results.scan_started.connect(self._on_scan_started)
        self._scan_results.scan_completed.connect(self._on_scan_completed)
        self._scan_results.scan_stopped.connect(self._on_scan_stopped)
        self._scan_results.extraction_started.connect(self._on_extraction_started)
        self._scan_results.extraction_completed.connect(self._on_extraction_completed)
        self._scan_results.extraction_stopped.connect(self._on_extraction_stopped)
        self._review_screen.build_plan_requested.connect(self._build_and_open_plan)
        self._settings_screen.theme_changed.connect(self._on_theme_changed)
        self._settings_screen.cloud_settings_changed.connect(self._on_cloud_settings_changed)
        self._plan_preview.plan_cancelled.connect(self._on_plan_cancelled)
        self._plan_preview.apply_requested.connect(self._start_execution)
        self._execution_screen.stop_requested.connect(self._cancel_active_write)
        self._execution_screen.done_clicked.connect(self._show_dashboard)
        self._execution_screen.undo_all_requested.connect(self._start_undo_operation)
        self._execution_screen.view_history_requested.connect(
            lambda: self._open_utility("history")
        )
        self._mode_strip.undo_requested.connect(self._on_mode_strip_undo)
        self._history_screen.undo_operation_requested.connect(self._start_undo_operation)
        self._history_screen.undo_items_requested.connect(self._start_undo_items)

    def _sync_maximize_glyph(self) -> None:
        """Keep the maximize/restore button glyph synchronized with window state."""
        self._refresh_titlebar_icons()

    def _toggle_maximize(self) -> None:
        """Toggle between maximized and normal window geometry."""
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_maximize_glyph()

    def _on_theme_changed(self) -> None:
        self._refresh_titlebar_icons()
        self._dashboard.refresh_sessions()
        self.update()

    def _on_stage_selected(self, stage: str) -> None:
        if self._context.execution_service.is_write_running:
            self._stage_bar.set_active_stage("apply")
            return
        if stage == "scan":
            self._show_dashboard()
        elif stage == "review":
            self._open_review()
        elif stage == "plan":
            self._open_plan()
        elif stage == "apply":
            self._open_apply()
        elif stage in {"history", "settings"}:
            self._open_utility(stage)

    def _open_apply(self) -> None:
        if self._active_plan_id is not None:
            plan = self._context.plan_service.get_plan(self._active_plan_id)
            if plan.status == PlanStatus.AWAITING_APPROVAL.value:
                self._plan_preview.load_plan(plan)
                self._stage_bar.set_active_stage("plan")
                self._stack.setCurrentWidget(self._plan_preview)
                self._plan_preview.seal.setFocus(Qt.FocusReason.TabFocusReason)
                return
        self._stage_bar.set_active_stage("apply")
        self._stack.setCurrentWidget(self._execution_screen)

    def _open_review(self) -> None:
        if self._analyzed_session_id is not None:
            self._review_screen.load_session(self._analyzed_session_id)
        self._stage_bar.set_active_stage("review")
        self._stack.setCurrentWidget(self._review_screen)

    def _open_plan(self) -> None:
        if self._active_plan_id is not None:
            plan = self._context.plan_service.get_plan(self._active_plan_id)
            self._plan_preview.load_plan(plan)
        self._stage_bar.set_active_stage("plan")
        self._stack.setCurrentWidget(self._plan_preview)

    def _build_and_open_plan(self) -> None:
        if self._analyzed_session_id is None:
            return
        plan = self._context.plan_service.build_plan(self._analyzed_session_id)
        self._active_plan_id = plan.id
        self._stage_bar.set_stage_enabled("plan", True)
        self._stage_bar.set_stage_enabled(
            "apply", plan.status == PlanStatus.AWAITING_APPROVAL.value
        )
        self._plan_preview.load_plan(plan)
        self._stage_bar.set_active_stage("plan")
        self._stack.setCurrentWidget(self._plan_preview)
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
            file_count=plan.stats.total,
        )

    def _start_execution(self, plan_id: int) -> None:
        if self._context.execution_service.is_write_running:
            return
        try:
            plan = self._context.plan_service.get_plan(plan_id)
            total = plan.stats.will_move
            self._exec_total = total
            signals, token = self._context.execution_service.approve_and_execute(plan_id)
        except (ExecutionError, Exception) as exc:
            self._mode_strip.set_state(
                "read_only",
                str(exc),
                cloud_enabled=self._context.settings.cloud_enabled,
            )
            return

        self._exec_signals = signals
        self._exec_token = token
        self._execution_screen.show_running(total)
        self._set_nav_locked(True)
        self._stage_bar.set_active_stage("apply")
        self._stack.setCurrentWidget(self._execution_screen)
        self._mode_strip.set_state(
            "writing",
            f"Moving files. Don't close ClutterAI. 0 of {total:,}",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

        signals.progress.connect(self._on_execution_progress)
        signals.finished.connect(self._on_execution_finished)
        signals.cancelled.connect(self._on_execution_cancelled)
        signals.failed.connect(self._on_execution_failed)

    def _cancel_active_write(self) -> None:
        if self._context.undo_service.is_undoing:
            self._context.undo_service.cancel()
        else:
            self._context.execution_service.cancel()

    def _start_resume(self, op_id: int) -> None:
        if self._context.execution_service.is_write_running:
            return
        detail = self._context.history_service.get_operation(op_id)
        remaining = detail.summary.not_started_count if detail is not None else 0
        try:
            signals, token = self._context.execution_service.resume(op_id)
        except ExecutionError as exc:
            self._mode_strip.set_state(
                "read_only",
                str(exc),
                cloud_enabled=self._context.settings.cloud_enabled,
            )
            return

        self._last_op_id = op_id
        self._exec_signals = signals
        self._exec_token = token
        self._exec_total = remaining
        self._execution_screen.show_running(remaining, heading="Resuming file moves")
        self._set_nav_locked(True)
        self._stage_bar.set_active_stage("apply")
        self._stack.setCurrentWidget(self._execution_screen)
        self._mode_strip.set_state(
            "writing",
            f"Moving files. Don't close ClutterAI. 0 of {remaining:,}",
            cloud_enabled=self._context.settings.cloud_enabled,
        )
        signals.progress.connect(self._on_execution_progress)
        signals.finished.connect(self._on_execution_finished)
        signals.cancelled.connect(self._on_execution_cancelled)
        signals.failed.connect(self._on_execution_failed)

    def _on_mode_strip_undo(self) -> None:
        if self._last_op_id is not None:
            self._start_undo_operation(self._last_op_id)

    def _start_undo_operation(self, op_id: int) -> None:
        self._begin_undo(op_id, item_ids=None)

    def _start_undo_items(self, op_id: int, item_ids: list[int]) -> None:
        self._begin_undo(op_id, item_ids=item_ids)

    def _begin_undo(self, op_id: int, item_ids: list[int] | None) -> None:
        if self._context.execution_service.is_write_running:
            return
        detail = self._context.history_service.get_operation(op_id)
        total = (
            len(item_ids)
            if item_ids is not None
            else (detail.summary.eligible_undo_count if detail is not None else 0)
        )
        try:
            if item_ids is None:
                signals, token = self._context.undo_service.undo_operation(op_id)
            else:
                signals, token = self._context.undo_service.undo_items(op_id, item_ids)
        except UndoError as exc:
            self._mode_strip.set_state(
                "read_only",
                str(exc),
                cloud_enabled=self._context.settings.cloud_enabled,
            )
            return

        self._last_op_id = op_id
        self._undo_signals = signals
        self._undo_token = token
        self._execution_screen.show_running(total, heading="Restoring files")
        self._set_nav_locked(True)
        self._stage_bar.set_active_stage("apply")
        self._stack.setCurrentWidget(self._execution_screen)
        self._mode_strip.set_state(
            "writing",
            f"Restoring files. Don't close ClutterAI. 0 of {total:,}",
            cloud_enabled=self._context.settings.cloud_enabled,
        )
        signals.progress.connect(self._on_undo_progress)
        signals.finished.connect(self._on_undo_finished)
        signals.cancelled.connect(self._on_undo_cancelled)
        signals.failed.connect(self._on_undo_failed)

    def _on_undo_progress(self, done: int, total: int, current_file: str) -> None:
        self._execution_screen.update_progress(done, total, current_file)
        self._mode_strip.set_state(
            "writing",
            f"Restoring files. Don't close ClutterAI. {done:,} of {total:,}",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _on_undo_finished(self, result) -> None:
        self._restore_nav_after_execution()
        attention = result.failed_count + result.edited_count + result.conflict_count
        self._execution_screen.show_undo_summary(
            restored_count=result.restored_count,
            attention_count=attention,
            failed_count=result.failed_count,
            remaining_eligible=result.remaining_eligible,
            op_id=result.operation_id,
            stopped=result.cancelled,
        )
        self._mode_strip.set_state(
            "done",
            f"Restored. {result.restored_count:,} files are back where they were. "
            f"{attention:,} need attention.",
            cloud_enabled=self._context.settings.cloud_enabled,
            undo_available=result.remaining_eligible > 0,
        )
        self._history_screen.refresh(select_op_id=result.operation_id)

    def _on_undo_cancelled(self) -> None:
        self._restore_nav_after_execution()
        op_id = self._context.undo_service.last_operation_id
        detail = self._context.history_service.get_operation(op_id) if op_id is not None else None
        if detail is not None:
            s = detail.summary
            attention = s.eligible_undo_count
            self._execution_screen.show_undo_summary(
                restored_count=s.restored_count,
                attention_count=attention,
                failed_count=0,
                remaining_eligible=s.eligible_undo_count,
                op_id=s.id,
                stopped=True,
            )
            self._mode_strip.set_state(
                "done",
                f"Restored. {s.restored_count:,} files are back where they were. "
                f"{attention:,} need attention.",
                cloud_enabled=self._context.settings.cloud_enabled,
                undo_available=s.eligible_undo_count > 0,
            )
            self._history_screen.refresh(select_op_id=s.id)

    def _on_undo_failed(self, error_message: str) -> None:
        self._restore_nav_after_execution()
        self._mode_strip.set_state(
            "read_only",
            error_message,
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _set_nav_locked(self, locked: bool) -> None:
        self._stage_bar.set_stage_enabled("scan", not locked)
        self._stage_bar.set_stage_enabled("review", not locked and self._analyzed_session_id is not None)
        self._stage_bar.set_stage_enabled("plan", not locked and self._active_plan_id is not None)
        self._stage_bar.set_stage_enabled("apply", True)
        self._stage_bar.set_stage_enabled("history", not locked)
        self._stage_bar.set_stage_enabled("settings", not locked)

    def _restore_nav_after_execution(self) -> None:
        self._set_nav_locked(False)

    def _on_execution_progress(self, done: int, total: int, current_file: str) -> None:
        self._execution_screen.update_progress(done, total, current_file)
        self._mode_strip.set_state(
            "writing",
            f"Moving files. Don't close ClutterAI. {done:,} of {total:,}",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _on_execution_finished(self, result) -> None:
        self._last_op_id = result.operation_id
        self._restore_nav_after_execution()
        op = self._context.execution_service.get_operation(result.operation_id)
        if op is not None:
            self._execution_screen.show_summary(op, stopped=False)
            self._mode_strip.set_state(
                "done",
                f"Done. {op.moved_count:,} moved, {op.left_for_review_count:,} left for review.",
                cloud_enabled=self._context.settings.cloud_enabled,
                undo_available=op.moved_count > 0,
            )
            self._history_screen.refresh(select_op_id=op.id)

    def _on_execution_cancelled(self) -> None:
        self._restore_nav_after_execution()
        op_id = self._context.execution_service.last_operation_id
        self._last_op_id = op_id
        op = self._context.execution_service.get_operation(op_id) if op_id is not None else None
        if op is not None:
            self._execution_screen.show_summary(op, stopped=True)
            self._mode_strip.set_state(
                "done",
                f"Stopped. {op.moved_count:,} files moved, {op.not_started_count:,} not touched.",
                cloud_enabled=self._context.settings.cloud_enabled,
                undo_available=op.moved_count > 0,
            )
            self._history_screen.refresh(select_op_id=op.id)

    def _on_execution_failed(self, error_message: str) -> None:
        self._restore_nav_after_execution()
        self._mode_strip.set_state(
            "read_only",
            error_message,
            cloud_enabled=self._context.settings.cloud_enabled,
        )
        if self._active_plan_id is not None:
            plan = self._context.plan_service.get_plan(self._active_plan_id)
            self._plan_preview.load_plan(plan)
            self._stack.setCurrentWidget(self._plan_preview)

    def _on_plan_cancelled(self, message: str) -> None:
        self._active_plan_id = None
        self._stage_bar.set_stage_enabled("plan", False)
        self._stage_bar.set_stage_enabled("apply", False)
        self._mode_strip.set_state(
            "read_only",
            message,
            cloud_enabled=self._context.settings.cloud_enabled,
        )
        self._open_review()

    def _open_utility(self, stage: str) -> None:
        self._stage_bar.set_active_stage(stage)
        if stage == "settings":
            self._settings_screen.refresh_ocr_status()
            self._stack.setCurrentWidget(self._settings_screen)
        elif stage == "history":
            self._history_screen.refresh()
            self._stack.setCurrentWidget(self._history_screen)

    def show_recovery_prompt_if_needed(self) -> None:
        """Show startup recovery modal if CrashRecovery reconciled an interrupted operation."""
        report = self._context.history_service.latest_recovery_report
        if report is None:
            return
        self._context.history_service.clear_recovery_reports()

        box = QMessageBox(self)
        box.setWindowTitle("ClutterAI recovery")
        box.setText(report.message)
        resume_btn = box.addButton("Resume", QMessageBox.ButtonRole.AcceptRole)
        undo_btn = box.addButton("Undo what moved", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Leave as is", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(resume_btn)
        box.exec()

        clicked = box.clickedButton()
        if clicked is resume_btn:
            self._start_resume(report.operation_id)
        elif clicked is undo_btn:
            self._start_undo_operation(report.operation_id)
        else:
            self._history_screen.refresh(select_op_id=report.operation_id)

    def _show_dashboard(self) -> None:
        self._stage_bar.set_active_stage("scan")
        self._dashboard.refresh_sessions()
        self._stack.setCurrentWidget(self._dashboard)

    def _start_folder_scan(self, folder_path: str) -> None:
        self._stage_bar.set_active_stage("scan")
        self._stack.setCurrentWidget(self._scan_results)
        self._scan_results.begin_scan(folder_path)

    def _open_existing_session(self, session_id: int) -> None:
        self._stage_bar.set_active_stage("scan")
        self._stack.setCurrentWidget(self._scan_results)
        self._scan_results.load_session(session_id)
        counts = self._context.classification_service.get_counts(session_id)
        has_classifications = (
            counts.get("confident", 0) + counts.get("worth_a_look", 0) + counts.get("needs_review", 0)
        ) > 0
        if has_classifications:
            self._analyzed_session_id = session_id
            self._stage_bar.set_stage_enabled("review", True)
            existing_plan = self._context.plan_service.get_latest_plan_for_session(session_id)
            if existing_plan is not None:
                self._active_plan_id = existing_plan.id
                self._stage_bar.set_stage_enabled("plan", True)
                self._stage_bar.set_stage_enabled(
                    "apply", existing_plan.status == PlanStatus.AWAITING_APPROVAL.value
                )
            else:
                self._active_plan_id = None
                self._stage_bar.set_stage_enabled("plan", False)
                self._stage_bar.set_stage_enabled("apply", False)

    def _on_scan_started(self) -> None:
        self._title_progress.show()
        self._mode_strip.set_state(
            "read_only",
            "Read-only. Scanning folder without modifying files.",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _on_scan_completed(self, payload: ScanResultPayload) -> None:
        self._title_progress.hide()
        self._dashboard.refresh_sessions()
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
            file_count=payload.total_files,
        )

    def _on_scan_stopped(self) -> None:
        self._title_progress.hide()
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _on_extraction_started(self) -> None:
        self._title_progress.show()
        self._mode_strip.set_state(
            "read_only",
            "Read-only. Reading documents on this PC.",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def _on_cloud_settings_changed(self, cloud_enabled: bool) -> None:
        self._mode_strip.set_state(
            self._mode_strip.mode,
            self._mode_strip.status_text,
            cloud_enabled=cloud_enabled,
        )

    def _on_extraction_completed(self, summary: AnalysisSummaryDTO) -> None:
        self._title_progress.hide()
        self._analyzed_session_id = summary.session_id
        self._active_plan_id = None
        self._stage_bar.set_stage_enabled("review", summary.total_files > 0)
        self._stage_bar.set_stage_enabled("plan", False)
        self._stage_bar.set_stage_enabled("apply", False)
        self._mode_strip.set_state(
            "read_only",
            summary.cloud_notice or "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
            file_count=summary.total_files,
        )

    def _on_extraction_stopped(self) -> None:
        self._title_progress.hide()
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        """Confirm before closing if any file operation (execute/resume/undo) is running."""
        if self._context.execution_service.is_write_running:
            box = QMessageBox(self)
            box.setWindowTitle("Files are being moved")
            box.setText("Files are being moved. Stop and close?")
            stop_btn = box.addButton("Stop", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Keep running", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(stop_btn)
            box.exec()
            if box.clickedButton() is stop_btn:
                self._cancel_active_write()
                self._context.job_runner.wait_for_done(10000)
                event.accept()
            else:
                event.ignore()
            return
        super().closeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        """Update window controls when maximized/restored externally or via double-click."""
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_maximize_glyph()
        super().changeEvent(event)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        """Handle title bar double-click maximize and system window move on drag."""
        title_bar = self._title_bar
        if title_bar is None or watched is not title_bar:
            return super().eventFilter(watched, event)

        if event.type() == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self._toggle_maximize()
                return True
        elif event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            if (event.buttons() & Qt.MouseButton.LeftButton) and not self.isMaximized():
                handle = self.windowHandle()
                if handle is not None and handle.startSystemMove():
                    return True
        return super().eventFilter(watched, event)

    def _hit_test_nchittest(self, msg: _WinMSG) -> int | None:
        """Return Win32 HT* border code if cursor is within scaled resize margin."""
        if self.isMaximized():
            return None

        rect = ctypes.wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(msg.hwnd, ctypes.byref(rect)):
            return None

        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        border = max(1, round(_RESIZE_MARGIN * self.devicePixelRatioF()))

        on_left = rect.left <= x < rect.left + border
        on_right = rect.right - border <= x < rect.right
        on_top = rect.top <= y < rect.top + border
        on_bottom = rect.bottom - border <= y < rect.bottom

        if on_top and on_left:
            return _HTTOPLEFT
        if on_top and on_right:
            return _HTTOPRIGHT
        if on_bottom and on_left:
            return _HTBOTTOMLEFT
        if on_bottom and on_right:
            return _HTBOTTOMRIGHT
        if on_left:
            return _HTLEFT
        if on_right:
            return _HTRIGHT
        if on_top:
            return _HTTOP
        if on_bottom:
            return _HTBOTTOM
        return None

    def nativeEvent(self, eventType: QByteArray | bytes, message: int) -> tuple[bool, int]:
        """Handle Windows WM_NCHITTEST for frameless edge resize and native cursor feedback."""
        if sys.platform == "win32" and eventType == b"windows_generic_MSG":
            msg = _WinMSG.from_address(int(message))
            if msg.message == _WM_NCHITTEST:
                hit = self._hit_test_nchittest(msg)
                if hit is not None:
                    return True, hit
        return super().nativeEvent(eventType, message)

    @property
    def stage_bar(self) -> StageBar:
        return self._stage_bar

    @property
    def mode_strip(self) -> ModeStrip:
        return self._mode_strip
