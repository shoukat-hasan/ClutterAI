"""Sculptural file execution progress and completion sheet (Design.md 6.5)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.execution_service import OperationDTO
from app.ui.theme import get_active_tokens

_MAX_PREVIEW_ROWS = 6


class _StatusMedallion(QWidget):
    """56px sculptural QPainter badge summarizing completion, stop, or failure."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tone: str = "ok"  # "ok" | "partial" | "stopped" | "danger" | "restored"
        self.setFixedSize(68, 68)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.update()

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        if self._tone in {"ok", "restored"}:
            accent = QColor(tokens["ok"] if self._tone == "ok" else tokens["primary"])
        elif self._tone == "danger":
            accent = QColor(tokens["danger"])
        else:
            accent = QColor(tokens["primary"])

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        halo = QRadialGradient(QPointF(cx, cy), 33.0)
        glow = QColor(accent)
        glow.setAlpha(68)
        halo.setColorAt(0.0, glow)
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), 33.0, 33.0)

        fill = QColor(accent)
        fill.setAlpha(28)
        p.setBrush(fill)
        p.setPen(QPen(accent, 1.8))
        p.drawEllipse(QPointF(cx, cy), 22.0, 22.0)

        pen = QPen(accent, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if self._tone == "ok":
            path = QPainterPath()
            path.moveTo(cx - 8.5, cy + 0.5)
            path.lineTo(cx - 2.5, cy + 6.5)
            path.lineTo(cx + 9.0, cy - 6.0)
            p.drawPath(path)
        elif self._tone == "restored":
            arc_rect = QRectF(cx - 8.5, cy - 8.5, 17.0, 17.0)
            p.drawArc(arc_rect, 55 * 16, 255 * 16)
            arrow = QPainterPath()
            arrow.moveTo(cx - 3.2, cy - 11.2)
            arrow.lineTo(cx - 6.0, cy - 7.0)
            arrow.lineTo(cx - 1.0, cy - 6.0)
            p.drawPath(arrow)
        elif self._tone == "danger":
            p.drawLine(QPointF(cx - 6.5, cy - 6.5), QPointF(cx + 6.5, cy + 6.5))
            p.drawLine(QPointF(cx + 6.5, cy - 6.5), QPointF(cx - 6.5, cy + 6.5))
        elif self._tone == "stopped":
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(cx - 6.0, cy - 6.0, 12.0, 12.0), 2.5, 2.5)
        else:
            p.drawLine(QPointF(cx, cy - 7.5), QPointF(cx, cy + 2.0))
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy + 7.2), 1.6, 1.6)


class _ProgressRing(QWidget):
    """Calm circular progress ring painted with theme tokens (no idle bounce)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ratio: float = 0.0
        self.setFixedSize(116, 116)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_progress(self, done: int, total: int) -> None:
        self._ratio = max(0.0, min(1.0, done / total)) if total > 0 else 0.0
        self.update()

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(12.0, 12.0, self.width() - 24.0, self.height() - 24.0)

        track_pen = QPen(QColor(tokens["line"]), 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(track_pen)
        p.drawEllipse(rect)

        if self._ratio > 0.0:
            prog_pen = QPen(
                QColor(tokens["primary"]),
                7.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
            p.setPen(prog_pen)
            p.drawArc(rect, 90 * 16, int(-self._ratio * 360 * 16))

        pct_text = f"{int(round(self._ratio * 100))}%"
        f = p.font()
        f.setPointSize(16)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(tokens["ink"]))
        p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), pct_text)


class _AccentDot(QWidget):
    """Tiny colored status dot used inside stat card headers."""

    def __init__(self, role: str = "primary", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._role = role
        self.setFixedSize(10, 10)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_role(self, role: str) -> None:
        self._role = role
        self.update()

    def paintEvent(self, _event) -> None:
        tokens = get_active_tokens()
        color_hex = tokens.get(self._role, tokens["primary"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color_hex))
        p.drawEllipse(QPointF(5.0, 5.0), 4.2, 4.2)


def _short_dest_label(dest_path: str) -> str:
    """Return a readable relative folder after ClutterAI_Organized, or parent folder name."""
    parts = Path(dest_path).parts
    for idx, part in enumerate(parts):
        if part.lower() == "clutterai_organized" and idx + 1 < len(parts) - 1:
            return "\\".join(parts[idx + 1 : -1])
    parent = Path(dest_path).parent.name
    return parent or dest_path


class ExecutionProgressScreen(QWidget):
    """Displays live file move/undo progress, balanced summary sheet, preview, and Undo all."""

    stop_requested = Signal()
    done_clicked = Signal()
    undo_all_requested = Signal(int)  # operation_id
    view_history_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_op_id: int | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(0)

        self._stack = QStackedWidget(self)
        root.addWidget(self._stack, 1)

        self._running_page = self._build_running_page()
        self._summary_page = self._build_summary_page()
        self._stack.addWidget(self._running_page)
        self._stack.addWidget(self._summary_page)

    def _build_running_page(self) -> QWidget:
        page = QWidget(self)
        outer = QVBoxLayout(page)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame(page)
        card.setObjectName("SurfacePanel")
        card.setMaximumWidth(520)
        card.setMinimumWidth(420)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(36, 36, 36, 32)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._progress_ring = _ProgressRing(card)
        layout.addWidget(self._progress_ring, 0, Qt.AlignmentFlag.AlignCenter)

        self._running_heading = QLabel("Moving files", card)
        self._running_heading.setObjectName("SectionEyebrow")
        self._running_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._counter_label = QLabel("0 of 0", card)
        self._counter_label.setObjectName("HeroCount")
        self._counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._counter_label.setAccessibleName("Execution progress counter")

        self._current_file_label = QLabel("", card)
        self._current_file_label.setObjectName("PathPill")
        self._current_file_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._current_file_label.setWordWrap(False)

        self._running_note = QLabel("Files are moved safely and never overwritten.", card)
        self._running_note.setObjectName("SoftText")
        self._running_note.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._stop_btn = QPushButton("Stop", card)
        self._stop_btn.setObjectName("SecondaryButton")
        self._stop_btn.setAccessibleName("Stop moving files")
        self._stop_btn.setMinimumWidth(116)
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.clicked.connect(self._on_stop_clicked)

        layout.addWidget(self._running_heading)
        layout.addWidget(self._counter_label)
        layout.addWidget(self._current_file_label, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._running_note)
        layout.addSpacing(8)
        layout.addWidget(self._stop_btn, 0, Qt.AlignmentFlag.AlignCenter)

        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
        return page

    def _build_stat_box(
        self, title: str, dot_role: str
    ) -> tuple[QFrame, QLabel, QLabel, _AccentDot]:
        frame = QFrame(self)
        frame.setObjectName("SurfacePanel")
        frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        frame.setFixedHeight(108)
        col = QVBoxLayout(frame)
        col.setContentsMargins(22, 18, 22, 18)
        col.setSpacing(6)

        num = QLabel("0", frame)
        num.setObjectName("HeroCount")
        col.addWidget(num)

        cap_row = QHBoxLayout()
        cap_row.setContentsMargins(0, 0, 0, 0)
        cap_row.setSpacing(7)
        dot = _AccentDot(dot_role, frame)
        lbl = QLabel(title, frame)
        lbl.setObjectName("SoftText")
        cap_row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        cap_row.addWidget(lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        cap_row.addStretch(1)
        col.addLayout(cap_row)
        return frame, num, lbl, dot

    def _build_summary_page(self) -> QWidget:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        host = QWidget(scroll)
        host_layout = QHBoxLayout(host)
        host_layout.setContentsMargins(16, 20, 16, 20)
        host_layout.addStretch(1)

        column = QWidget(host)
        column.setMaximumWidth(820)
        column.setMinimumWidth(520)
        column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)

        layout.addStretch(1)

        # Header block with medallion badge
        header_row = QHBoxLayout()
        header_row.setSpacing(16)
        self._medallion = _StatusMedallion(column)
        header_row.addWidget(self._medallion, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self._summary_title = QLabel("Plan applied.", column)
        self._summary_title.setObjectName("ScreenTitle")
        self._summary_subtitle = QLabel("", column)
        self._summary_subtitle.setObjectName("SoftText")
        self._summary_subtitle.setWordWrap(True)
        title_col.addWidget(self._summary_title)
        title_col.addWidget(self._summary_subtitle)
        header_row.addLayout(title_col, 1)
        layout.addLayout(header_row)

        # Equal-width 3-column KPI grid (fixed compact height, zero vertical bloat)
        stats_row = QHBoxLayout()
        stats_row.setSpacing(14)
        moved_box, self._moved_num, self._moved_lbl, self._moved_dot = self._build_stat_box(
            "Moved", "ok"
        )
        review_box, self._review_num, self._review_lbl, self._review_dot = self._build_stat_box(
            "Left for review", "marker"
        )
        failed_box, self._failed_num, self._failed_lbl, self._failed_dot = self._build_stat_box(
            "Failed", "line"
        )
        stats_row.addWidget(moved_box, 1)
        stats_row.addWidget(review_box, 1)
        stats_row.addWidget(failed_box, 1)
        layout.addLayout(stats_row)

        # Compact destination summary card (fills Apply cleanly with real moved files)
        self._moved_card = QFrame(column)
        self._moved_card.setObjectName("SurfacePanel")
        moved_card_layout = QVBoxLayout(self._moved_card)
        moved_card_layout.setContentsMargins(20, 16, 20, 16)
        moved_card_layout.setSpacing(10)

        mc_hdr = QHBoxLayout()
        mc_title = QLabel("Moved files", self._moved_card)
        mc_title.setStyleSheet("font-weight: 600; font-size: 14px;")
        self._moved_card_meta = QLabel("", self._moved_card)
        self._moved_card_meta.setObjectName("SoftText")
        mc_hdr.addWidget(mc_title)
        mc_hdr.addStretch(1)
        mc_hdr.addWidget(self._moved_card_meta)
        moved_card_layout.addLayout(mc_hdr)

        self._moved_list_layout = QVBoxLayout()
        self._moved_list_layout.setSpacing(6)
        moved_card_layout.addLayout(self._moved_list_layout)
        self._moved_card.hide()
        layout.addWidget(self._moved_card)

        # Failures panel (shown only when failures exist)
        self._failures_card = QFrame(column)
        self._failures_card.setObjectName("SurfacePanel")
        fc_layout = QVBoxLayout(self._failures_card)
        fc_layout.setContentsMargins(20, 16, 20, 16)
        fc_layout.setSpacing(10)

        self._failures_heading = QLabel("Files that could not be moved", self._failures_card)
        self._failures_heading.setStyleSheet("font-weight: 600; font-size: 14px;")
        fc_layout.addWidget(self._failures_heading)

        self._failures_table = QTableWidget(0, 2, self._failures_card)
        self._failures_table.setHorizontalHeaderLabels(["File", "What happened"])
        self._failures_table.verticalHeader().setVisible(False)
        self._failures_table.setShowGrid(False)
        self._failures_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._failures_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._failures_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self._failures_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self._failures_table.setMinimumHeight(110)
        self._failures_table.setMaximumHeight(260)
        self._failures_table.setAccessibleName("Failed files table")
        fc_layout.addWidget(self._failures_table)

        self._failures_heading.hide()
        self._failures_table.hide()
        self._failures_card.hide()
        layout.addWidget(self._failures_card)

        # Balanced action row directly anchored under the cards
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self._undo_btn = QPushButton("Undo all", column)
        self._undo_btn.setObjectName("SecondaryButton")
        self._undo_btn.setAccessibleName("Undo all moved files")
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.clicked.connect(self._on_undo_clicked)
        self._undo_btn.hide()

        self._history_btn = QPushButton("View in History", column)
        self._history_btn.setObjectName("TertiaryButton")
        self._history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._history_btn.clicked.connect(self.view_history_requested.emit)

        self._done_btn = QPushButton("Back to home", column)
        self._done_btn.setObjectName("PrimaryButton")
        self._done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._done_btn.clicked.connect(self.done_clicked.emit)

        footer.addWidget(self._undo_btn)
        footer.addWidget(self._history_btn)
        footer.addStretch(1)
        footer.addWidget(self._done_btn)
        layout.addLayout(footer)

        layout.addStretch(2)

        host_layout.addWidget(column, 2)
        host_layout.addStretch(1)
        scroll.setWidget(host)
        return scroll

    def _clear_moved_list(self) -> None:
        while self._moved_list_layout.count():
            child = self._moved_list_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _populate_moved_preview(self, op: OperationDTO) -> None:
        self._clear_moved_list()
        moved_items = [it for it in op.items if it.status == "done"]
        if not moved_items:
            self._moved_card.hide()
            return

        shown = moved_items[:_MAX_PREVIEW_ROWS]
        remaining = len(moved_items) - len(shown)
        if remaining > 0:
            self._moved_card_meta.setText(f"Showing {len(shown)} of {len(moved_items):,}")
        else:
            self._moved_card_meta.setText(f"{len(moved_items):,} total")

        for item in shown:
            row_w = QWidget(self._moved_card)
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 2, 0, 2)
            row_l.setSpacing(10)

            name_lbl = QLabel(Path(item.source_path).name, row_w)
            name_lbl.setStyleSheet("font-weight: 500;")
            arrow_lbl = QLabel("→", row_w)
            arrow_lbl.setObjectName("SoftText")
            dest_lbl = QLabel(_short_dest_label(item.destination_path), row_w)
            dest_lbl.setObjectName("PathPill")

            row_l.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            row_l.addStretch(1)
            row_l.addWidget(arrow_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            row_l.addWidget(dest_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
            self._moved_list_layout.addWidget(row_w)

        if remaining > 0:
            more_lbl = QLabel(f"+{remaining:,} more files recorded in History", self._moved_card)
            more_lbl.setObjectName("SoftText")
            self._moved_list_layout.addWidget(more_lbl)

        self._moved_card.show()

    def show_running(self, total: int, *, heading: str = "Moving files") -> None:
        """Reset and display the live execution or undo progress view."""
        self._running_heading.setText(heading)
        self._counter_label.setText(f"0 of {total:,}")
        self._current_file_label.setText("Preparing…")
        self._progress_ring.set_progress(0, total)
        self._stop_btn.setEnabled(True)
        self._stack.setCurrentWidget(self._running_page)

    def update_progress(self, done: int, total: int, current_file: str) -> None:
        """Update the live ring, counter, and mono current-file pill."""
        self._progress_ring.set_progress(done, total)
        self._counter_label.setText(f"{done:,} of {total:,}")
        self._current_file_label.setText(current_file)

    def show_summary(self, op: OperationDTO, *, stopped: bool = False) -> None:
        """Display the completion or stopped summary view with KPI cards, preview, and Undo all."""
        self._current_op_id = op.id
        self._moved_lbl.setText("Moved")
        self._review_lbl.setText("Left for review")
        self._failed_lbl.setText("Failed")
        self._moved_num.setText(f"{op.moved_count:,}")
        self._review_num.setText(f"{op.left_for_review_count:,}")
        self._failed_num.setText(f"{op.failed_count:,}")

        self._moved_dot.set_role("ok" if op.moved_count > 0 else "line")
        self._review_dot.set_role("marker" if op.left_for_review_count > 0 else "line")
        self._failed_dot.set_role("danger" if op.failed_count > 0 else "line")

        self._undo_btn.setVisible(op.moved_count > 0)
        self._undo_btn.setEnabled(op.moved_count > 0)
        self._history_btn.show()

        if stopped:
            self._medallion.set_tone("stopped")
            self._summary_title.setText("Stopped.")
            self._summary_subtitle.setText(
                f"Stopped. {op.moved_count:,} files moved, {op.not_started_count:,} not touched."
            )
        elif op.failed_count > 0 and op.moved_count == 0:
            self._medallion.set_tone("danger")
            self._summary_title.setText("No files were moved.")
            self._summary_subtitle.setText(
                "Every item failed to move. Review the errors below."
            )
        elif op.failed_count > 0:
            self._medallion.set_tone("partial")
            self._summary_title.setText("Plan partially applied.")
            self._summary_subtitle.setText(
                f"{op.moved_count:,} moved, {op.failed_count:,} could not be moved."
            )
        else:
            self._medallion.set_tone("ok")
            self._summary_title.setText("Plan applied.")
            self._summary_subtitle.setText(
                f"{op.moved_count:,} moved, {op.left_for_review_count:,} left for review."
            )

        self._populate_moved_preview(op)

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
            self._failures_card.show()
        else:
            self._failures_table.setRowCount(0)
            self._failures_heading.hide()
            self._failures_table.hide()
            self._failures_card.hide()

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
        self._medallion.set_tone("stopped" if stopped else "restored")
        self._moved_lbl.setText("Restored")
        self._review_lbl.setText("Need attention")
        self._failed_lbl.setText("Failed")
        self._moved_num.setText(f"{restored_count:,}")
        self._review_num.setText(f"{attention_count:,}")
        self._failed_num.setText(f"{failed_count:,}")

        self._moved_dot.set_role("primary" if restored_count > 0 else "line")
        self._review_dot.set_role("marker" if attention_count > 0 else "line")
        self._failed_dot.set_role("danger" if failed_count > 0 else "line")

        self._summary_title.setText("Undo stopped." if stopped else "Restored.")
        self._summary_subtitle.setText(
            f"Restored. {restored_count:,} files are back where they were. "
            f"{attention_count:,} need attention."
        )
        self._undo_btn.setVisible(remaining_eligible > 0)
        self._undo_btn.setEnabled(remaining_eligible > 0)
        self._history_btn.show()
        self._clear_moved_list()
        self._moved_card.hide()
        self._failures_table.setRowCount(0)
        self._failures_heading.hide()
        self._failures_table.hide()
        self._failures_card.hide()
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
