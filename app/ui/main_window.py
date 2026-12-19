"""Frameless application shell with custom title bar, Win32 edge resize, StageBar, and ModeStrip."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys

from PySide6.QtCore import QByteArray, QEvent, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.context import AppContext
from app.services.classification_service import AnalysisSummaryDTO
from app.services.scan_service import ScanResultPayload
from app.ui.classification_review import ClassificationReviewScreen
from app.ui.dashboard import DashboardScreen
from app.ui.mode_strip import ModeStrip
from app.ui.organization_preview import OrganizationPreviewScreen
from app.ui.scan_results import ScanResultsScreen
from app.ui.settings import SettingsScreen
from app.ui.stage_bar import StageBar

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

        self._dashboard = DashboardScreen(context.scan_service, context.settings_service, self)
        self._scan_results = ScanResultsScreen(
            context.scan_service, context.classification_service, self
        )
        self._review_screen = ClassificationReviewScreen(
            context.classification_service, context.extraction_service, self
        )
        self._plan_preview = OrganizationPreviewScreen(context.plan_service, self)
        self._settings_screen = SettingsScreen(context.settings_service, self)
        self._history_placeholder = _PlaceholderScreen(
            "History",
            "Session timeline and undo rewind arrive in Milestone 6.",
            self,
        )

        self._stack.addWidget(self._dashboard)
        self._stack.addWidget(self._scan_results)
        self._stack.addWidget(self._review_screen)
        self._stack.addWidget(self._plan_preview)
        self._stack.addWidget(self._history_placeholder)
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

    def _build_title_bar(self) -> QWidget:
        """Build custom title bar widget containing wordmark, StageBar, and window buttons."""
        bar = QWidget(self)
        bar.setObjectName("TitleBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(48)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(24, 0, 12, 0)
        layout.setSpacing(12)

        wordmark = QLabel("ClutterAI", bar)
        wordmark.setObjectName("Wordmark")
        layout.addWidget(wordmark)

        self._stage_bar = StageBar(bar)
        layout.addWidget(self._stage_bar, 1)

        min_btn = QPushButton("—", bar)
        min_btn.setObjectName("WindowControl")
        min_btn.setAccessibleName("Minimize window")
        min_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        min_btn.clicked.connect(self.showMinimized)

        self._max_btn = QPushButton("□", bar)
        self._max_btn.setObjectName("WindowControl")
        self._max_btn.setAccessibleName("Maximize or restore window")
        self._max_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._max_btn.clicked.connect(self._toggle_maximize)

        close_btn = QPushButton("✕", bar)
        close_btn.setObjectName("WindowCloseControl")
        close_btn.setAccessibleName("Close window")
        close_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        close_btn.clicked.connect(self.close)

        layout.addWidget(min_btn)
        layout.addWidget(self._max_btn)
        layout.addWidget(close_btn)
        return bar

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
        self._plan_preview.plan_cancelled.connect(self._on_plan_cancelled)

    def _sync_maximize_glyph(self) -> None:
        """Keep the maximize/restore button glyph synchronized with window state."""
        self._max_btn.setText("❐" if self.isMaximized() else "□")

    def _toggle_maximize(self) -> None:
        """Toggle between maximized and normal window geometry."""
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_maximize_glyph()

    def _on_stage_selected(self, stage: str) -> None:
        if stage == "scan":
            self._show_dashboard()
        elif stage == "review":
            self._open_review()
        elif stage == "plan":
            self._open_plan()
        elif stage in {"history", "settings"}:
            self._open_utility(stage)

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
        self._stage_bar.set_stage_enabled("apply", False)
        self._plan_preview.load_plan(plan)
        self._stage_bar.set_active_stage("plan")
        self._stack.setCurrentWidget(self._plan_preview)
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
            cloud_enabled=self._context.settings.cloud_enabled,
            file_count=plan.stats.total,
        )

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
            self._stack.setCurrentWidget(self._history_placeholder)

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
            else:
                self._active_plan_id = None
                self._stage_bar.set_stage_enabled("plan", False)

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

    def _on_extraction_completed(self, summary: AnalysisSummaryDTO) -> None:
        self._title_progress.hide()
        self._analyzed_session_id = summary.session_id
        self._active_plan_id = None
        self._stage_bar.set_stage_enabled("review", summary.total_files > 0)
        self._stage_bar.set_stage_enabled("plan", False)
        self._stage_bar.set_stage_enabled("apply", False)
        self._mode_strip.set_state(
            "read_only",
            "Read-only. No files have been changed.",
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
