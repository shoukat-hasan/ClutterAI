"""UI smoke tests for Sprint 1 shell, StageBar, ModeStrip, and ScanResults model."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.context import build_app_context
from app.db.models import Base
from app.services.scan_service import ScannedFileItem
from app.ui.fonts import FontRegistry, load_bundled_fonts
from app.ui.main_window import MainWindow
from app.ui.mode_strip import ModeStrip
from app.ui.scan_results import ScanFileTableModel, ScanFilterProxyModel, ScanResultsScreen
from app.ui.settings import SettingsScreen
from app.ui.stage_bar import StageBar
from app.ui.theme import DAYLIGHT_TOKENS, NIGHT_DESK_TOKENS, build_qss


def _make_test_context(tmp_path: Path, suffix: str = ""):
    db_path = tmp_path / f"ui_test{suffix}.db"
    settings_path = tmp_path / f"settings{suffix}.json"
    ctx = build_app_context(db_path=db_path, settings_path=settings_path)
    Base.metadata.create_all(ctx.engine)
    return ctx


def test_stage_bar_and_mode_strip_states(qtbot) -> None:
    stage_bar = StageBar()
    qtbot.addWidget(stage_bar)
    assert stage_bar.is_stage_enabled("scan")
    assert not stage_bar.is_stage_enabled("review")
    assert not stage_bar.is_stage_enabled("plan")
    assert not stage_bar.is_stage_enabled("apply")
    assert stage_bar.is_stage_enabled("history")
    assert stage_bar.is_stage_enabled("settings")
    for btn in stage_bar._buttons.values():
        assert btn.focusPolicy() == Qt.FocusPolicy.TabFocus

    strip = ModeStrip()
    qtbot.addWidget(strip)
    assert strip.mode == "read_only"
    assert "Read-only" in strip.status_text

    strip.set_state("writing", "Moving files. Don't close ClutterAI.")
    assert strip.mode == "writing"

    strip.set_state("done", "Done. 10 files.", file_count=10)
    assert strip.mode == "done"


def test_main_window_frameless_and_min_size(qtbot, tmp_path: Path) -> None:
    ctx = _make_test_context(tmp_path)
    win = MainWindow(ctx)
    qtbot.addWidget(win)

    assert win.minimumWidth() == 1100
    assert win.minimumHeight() == 700
    assert bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint)


def test_main_window_constructs_and_shows(qtbot, tmp_path: Path) -> None:
    ctx = _make_test_context(tmp_path, "_show")
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    win.show()
    QApplication.processEvents()

    assert win.minimumWidth() == 1100
    assert win.minimumHeight() == 700
    assert bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint)
    assert win._title_bar is not None
    win.close()
    QApplication.processEvents()


def test_main_window_repeated_construction(qtbot, tmp_path: Path) -> None:
    for idx in range(3):
        ctx = _make_test_context(tmp_path, f"_repeat_{idx}")
        win = MainWindow(ctx)
        qtbot.addWidget(win)
        win.show()
        QApplication.processEvents()
        win.close()
        QApplication.processEvents()


def test_scan_table_model_filter_and_sort() -> None:
    model = ScanFileTableModel()
    proxy = ScanFilterProxyModel()
    proxy.setSourceModel(model)

    now = datetime.now(timezone.utc)
    items = [
        ScannedFileItem(1, "b.pdf", ".pdf", 200, now, "C:/b.pdf", "application/pdf", "discovered"),
        ScannedFileItem(2, "a.txt", ".txt", 50, now, "C:/a.txt", "text/plain", "discovered"),
        ScannedFileItem(3, "c.pdf", ".pdf", 100, now, "C:/c.pdf", "application/pdf", "discovered"),
    ]
    model.set_items(items)
    assert proxy.rowCount() == 3

    proxy.set_extension_filter(".pdf")
    assert proxy.rowCount() == 2

    proxy.sort(2, Qt.SortOrder.AscendingOrder)
    assert proxy.data(proxy.index(0, 0), Qt.ItemDataRole.DisplayRole) == "c.pdf"


def test_qss_generation_for_both_themes() -> None:
    fonts = FontRegistry(display="Segoe UI", body="Segoe UI", mono="Consolas")
    light_qss = build_qss(DAYLIGHT_TOKENS, fonts)
    dark_qss = build_qss(NIGHT_DESK_TOKENS, fonts)
    assert DAYLIGHT_TOKENS["bg"] in light_qss
    assert NIGHT_DESK_TOKENS["bg"] in dark_qss
    for qss, tokens in ((light_qss, DAYLIGHT_TOKENS), (dark_qss, NIGHT_DESK_TOKENS)):
        assert "QComboBox QAbstractItemView" in qss
        assert "QComboBoxPrivateContainer" in qss
        assert "QMenu" in qss
        assert f'background-color: {tokens["surface-raised"]};' in qss


def test_bundled_fonts_load_static_families(qtbot) -> None:
    fonts = load_bundled_fonts()
    assert fonts.display.startswith("Bricolage Grotesque")
    assert fonts.body == "Hanken Grotesk"
    assert fonts.mono == "JetBrains Mono"


def test_reading_column_labels_tooltips_and_status_filter() -> None:
    model = ScanFileTableModel()
    proxy = ScanFilterProxyModel()
    proxy.setSourceModel(model)

    now = datetime.now(timezone.utc)
    items = [
        ScannedFileItem(1, "a.pdf", ".pdf", 100, now, "C:/a.pdf", "application/pdf", "ok"),
        ScannedFileItem(2, "b.pdf", ".pdf", 100, now, "C:/b.pdf", "application/pdf", "ocr", used_ocr=True),
        ScannedFileItem(3, "c.png", ".png", 100, now, "C:/c.png", "image/png", "no_text", extraction_error="no_text"),
        ScannedFileItem(4, "d.pdf", ".pdf", 100, now, "C:/d.pdf", "application/pdf", "failed", extraction_error="password_protected"),
        ScannedFileItem(5, "e.docx", ".docx", 100, now, "C:/e.docx", None, "failed", extraction_error="corrupt"),
        ScannedFileItem(6, "f.pdf", ".pdf", 100, now, "C:/f.pdf", None, "failed", extraction_error="ocr_unavailable"),
    ]
    model.set_items(items)

    assert model.headerData(4, Qt.Orientation.Horizontal) == "Reading"
    assert model.data(model.index(0, 4), Qt.ItemDataRole.DisplayRole) == "Read"
    assert model.data(model.index(1, 4), Qt.ItemDataRole.DisplayRole) == "Read with OCR"
    assert model.data(model.index(2, 4), Qt.ItemDataRole.DisplayRole) == "No text"
    assert model.data(model.index(3, 4), Qt.ItemDataRole.DisplayRole) == "Couldn't read"
    assert "password protected" in model.data(model.index(3, 4), Qt.ItemDataRole.ToolTipRole).lower()
    assert "other files were not affected" in model.data(model.index(4, 4), Qt.ItemDataRole.ToolTipRole).lower()
    assert "tesseract" in model.data(model.index(5, 4), Qt.ItemDataRole.ToolTipRole).lower()

    proxy.set_status_filter("failed")
    assert proxy.rowCount() == 3


def test_scan_results_shows_read_documents_and_settings_ocr_section(qtbot, tmp_path: Path) -> None:
    ctx = _make_test_context(tmp_path, "_s2a")
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "hello.txt").write_text("Quarterly budget document", encoding="utf-8")
    payload = ctx.scan_service.run_scan_sync(docs)

    screen = ScanResultsScreen(ctx.scan_service, ctx.classification_service)
    qtbot.addWidget(screen)
    screen.load_session(payload.session_id)
    assert not screen._read_docs_btn.isHidden()

    settings_screen = SettingsScreen(ctx.settings_service)
    qtbot.addWidget(settings_screen)
    assert settings_screen._ocr_status_label.text().startswith(("Found", "Not found"))


def test_scan_results_three_empty_states(qtbot, tmp_path: Path) -> None:
    ctx = _make_test_context(tmp_path, "_empty")
    screen = ScanResultsScreen(ctx.scan_service, ctx.classification_service)
    qtbot.addWidget(screen)
    screen.show()

    # (a) Truly empty folder
    empty_dir = tmp_path / "truly_empty"
    empty_dir.mkdir()
    p_empty = ctx.scan_service.run_scan_sync(empty_dir)
    screen._on_finished(p_empty)
    assert screen._title_label.text() == "Scan results: truly_empty"
    assert screen._empty_title_label.text() == "This folder is empty."
    assert screen._empty_label.text() == "Nothing to organise here. Pick another folder."
    assert not screen._empty_ext_label.isVisible()

    # (b) Files exist, none are supported (top 3 extensions line)
    unsup_dir = tmp_path / "only_unsupported"
    unsup_dir.mkdir()
    for i in range(4):
        (unsup_dir / f"a_{i}.zip").write_bytes(b"z")
    for i in range(2):
        (unsup_dir / f"b_{i}.mp4").write_bytes(b"m")
    (unsup_dir / "c.exe").write_bytes(b"e")
    (unsup_dir / "d.rar").write_bytes(b"r")
    p_unsup = ctx.scan_service.run_scan_sync(unsup_dir)
    screen._on_finished(p_unsup)
    assert screen._empty_title_label.text() == "8 files here, but none are types ClutterAI reads."
    assert (
        screen._empty_label.text()
        == "ClutterAI reads PDF, Word, Excel, PowerPoint, text, CSV and document images."
    )
    assert screen._empty_ext_label.isVisible()
    assert screen._empty_ext_label.text() == ".zip 4, .mp4 2, .exe 1"

    # (c) Everything was skipped (software project folder only)
    proj_only_dir = tmp_path / "project_only"
    proj = proj_only_dir / "my_app"
    proj.mkdir(parents=True)
    (proj / "package.json").write_text("{}", encoding="utf-8")
    (proj / "readme.txt").write_text("skip", encoding="utf-8")
    p_proj = ctx.scan_service.run_scan_sync(proj_only_dir)
    assert p_proj.skipped_projects == 1
    assert p_proj.total_files == 0
    screen._on_finished(p_proj)
    assert (
        screen._empty_label.text()
        == "No supported documents here. ClutterAI reads PDF, Word, Excel, PowerPoint, text, CSV and document images."
    )
    assert not screen._empty_ext_label.isVisible()

    # (d) Mixed folder shows supported files + inline unsupported skipped note
    mixed_dir = tmp_path / "mixed_xls"
    mixed_dir.mkdir()
    (mixed_dir / "ok.txt").write_text("hello", encoding="utf-8")
    (mixed_dir / "old1.xls").write_bytes(b"xls1")
    (mixed_dir / "old2.xls").write_bytes(b"xls2")
    p_mixed = ctx.scan_service.run_scan_sync(mixed_dir)
    screen._on_finished(p_mixed)
    assert screen._unsupported_note_label.isVisible()
    assert screen._unsupported_note_label.text() == "2 unsupported files skipped (.xls 2)"
    screen.close()
