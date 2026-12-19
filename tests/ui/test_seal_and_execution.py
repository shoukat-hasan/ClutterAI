"""UI tests for SealWidget, ExecutionProgressScreen, and OrganizationPreviewScreen Seal wiring."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app.services.execution_service import OperationDTO, OperationItemDTO
from app.ui.execution_progress import ExecutionProgressScreen
from app.ui.widgets.seal import SealWidget


def test_seal_hold_early_release_and_complete(qtbot) -> None:
    seal = SealWidget(hold_duration_ms=250, drain_duration_ms=40, settle_duration_ms=20)
    qtbot.addWidget(seal)
    seal.show()
    qtbot.waitExposed(seal)
    assert seal.accessibleName() == "Apply plan"

    approved_calls: list[int] = []
    seal.approved.connect(lambda: approved_calls.append(1))

    # Early release does nothing and drains
    qtbot.mousePress(seal, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: seal.progress > 0.0, timeout=500)
    assert seal.progress < 1.0
    qtbot.mouseRelease(seal, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: seal.progress == 0.0, timeout=500)
    assert approved_calls == []
    assert not seal.is_stamped
    assert seal.progress == 0.0

    # Full hold stamps and emits approved once
    qtbot.mousePress(seal, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: seal.is_stamped, timeout=1000)
    qtbot.mouseRelease(seal, Qt.MouseButton.LeftButton)
    assert approved_calls == [1]
    assert seal.is_stamped
    seal.close()


def test_seal_space_hold_works(qtbot) -> None:
    seal = SealWidget(hold_duration_ms=100, drain_duration_ms=30, settle_duration_ms=20)
    qtbot.addWidget(seal)
    seal.show()
    seal.setFocus()

    fired = []
    seal.approved.connect(lambda: fired.append(True))

    qtbot.keyPress(seal, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: seal.is_stamped, timeout=1000)
    qtbot.keyRelease(seal, Qt.Key.Key_Space)
    assert fired == [True]
    seal.close()


def test_seal_enter_opens_confirm_dialog(qtbot, monkeypatch) -> None:
    seal = SealWidget(hold_duration_ms=1200)
    qtbot.addWidget(seal)
    seal.show()
    seal.setFocus()

    fired = []
    seal.approved.connect(lambda: fired.append(True))

    # Simulate user clicking Cancel
    def _exec_cancel(self):
        for btn in self.buttons():
            if btn.text() == "Cancel":
                self._clicked = btn
                self.buttonClicked.emit(btn)
                return 0
        return 0

    monkeypatch.setattr(QMessageBox, "exec", _exec_cancel)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_clicked", None))
    qtbot.keyPress(seal, Qt.Key.Key_Return)
    assert fired == []
    assert not seal.is_stamped

    # Simulate user clicking Apply plan
    def _exec_apply(self):
        for btn in self.buttons():
            if btn.text() == "Apply plan":
                self._clicked = btn
                self.buttonClicked.emit(btn)
                return 1
        return 1

    monkeypatch.setattr(QMessageBox, "exec", _exec_apply)
    qtbot.keyPress(seal, Qt.Key.Key_Return)
    assert fired == [True]
    assert seal.is_stamped
    seal.close()


def test_execution_progress_running_summary_and_stopped_copy(qtbot) -> None:
    screen = ExecutionProgressScreen()
    qtbot.addWidget(screen)
    screen.show()

    screen.show_running(1212)
    screen.update_progress(812, 1212, "invoice_dec.pdf")
    assert screen._counter_label.text() == "812 of 1,212"
    assert screen._current_file_label.text() == "invoice_dec.pdf"

    now = datetime.now(timezone.utc)
    fail_item = OperationItemDTO(
        id=1,
        operation_id=10,
        plan_item_id=20,
        source_path=str(Path("C:/docs/locked.pdf")),
        destination_path=str(Path("C:/docs/ClutterAI_Organized/Finance/Bills/locked.pdf")),
        sha256_before=None,
        size_bytes=123,
        status="failed",
        error_message="This file is open in another app or couldn't be accessed. Close it and try again.",
        executed_at=None,
    )
    stopped_op = OperationDTO(
        id=10,
        plan_id=2,
        status="partially_completed",
        started_at=now,
        finished_at=now,
        app_version="1.0.0",
        created_dirs=(),
        moved_count=812,
        failed_count=1,
        not_started_count=400,
        left_for_review_count=72,
        items=(fail_item,),
        failures=(fail_item,),
    )
    screen.show_summary(stopped_op, stopped=True)
    QApplication.processEvents()
    assert screen._moved_num.text() == "812"
    assert screen._review_num.text() == "72"
    assert screen._failed_num.text() == "1"
    assert screen._summary_subtitle.text() == "Stopped. 812 files moved, 400 not touched."
    assert screen._failures_table.rowCount() == 1
    assert screen._failures_table.item(0, 0).text() == "locked.pdf"
    # Sprint 5 adds the Undo all button on the execution completion/stopped summary
    assert screen.undo_button.isVisible()
    assert screen.undo_button.text() == "Undo all"
    screen.close()
