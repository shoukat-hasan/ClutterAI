"""UI tests for ActivityHistoryScreen, timeline, recovery dialog, and ModeStrip Undo button."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app.context import build_app_context
from app.db import repositories
from app.db.models import Base
from app.domain.enums import PlanStatus
from app.domain.models import Classification
from app.safety.operation_executor import OperationExecutor
from app.safety.recovery import RecoveryReport
from app.ui.activity_history import ActivityHistoryScreen
from app.ui.main_window import MainWindow
from app.ui.mode_strip import ModeStrip


def _make_history_context(tmp_path: Path):
    ctx = build_app_context(
        db_path=tmp_path / "hist_ui.db",
        settings_path=tmp_path / "settings.json",
    )
    Base.metadata.create_all(ctx.engine)

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bill.txt").write_bytes(b"bill-bytes")
    (docs / "notes.txt").write_bytes(b"notes-bytes")

    scan_payload = ctx.scan_service.run_scan_sync(docs)
    with ctx.session_factory() as db:
        rows = repositories.list_files_for_session(db, scan_payload.session_id)
        for fr in rows:
            cat, sub = ("Finance", "Bills") if fr.filename == "bill.txt" else ("Work", "Reports")
            repositories.insert_classification(
                db,
                fr.id,
                Classification(
                    category=cat,
                    subcategory=sub,
                    document_type="Doc",
                    suggested_filename=fr.filename,
                    confidence=0.95,
                    source="rule",
                    reason="Test",
                    sensitive=False,
                ),
            )
        db.commit()

    plan = ctx.plan_service.build_plan(scan_payload.session_id)
    ctx.plan_service.transition(plan.id, PlanStatus.APPROVED)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)
    return ctx, docs, exec_res.operation_id


def test_history_screen_timeline_verified_and_conflict_text(qtbot, tmp_path: Path) -> None:
    ctx, docs, op_id = _make_history_context(tmp_path)

    # Occupy original path of bill.txt to trigger conflict preview row
    (docs / "bill.txt").write_bytes(b"new-occupant")

    screen = ActivityHistoryScreen(ctx.history_service)
    qtbot.addWidget(screen)
    screen.show()
    screen.refresh()
    QApplication.processEvents()

    assert screen.model.rowCount() == 2
    assert screen.undo_plan_button.isEnabled()
    assert not screen.undo_selected_button.isEnabled()

    # Check conflict row text and verified row text
    texts = [
        screen.model.data(screen.model.index(r, 2), Qt.ItemDataRole.DisplayRole)
        for r in range(screen.model.rowCount())
    ]
    assert any("Restore beside it as bill (restored).txt" == t for t in texts)
    assert any("Verified" == t for t in texts)

    # Selecting row enables Undo selected files
    screen.table.selectRow(0)
    QApplication.processEvents()
    assert screen.undo_selected_button.isEnabled()

    emitted_ops = []
    emitted_items = []
    screen.undo_operation_requested.connect(lambda oid: emitted_ops.append(oid))
    screen.undo_items_requested.connect(lambda oid, ids: emitted_items.append((oid, ids)))

    screen.undo_plan_button.click()
    screen.undo_selected_button.click()
    assert emitted_ops == [op_id]
    assert len(emitted_items) == 1
    assert emitted_items[0][0] == op_id
    assert len(emitted_items[0][1]) == 1
    screen.close()


def test_mode_strip_undo_button_visibility_and_signal(qtbot) -> None:
    strip = ModeStrip()
    qtbot.addWidget(strip)
    strip.show()

    fired = []
    strip.undo_requested.connect(lambda: fired.append(True))

    strip.set_state("done", "Done. 10 moved, 2 left for review.", undo_available=True)
    assert strip.undo_button.isVisible()
    strip.undo_button.click()
    assert fired == [True]

    strip.set_state("done", "Restored. 10 files are back where they were. 0 need attention.", undo_available=False)
    assert not strip.undo_button.isVisible()
    strip.close()


def test_main_window_recovery_dialog_choices(qtbot, tmp_path: Path, monkeypatch) -> None:
    ctx, _docs, op_id = _make_history_context(tmp_path)
    report = RecoveryReport(
        operation_id=op_id,
        kind="execute",
        moved_count=812,
        not_touched_count=400,
        failed_count=0,
        reconciled_count=1,
        message="ClutterAI closed while moving files. 812 moved, 400 not touched.",
    )

    # Test Resume choice
    ctx.history_service.set_recovery_reports([report])
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    calls = {"resume": 0, "undo": 0}
    monkeypatch.setattr(win, "_start_resume", lambda oid: calls.__setitem__("resume", oid))
    monkeypatch.setattr(win, "_start_undo_operation", lambda oid: calls.__setitem__("undo", oid))

    def _pick(label: str):
        def _exec(self):
            assert self.text() == "ClutterAI closed while moving files. 812 moved, 400 not touched."
            for btn in self.buttons():
                if btn.text() == label:
                    self._clicked = btn
                    return 0
            return 0
        return _exec

    monkeypatch.setattr(QMessageBox, "clickedButton", lambda self: getattr(self, "_clicked", None))

    monkeypatch.setattr(QMessageBox, "exec", _pick("Resume"))
    win.show_recovery_prompt_if_needed()
    assert calls["resume"] == op_id

    # Test Undo what moved choice
    ctx.history_service.set_recovery_reports([report])
    monkeypatch.setattr(QMessageBox, "exec", _pick("Undo what moved"))
    win.show_recovery_prompt_if_needed()
    assert calls["undo"] == op_id

    # Test Leave as is choice
    calls["resume"] = 0
    calls["undo"] = 0
    ctx.history_service.set_recovery_reports([report])
    monkeypatch.setattr(QMessageBox, "exec", _pick("Leave as is"))
    win.show_recovery_prompt_if_needed()
    assert calls == {"resume": 0, "undo": 0}
    win.close()
