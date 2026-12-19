"""Calm single-purpose file execution progress and completion view (Design.md 6.5)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.execution_service import OperationDTO


class ExecutionProgressScreen(QWidget):
    """Displays live file move/undo progress, Stop control, summary, and Undo all button."""

    stop_requested = Signal()
    done_clicked = Signal()
    undo_all_requested = Signal(int)  # operation_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_op_id: int | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)

        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        self._running_page = self._build_running_page()
        self._summary_page = self._build_summary_page()
        self._stack.addWidget(self._running_page)
        self._stack.addWidget(self._summary_page)

    def _build_running_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(14)

        self._running_heading = QLabel("Moving files", page)
        self._running_heading.setObjectName("SoftText")
        self._running_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._counter_label = QLabel("0 of 0", page)
        self._counter_label.setObjectName("HeroCount")
        self._counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._counter_label.setAccessibleName("Execution progress counter")

        self._current_file_label = QLabel("", page)
        self._current_file_label.setObjectName("MonoPath")
        self._current_file_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._stop_btn = QPushButton("Stop", page)
        self._stop_btn.setObjectName("SecondaryButton")
        self._stop_btn.setAccessibleName("Stop moving files")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.clicked.connect(self._on_stop_clicked)

        layout.addWidget(self._running_heading)
        layout.addWidget(self._counter_label)
        layout.addWidget(self._current_file_label)
        layout.addSpacing(8)
        layout.addWidget(self._stop_btn, 0, Qt.AlignmentFlag.AlignCenter)
        return page

    def _build_stat_box(self, title: str) -> tuple[QFrame, QLabel, QLabel]:
        frame = QFrame(self)
        frame.setObjectName("SurfacePanel")
        col = QVBoxLayout(frame)
        col.setContentsMargins(20, 16, 20, 16)
        col.setSpacing(4)
        num = QLabel("0", frame)
        num.setObjectName("HeroCount")
        lbl = QLabel(title, frame)
        lbl.setObjectName("SoftText")
        col.addWidget(num)
        col.addWidget(lbl)
        return frame, num, lbl

    def _build_summary_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        self._summary_title = QLabel("Plan applied.", page)
        self._summary_title.setObjectName("ScreenTitle")
        layout.addWidget(self._summary_title)

        self._summary_subtitle = QLabel("", page)
        self._summary_subtitle.setObjectName("SoftText")
        self._summary_subtitle.setWordWrap(True)
        layout.addWidget(self._summary_subtitle)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(16)
        moved_box, self._moved_num, self._moved_lbl = self._build_stat_box("Moved")
        review_box, self._review_num, self._review_lbl = self._build_stat_box("Left for review")
        failed_box, self._failed_num, self._failed_lbl = self._build_stat_box("Failed")
        stats_row.addWidget(moved_box)
        stats_row.addWidget(review_box)
        stats_row.addWidget(failed_box)
        stats_row.addStretch(1)
        layout.addLayout(stats_row)

        self._failures_heading = QLabel("Files that could not be moved", page)
        self._failures_heading.setStyleSheet("font-weight: 600; font-size: 15px;")
        self._failures_heading.hide()
        layout.addWidget(self._failures_heading)

        self._failures_table = QTableWidget(0, 2, page)
        self._failures_table.setHorizontalHeaderLabels(["File", "What happened"])
        self._failures_table.verticalHeader().setVisible(False)
        self._failures_table.setShowGrid(False)
        self._failures_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._failures_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self._failures_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self._failures_table.setAccessibleName("Failed files table")
        self._failures_table.hide()
        layout.addWidget(self._failures_table, 1)

        footer = QHBoxLayout()
        self._undo_btn = QPushButton("Undo all", page)
        self._undo_btn.setObjectName("SecondaryButton")
        self._undo_btn.setAccessibleName("Undo all moved files")
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.clicked.connect(self._on_undo_clicked)
        self._undo_btn.hide()

        self._done_btn = QPushButton("Back to home", page)
        self._done_btn.setObjectName("PrimaryButton")
        self._done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._done_btn.clicked.connect(self.done_clicked.emit)
        footer.addWidget(self._undo_btn)
        footer.addStretch(1)
        footer.addWidget(self._done_btn)
        layout.addLayout(footer)
        return page

    def show_running(self, total: int, *, heading: str = "Moving files") -> None:
        """Reset and display the live execution or undo progress view."""
        self._running_heading.setText(heading)
        self._counter_label.setText(f"0 of {total:,}")
        self._current_file_label.setText("Preparing…")
        self._stop_btn.setEnabled(True)
        self._stack.setCurrentWidget(self._running_page)

    def update_progress(self, done: int, total: int, current_file: str) -> None:
        """Update the live counter and mono current-file line."""
        self._counter_label.setText(f"{done:,} of {total:,}")
        self._current_file_label.setText(current_file)

    def show_summary(self, op: OperationDTO, *, stopped: bool = False) -> None:
        """Display the completion or stopped summary view with three numbers, failures, and Undo all."""
        self._current_op_id = op.id
        self._moved_lbl.setText("Moved")
        self._review_lbl.setText("Left for review")
        self._failed_lbl.setText("Failed")
        self._moved_num.setText(f"{op.moved_count:,}")
        self._review_num.setText(f"{op.left_for_review_count:,}")
        self._failed_num.setText(f"{op.failed_count:,}")

        self._undo_btn.setVisible(op.moved_count > 0)
        self._undo_btn.setEnabled(op.moved_count > 0)

        if stopped:
            self._summary_title.setText("Stopped.")
            self._summary_subtitle.setText(
                f"Stopped. {op.moved_count:,} files moved, {op.not_started_count:,} not touched."
            )
        elif op.failed_count > 0 and op.moved_count == 0:
            self._summary_title.setText("No files were moved.")
            self._summary_subtitle.setText(
                "Every item failed to move. Review the errors below."
            )
        elif op.failed_count > 0:
            self._summary_title.setText("Plan partially applied.")
            self._summary_subtitle.setText(
                f"{op.moved_count:,} moved, {op.failed_count:,} could not be moved."
            )
        else:
            self._summary_title.setText("Plan applied.")
            self._summary_subtitle.setText(
                f"{op.moved_count:,} moved, {op.left_for_review_count:,} left for review."
            )

        failures = op.failures
        if failures:
            self._failures_table.setRowCount(len(failures))
            for row_idx, item in enumerate(failures):
                self._failures_table.setItem(
                    row_idx, 0, QTableWidgetItem(Path(item.source_path).name)
                )
                self._failures_table.setItem(
                    row_idx, 1, QTableWidgetItem(item.error_message or "Unknown error.")
                )
            self._failures_heading.show()
            self._failures_table.show()
        else:
            self._failures_table.setRowCount(0)
            self._failures_heading.hide()
            self._failures_table.hide()

        self._stack.setCurrentWidget(self._summary_page)

    def show_undo_summary(
        self,
        *,
        restored_count: int,
        attention_count: int,
        failed_count: int,
        remaining_eligible: int,
        op_id: int,
        stopped: bool = False,
    ) -> None:
        """Display post-undo summary matching Design.md 6.6 / 7 copy."""
        self._current_op_id = op_id
        self._moved_lbl.setText("Restored")
        self._review_lbl.setText("Need attention")
        self._failed_lbl.setText("Failed")
        self._moved_num.setText(f"{restored_count:,}")
        self._review_num.setText(f"{attention_count:,}")
        self._failed_num.setText(f"{failed_count:,}")

        self._summary_title.setText("Undo stopped." if stopped else "Restored.")
        self._summary_subtitle.setText(
            f"Restored. {restored_count:,} files are back where they were. "
            f"{attention_count:,} need attention."
        )
        self._undo_btn.setVisible(remaining_eligible > 0)
        self._undo_btn.setEnabled(remaining_eligible > 0)
        self._failures_table.setRowCount(0)
        self._failures_heading.hide()
        self._failures_table.hide()
        self._stack.setCurrentWidget(self._summary_page)

    def _on_stop_clicked(self) -> None:
        self._stop_btn.setEnabled(False)
        self._current_file_label.setText("Finishing current file…")
        self.stop_requested.emit()

    def _on_undo_clicked(self) -> None:
        if self._current_op_id is not None:
            self.undo_all_requested.emit(self._current_op_id)

    @property
    def undo_button(self) -> QPushButton:
        return self._undo_btn
