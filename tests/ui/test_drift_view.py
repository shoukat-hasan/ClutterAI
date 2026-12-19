"""UI tests for Drift view (Now/After tree models, reassign, menus, summary, StageBar)."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtWidgets import QApplication

from app.context import build_app_context
from app.db import repositories
from app.db.models import Base
from app.domain.categories import iter_menu_categories
from app.domain.models import Classification, ScannedFile
from app.ui.main_window import MainWindow
from app.ui.organization_preview import _DRIFT_MIME, AfterTreeModel, NowTreeModel, OrganizationPreviewScreen


def _setup_classified_context(tmp_path: Path):
    db_path = tmp_path / "drift_ui.db"
    settings_path = tmp_path / "settings.json"
    ctx = build_app_context(db_path=db_path, settings_path=settings_path)
    Base.metadata.create_all(ctx.engine)

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ke_electricity.txt").write_text(
        "K-Electric consumer number 445566 units consumed 290 meter reading 12000 due date 12",
        encoding="utf-8",
    )
    (docs / "unknown_notes.txt").write_text(
        "Completely unrelated arbitrary prose.",
        encoding="utf-8",
    )
    scan_payload = ctx.scan_service.run_scan_sync(docs)
    summary = ctx.classification_service.run_analysis_sync(scan_payload.session_id)
    return ctx, scan_payload.session_id, summary


def test_menu_categories_list_needs_review_once() -> None:
    entries = list(iter_menu_categories())
    nr_entries = [
        (cat, sub)
        for cat, subs in entries
        for sub in subs
        if cat == "Needs_Review" or sub == "Needs_Review"
    ]
    assert len(nr_entries) == 1


def test_drift_view_models_reassign_and_summary(qtbot, tmp_path: Path) -> None:
    ctx, session_id, _summary = _setup_classified_context(tmp_path)
    plan = ctx.plan_service.build_plan(session_id)

    screen = OrganizationPreviewScreen(ctx.plan_service)
    qtbot.addWidget(screen)
    screen.show()
    screen.load_plan(plan)
    QApplication.processEvents()

    assert "2 files  1 will move  1 need review  0 will be overwritten" == screen._summary_label.text()
    assert screen._now_model.rowCount() >= 1
    assert screen._after_model.rowCount() == 2  # Finance/Bills + Needs_Review

    # Drag-and-drop reassignment via AfterTreeModel.dropMimeData
    nr_item = next(it for it in plan.items if it.filename == "unknown_notes.txt")
    finance_folder_idx = screen._after_model.index(0, 0)
    mime = QMimeData()
    mime.setData(_DRIFT_MIME, str(nr_item.id).encode("utf-8"))
    accepted = screen._after_model.dropMimeData(
        mime, Qt.DropAction.MoveAction, -1, -1, finance_folder_idx
    )
    assert accepted is True
    QApplication.processEvents()

    assert "2 files  2 will move  0 need review  0 will be overwritten" == screen._summary_label.text()
    assert screen._after_model.rowCount() == 1  # Both now under Finance / Bills
    screen.close()


def test_5000_item_plan_loads_into_drift_tree_models_smoothly(tmp_path: Path) -> None:
    ctx = build_app_context(
        db_path=tmp_path / "bulk_ui.db",
        settings_path=tmp_path / "settings.json",
    )
    Base.metadata.create_all(ctx.engine)
    docs = tmp_path / "bulk"
    docs.mkdir()
    now = datetime.now(timezone.utc)

    scanned = [
        ScannedFile(
            path=str(docs / f"dir_{i % 20}" / f"f_{i}.txt"),
            filename=f"f_{i}.txt",
            extension=".txt",
            size_bytes=64,
            modified_at=now,
            mime_type="text/plain",
        )
        for i in range(5000)
    ]
    with ctx.session_factory() as db:
        sess = repositories.create_scan_session(db, str(docs))
        repositories.add_scanned_files(db, sess.id, scanned)
        repositories.finish_scan_session(
            db, sess.id, status="completed", total_files=5000, processed_files=5000
        )
        db.flush()
        from app.db.models import ClassificationRecord

        file_rows = repositories.list_files_for_session(db, sess.id)
        db.add_all(
            [
                ClassificationRecord(
                    file_id=fr.id,
                    category="Finance" if idx % 5 != 0 else "Other",
                    subcategory="Bills" if idx % 5 != 0 else "Needs_Review",
                    document_type="Doc",
                    suggested_filename=fr.filename,
                    confidence=0.95 if idx % 5 != 0 else 0.3,
                    source="rule",
                    reason="Matched",
                    sensitive=False,
                    is_current=True,
                    is_reviewed=False,
                    created_at=now,
                )
                for idx, fr in enumerate(file_rows)
            ]
        )
        db.commit()
        session_id = sess.id

    plan = ctx.plan_service.build_plan(session_id)
    t0 = time.perf_counter()
    now_model = NowTreeModel()
    after_model = AfterTreeModel()
    now_model.load_plan(plan)
    after_model.load_plan(plan)
    elapsed = time.perf_counter() - t0
    assert now_model.rowCount() == 20
    assert after_model.rowCount() == 2
    assert elapsed < 3.0, f"Tree model loading took too long: {elapsed:.2f}s"


def test_main_window_build_plan_enables_plan_stage_not_apply(qtbot, tmp_path: Path) -> None:
    ctx, _session_id, summary = _setup_classified_context(tmp_path)
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.show()
    QApplication.processEvents()

    win._on_extraction_completed(summary)
    assert win.stage_bar.is_stage_enabled("review")
    assert not win.stage_bar.is_stage_enabled("plan")
    assert not win.stage_bar.is_stage_enabled("apply")

    win._open_review()
    win._review_screen.build_plan_requested.emit()
    QApplication.processEvents()

    assert win.stage_bar.is_stage_enabled("plan")
    assert win.stage_bar.active_stage == "plan"
    assert win.stage_bar.is_stage_enabled("apply")
    assert win._plan_preview.seal.isEnabled()
    assert win.mode_strip.mode == "read_only"

    win._plan_preview._on_cancel_plan()
    QApplication.processEvents()
    assert not win.stage_bar.is_stage_enabled("plan")
    assert not win.stage_bar.is_stage_enabled("apply")
    assert "Plan cancelled" in win.mode_strip.status_text
    win.close()


def test_scan_results_shows_skipped_projects_label_and_tooltip(qtbot, tmp_path: Path) -> None:
    ctx = build_app_context(
        db_path=tmp_path / "proj_ui.db",
        settings_path=tmp_path / "settings.json",
    )
    Base.metadata.create_all(ctx.engine)

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ok.txt").write_text("hello", encoding="utf-8")
    for idx in range(3):
        p = docs / f"project_{idx}"
        p.mkdir()
        (p / "package.json").write_text("{}", encoding="utf-8")

    from app.ui.scan_results import ScanResultsScreen

    payload = ctx.scan_service.run_scan_sync(docs)
    assert payload.skipped_projects == 3

    screen = ScanResultsScreen(ctx.scan_service, ctx.classification_service)
    qtbot.addWidget(screen)
    screen.show()
    screen.load_session(payload.session_id)
    QApplication.processEvents()

    assert screen._skipped_projects_label.text() == "Skipped 3 software project folders"
    assert (
        screen._skipped_projects_label.toolTip()
        == "Looks like a software project. Moving files out could break it."
    )
    screen.close()
