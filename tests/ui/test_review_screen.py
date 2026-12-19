"""UI tests for Sprint 2B ClassificationReviewScreen, widgets, and stage bar wiring."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.context import build_app_context
from app.db.models import Base
from app.services.classification_service import AnalysisSummaryDTO
from app.ui.classification_review import ClassificationReviewScreen
from app.ui.main_window import MainWindow


def _setup_analyzed_context(tmp_path: Path):
    db_path = tmp_path / "review_ui.db"
    settings_path = tmp_path / "settings.json"
    ctx = build_app_context(db_path=db_path, settings_path=settings_path)
    Base.metadata.create_all(ctx.engine)

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ke_electricity.txt").write_text(
        "K-Electric consumer number 445566 units consumed 290 meter reading 12000 due date 12",
        encoding="utf-8",
    )
    (docs / "hbl_bank_statement.txt").write_text(
        "HBL statement of account opening balance 10000 closing balance 25000 IBAN PK36MEZN0002110101023456",
        encoding="utf-8",
    )
    (docs / "unknown_notes.txt").write_text(
        "Just an arbitrary note with no document signals whatsoever.",
        encoding="utf-8",
    )
    scan_payload = ctx.scan_service.run_scan_sync(docs)
    summary = ctx.classification_service.run_analysis_sync(scan_payload.session_id)
    return ctx, scan_payload.session_id, summary


def test_review_screen_filters_accept_bulk_and_change_category(qtbot, tmp_path: Path) -> None:
    ctx, session_id, _summary = _setup_analyzed_context(tmp_path)
    screen = ClassificationReviewScreen(ctx.classification_service, ctx.extraction_service)
    qtbot.addWidget(screen)
    screen.load_session(session_id)
    QApplication.processEvents()

    assert screen._proxy_model.rowCount() == 3

    # Filter to Confident (2 files: electricity + bank statement)
    idx_conf = screen._filter_combo.findData("confident")
    screen._filter_combo.setCurrentIndex(idx_conf)
    assert screen._proxy_model.rowCount() == 2

    # Filter to Needs review (1 file: unknown_notes.txt)
    idx_nr = screen._filter_combo.findData("needs_review")
    screen._filter_combo.setCurrentIndex(idx_nr)
    assert screen._proxy_model.rowCount() == 1

    # Reset to All and test Accept all confident (must NOT mark Needs Review as accepted)
    screen._filter_combo.setCurrentIndex(0)
    assert screen._proxy_model.rowCount() == 3
    screen._on_accept_all_confident()

    all_items = ctx.classification_service.list_items(session_id)
    by_name = {i.filename: i for i in all_items}
    assert by_name["ke_electricity.txt"].is_reviewed is True
    assert by_name["hbl_bank_statement.txt"].is_reviewed is True
    assert by_name["hbl_bank_statement.txt"].sensitive is True
    assert by_name["unknown_notes.txt"].is_reviewed is False

    # Change category on unknown_notes.txt
    unknown_row = next(
        r
        for r in range(screen._proxy_model.rowCount())
        if screen._proxy_model.data(screen._proxy_model.index(r, 0), Qt.ItemDataRole.DisplayRole)
        == "unknown_notes.txt"
    )
    screen._table_view.selectRow(unknown_row)
    selected = screen._get_selected_item()
    assert selected is not None
    screen._apply_category(selected.file_id, "Work", "Meeting_Notes")

    refreshed = {i.filename: i for i in ctx.classification_service.list_items(session_id)}
    assert refreshed["unknown_notes.txt"].category == "Work"
    assert refreshed["unknown_notes.txt"].subcategory == "Meeting_Notes"
    assert refreshed["unknown_notes.txt"].source == "manual"
    assert refreshed["unknown_notes.txt"].is_reviewed is True


def test_review_keyboard_accept_and_main_window_stage_enabling(qtbot, tmp_path: Path) -> None:
    ctx, session_id, summary = _setup_analyzed_context(tmp_path)
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.show()
    QApplication.processEvents()

    assert not win.stage_bar.is_stage_enabled("review")
    assert not win.stage_bar.is_stage_enabled("plan")
    assert not win.stage_bar.is_stage_enabled("apply")

    win._on_extraction_completed(summary)
    assert win.stage_bar.is_stage_enabled("review")
    assert not win.stage_bar.is_stage_enabled("plan")
    assert not win.stage_bar.is_stage_enabled("apply")
    assert win.mode_strip.mode == "read_only"

    win._open_review()
    QApplication.processEvents()
    review = win._review_screen
    review._table_view.selectRow(2)
    item_before = review._get_selected_item()
    assert item_before is not None and item_before.is_reviewed is False

    # Trigger keyboard accept handler (Enter shortcut action)
    review._on_accept_current()
    item_after = next(
        i for i in ctx.classification_service.list_items(session_id) if i.file_id == item_before.file_id
    )
    assert item_after.is_reviewed is True
    win.close()
