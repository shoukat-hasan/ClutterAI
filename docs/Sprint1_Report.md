# ClutterAI — Sprint 1 Report (M1 + M2)

## 1. Scope

- **Milestone:** Sprint 1 — M1 (Themed Frameless Shell) + M2 (Folder Scan to Results Table & SQLite Persistence)
- **Date:** 2026-12-18
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`)
- **Explicitly left out:**
  - Cloud AI / Groq client, privacy gate, prompts, response validation (M7)
  - OCR / Tesseract integration (M3)
  - Document text extractors for PDF, DOCX, XLSX, PPTX, images, text/CSV (M3)
  - Local rule-based classification, sensitive detector, and Review screen (M3b)
  - Organization plan builder, Drift view, and Plan transitions (M4)
  - File moves, `fs_ops`, `OperationExecutor`, Seal hold-to-apply, Undo, Crash recovery (M5–M6)

---

## 2. Files Created or Modified

### Config & Packaging
- `requirements.txt` — Replaced `PySide6>=6.7` with `PySide6-Essentials>=6.8,<7` (WebEngine and Addons are unused) and moved test dependencies out to `requirements-dev.txt`.
- `requirements-dev.txt` — Contains `-r requirements.txt` plus `pytest`, `pytest-qt`, and `hypothesis` so test tools stay out of PyInstaller builds.
- `requirements.lock` — Regenerated from a clean Python 3.12.10 `.venv` installed strictly from `requirements.txt` (0 `WebEngine`, `Addons`, or `PySide6==` entries).
- `alembic.ini` — Added `path_separator = os` (replacing deprecated `version_path_separator = os`).
- `app/config.py` — Defines paths (`%LOCALAPPDATA%/ClutterAI/`), `SUPPORTED_EXTENSIONS`, `IGNORED_PATTERNS`, `AppSettings` Pydantic model, and JSON load/save helpers.
- `app/context.py` — Manual dependency-injection container (`AppContext`, `build_app_context`) wiring settings, SQLAlchemy engine/session factory, `JobRunner`, and `ScanService`.
- `app/main.py` — Application bootstrap configuring rotating `loguru` logs, defensive `sys.excepthook` (logs first, never raises, only shows dialog if `QApplication` exists and `MainWindow` construction finished), database readiness (Alembic upgrade with metadata fallback), font loading, theme application, and `MainWindow` launch.

### Database & Migrations
- `app/db/engine.py` — Builds SQLite SQLAlchemy engine with `WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, and `busy_timeout=5000` pragmas plus per-thread `sessionmaker`.
- `app/db/models.py` — Defines `Base`, `ScanSession` (`scan_sessions`), and `FileRecord` (`files`) ORM tables with foreign key and indexes (`scan_session_id`, `original_path`, `sha256`).
- `app/db/repositories.py` — Query and persistence helpers for creating scan sessions, bulk-inserting discovered files, finalizing sessions, and listing files or recent sessions.
- `app/db/migrations/env.py` — Alembic migration environment resolving `Base.metadata` and default SQLite DB path from `app/config.py`.
- `app/db/migrations/versions/0001_initial_scan_tables.py` — Initial Alembic migration creating `scan_sessions`, `files`, and their indexes.

### Core (Read-only)
- `app/core/scanner.py` — Recursive `os.scandir` folder scanner (`FolderScanner`, `ScanStats`) with extension allowlist, ignore-pattern filtering, symlink/hidden/system skipping, `PermissionError`/`OSError` tolerance, progressive yielding, and `CancelToken` support.
- `app/core/metadata.py` — Extracts filename, lowercase extension, byte size, UTC modified timestamp, canonical path, and MIME type (`detect_mime_type`, `extract_file_metadata`) without hashing.

### Background Jobs
- `app/jobs/job_runner.py` — `QThreadPool` stage manager (`JobRunner`), `JobSignals`, `_CallableWorker`, and `ProgressThrottler` capping UI progress updates at 10/sec.
- `app/jobs/cancel.py` — Cooperative cancellation token (`CancelToken`) backed by `threading.Event`. *(Created in initial scaffold, unchanged in Sprint 1.)*

### Services
- `app/services/scan_service.py` — `ScanService`, `ScanError`, and read-only DTOs (`ScannedFileItem`, `ScanSessionSummary`, `ScanResultPayload`); runs scans in worker-owned DB sessions and exposes `start_scan`, `cancel`, `list_files`, `get_session_summary`, and `get_recent_sessions`.
- `app/services/settings_service.py` — Loads/saves `AppSettings` and persists theme overrides (`system`, `daylight`, `night_desk`).

### UI
- `app/ui/fonts.py` — Loads bundled static `.ttf` fonts from `resources/fonts/` via `QFontDatabase.addApplicationFont`, preferring exact family matches before falling back to system sans/mono fonts (`FontRegistry`).
- `resources/fonts/` — Bundled static Google Fonts `.ttf` files plus `OFL.txt` for `Bricolage Grotesque` (105 `.ttf`), `Hanken Grotesk` (18 `.ttf`), and `JetBrains Mono` (16 `.ttf`).
- `app/ui/theme.py` — Implements Daylight and Night desk tokens from `Design.md` 3.1, reads Windows `AppsUseLightTheme` via `winreg`, supports settings overrides, and generates QSS (`build_qss`, `apply_theme`).
- `app/ui/main_window.py` — Frameless `QMainWindow` (`1100x700` minimum) with custom title bar (`_title_bar` initialized to `None` before children, event filter installed post-build), `startSystemMove()` drag on first `MouseMove`, double-click maximize, `changeEvent` glyph sync, Windows `nativeEvent` `WM_NCHITTEST` border resizing, 2px `setRetainSizeWhenHidden(True)` title progress bar, `StageBar`, `QStackedWidget`, and `ModeStrip`.
- `app/ui/stage_bar.py` — Sequential `Scan / Review / Plan / Apply` bar with `History / Settings` on the right; keeps future stages disabled and highlights active stage with an underline.
- `app/ui/mode_strip.py` — 32px bottom status strip supporting `read_only`, `writing`, and `done` states plus cloud status and file count indicators.
- `app/ui/folder_selector.py` — Drag-and-drop folder target and `Browse…` dialog trigger emitting `folder_selected`.
- `app/ui/dashboard.py` — Asymmetric 60/40 home screen with `FolderSelector`, first-run reassurance copy, last session summary, and recent folders list.
- `app/ui/widgets/document_row_delegate.py` — Custom `QStyledItemDelegate` rendering uniform 44px virtualized table rows without per-row widgets.
- `app/ui/scan_results.py` — Live scan progress view with cancel button, virtualized `QTableView` (`ScanFileTableModel` + `ScanFilterProxyModel` using `beginFilterChange()` / `endFilterChange(QSortFilterProxyModel.Direction.Rows)`), sortable columns, extension filter rail with counts, skipped count display, and `Design.md` empty-state copy.
- `app/ui/settings.py` — Sprint 1 Appearance theme selector (`Follow Windows`, `Daylight`, `Night desk`) wired to `SettingsService` and `apply_theme`.

### Tests & Documentation
- `tests/unit/test_scanner.py` — Unit tests for nested folders, unsupported/ignored files, inaccessible files, 1,000-file scan, and cancellation.
- `tests/integration/test_scan_db.py` — Integration tests for Alembic `upgrade head`, SQLite `WAL`/`foreign_keys` pragmas, and `scan_sessions`/`files` DB roundtrip.
- `tests/ui/test_shell_smoke.py` — `pytest-qt` smoke tests for `StageBar`, `ModeStrip`, `MainWindow` (frameless/min size, construct+show, repeated construction 3x), `ScanFileTableModel`/`ScanFilterProxyModel`, and QSS generation.
- `docs/Sprint1_Report.md` — This Sprint 1 report.

---

## 3. Implementation Checklist

### M1: App launches with themed frameless shell
- `ui/fonts.py`: **Done** — Loads static `.ttf` files from `resources/fonts/` (`Bricolage Grotesque`, `Hanken Grotesk`, `JetBrains Mono` + `OFL.txt`) via `QFontDatabase` and falls back to system sans/mono if missing; verified via `test_bundled_fonts_load_static_families`.
- `ui/theme.py`: **Done** — Daylight & Night desk tokens from `Design.md` 3.1, QSS generator, `winreg` lookup for `AppsUseLightTheme`, and settings override (`system` / `daylight` / `night_desk`). *(Visual appearance across themes not verified interactively; QSS generation verified in tests.)*
- `ui/main_window.py`: **Done** — Frameless window (`FramelessWindowHint`), custom title bar with wordmark and min/max/close controls, `WM_NCHITTEST` edge resizing, `startSystemMove()` drag, minimum size `1100x700`; verified by `pytest-qt` smoke tests and launching `python -m app.main` (window opened and closed cleanly).
- `ui/stage_bar.py`: **Done** — `Scan / Review / Plan / Apply` on the left (`Review`, `Plan`, `Apply` disabled) and `History / Settings` on the right.
- `ui/mode_strip.py`: **Done** — 32px bottom strip supporting `read_only`, `writing`, and `done` states.

### M2: Folder scan to results table, saved to SQLite
- `db/engine.py` + `db/models.py` + first Alembic migration: **Done** — `scan_sessions` and `files` tables, SQLite WAL/FK pragmas, and `0001_initial_scan_tables` migration created and verified against SQLite.
- `core/scanner.py`: **Done** — Recursive `os.scandir`, `SUPPORTED_EXTENSIONS` and `IGNORED_PATTERNS` filtering, skips inaccessible entries/symlinks/hidden-system items, progressive generator `iter_scan`, cancellable via `CancelToken`.
- `core/metadata.py`: **Done** — Extracts name, lowercase extension, size, UTC modified time, canonical path, and MIME type with no hashing.
- `jobs/job_runner.py`: **Done** — `QThreadPool` stage runner, `ProgressThrottler` capped at 10 updates/sec, `CancelToken`. *(Live threaded scan UI interaction not verified interactively.)*
- `services/scan_service.py`: **Done** — `start_scan(root)`, `cancel()`, `list_files(session_id)`, session summaries, and worker-owned DB session handling.
- `ui/dashboard.py` + `ui/folder_selector.py`: **Done** — Asymmetric 60/40 dashboard with drag-and-drop zone, `Browse…` button, last session summary, and recent folders. *(Interactive drag/browse flow not verified manually.)*
- `ui/scan_results.py`: **Done** — `ScanFileTableModel` (`QAbstractTableModel`), `ScanFilterProxyModel`, `DocumentRowDelegate`, sortable columns, extension filter rail with counts, skipped count, and `Design.md` section 7/6.2 empty-state copy. *(Live table rendering not verified interactively; model filter/sort verified in `pytest`.)*

---

## 4. Test Results

1. **Python & Dependency Install (`Python 3.12.10` in `.venv`):**
   - `.\.venv\Scripts\python.exe --version` → `Python 3.12.10`
   - `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` → Exit code `0` (`PySide6-Essentials 6.12.1` and all dependencies satisfied).
   - `.\.venv\Scripts\python.exe -m pip freeze | Set-Content -Path requirements.lock -Encoding utf8` → Exit code `0`.

2. **Full `pytest` suite (`unit` + `integration` + `ui`):**
   - Command: `.\.venv\Scripts\python.exe -m pytest -v`
   - Result: **16 passed, 0 failed, 0 warnings** in `18.70s` (exit code `0`):
     - `tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip` — **PASSED**
     - `tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_repeated_construction` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families` — **PASSED**
     - `tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers` — **PASSED**
     - `tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_handles_1000_files` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_respects_cancel_token` — **PASSED**

3. **Application launch (`python -m app.main`):**
   - Command: `.\.venv\Scripts\python.exe -m app.main`
   - Result: Launched cleanly, Alembic check completed, `clutterai.log` recorded `INFO | __main__:main:100 - ClutterAI window launched`, `Get-Process` observed active window (`MainWindowTitle: ClutterAI`, `MainWindowHandle: 5376812`), and `CloseMainWindow()` closed it cleanly with exit code `0`.

4. **Interactive Display Verification Checklist (requires manual desktop interaction):**
   - Window drag (`startSystemMove`) — **Not verified**
   - Windows snap layouts / edge snap — **Not verified**
   - Edge resize cursor (`WM_NCHITTEST` hover/drag) — **Not verified**
   - Double-click title bar maximize/restore — **Not verified**
   - Daylight / Night desk theme visual look — **Not verified**
   - 125% / 150% DPI scaling layout check — **Not verified**

---

## 5. Definition of Done Check

- [x] `python -m app.main` opens the themed window — **Yes** (launched `.\.venv\Scripts\python.exe -m app.main`, confirmed `ClutterAI` window handle `5376812` and log `ClutterAI window launched`, closed with exit code `0`).
- [ ] Selecting a folder scans it without freezing the UI — **Not verified** (requires interactive desktop scan run; code and background worker implemented).
- [ ] Results show name, extension, size, and counts — **Not verified** (interactive screen flow not verified; `ScanFileTableModel` + `ScanFilterProxyModel` verified in unit/UI tests).
- [x] The session is saved in SQLite — **Yes** (verified end-to-end via `tests/integration/test_scan_db.py`).
- [x] `pytest` run and results reported — **Yes** (16/16 passed in `18.70s`, 0 warnings).

---

## 6. Deviations from Architecture.md or Design.md

1. **Launch Bug & Fix (`MainWindow` initialization & Win32 frameless behavior):**
   - **Bug:** `_build_title_bar()` called `bar.installEventFilter(self)` before creating `QHBoxLayout(bar)` and before `self._title_bar` was assigned, causing `AttributeError` inside `MainWindow.eventFilter` during layout events (`SystemError: <class 'PySide6.QtWidgets.QHBoxLayout'> returned NULL without setting an exception`), which cascaded into `pytest-qt` teardown (`INTERNALERROR`) and `sys.excepthook`.
   - **Fix:** Initialized `self._title_bar: QWidget | None = None` before child creation; moved `installEventFilter(self)` to after `_build_title_bar()` returns; guarded `eventFilter` against `None`/unrelated objects and ended with `super().eventFilter`; replaced manual drag with `windowHandle().startSystemMove()` on `MouseMove`; replaced manual mouse edge resize with Win32 `nativeEvent` (`WM_NCHITTEST`); enabled `setRetainSizeWhenHidden(True)` on `_title_progress`; synced maximize glyph in `changeEvent`; made `sys.excepthook` defensive in `app/main.py`; switched `requirements.txt` to `PySide6-Essentials>=6.8,<7`.
2. **`skipped_files` column on `scan_sessions`:** Added `skipped_files` (`Integer`, default `0`) to `ScanSession` and migration `0001_initial_scan_tables` (not listed in `Architecture.md` section 6) so reopening a saved session displays the skipped count required by `Design.md` 6.2.
3. **Early Sprint 1 `SettingsScreen` + `SettingsService`:** Implemented minimal Appearance theme selection in `app/ui/settings.py` and `app/services/settings_service.py` (slated for M7 in `Architecture.md` section 13) to satisfy M1's theme override requirement.
4. **Bundled static fonts:** Bundled static `.ttf` weights from Google Fonts (`Bricolage Grotesque`, `Hanken Grotesk`, `JetBrains Mono`) plus `OFL.txt` in `resources/fonts/` instead of variable fonts because Qt does not handle variable-font weight axes reliably.
5. **Python version:** `.venv` uses **Python 3.12.10** with `PySide6-Essentials 6.12.1`.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 2

- **Interactive display checks pending:** Manually test window drag, Windows snap, `WM_NCHITTEST` edge resize cursors, double-click maximize, Daylight/Night desk appearance, 125%/150% DPI scaling, and interactive folder scanning in a live desktop session.
- **Add `ScanService.start_scan` async worker integration test** covering `QThreadPool` completion and `CancelToken` through `ScanService`.
- **Sprint 2 (M3 + M3b):** Implement `extractors/*`, `ocr/ocr_engine.py`, `ExtractionService`, `rule_engine.py`, `sensitive_detector.py`, `classifier.py`, `ClassificationService`, `classifications` table migration, and `ui/classification_review.py`.

---

## 8. How to Run

```powershell
# 1. Create and activate virtual environment (Python 3.12)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime + dev/test dependencies
python -m pip install -r requirements-dev.txt

# 3. Apply database migrations (%LOCALAPPDATA%\ClutterAI\clutterai.db)
alembic upgrade head

# 4. Launch ClutterAI
python -m app.main

# 5. Run full test suite (unit + integration + UI)
python -m pytest -v
```

---

## 9. Invariant Check (I1–I3)

- **I1 (UI never touches filesystem; UI calls services only):** Confirmed. `tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers` **PASSED**, verifying no module under `app/ui/` imports `os`, `shutil`, `app.safety`, `app.core`, `app.extractors`, `app.ocr`, `app.ai`, or `app.db`.
- **I2 (Only `ExecutionService` and `UndoService` may modify user files):** Confirmed. Neither `ExecutionService` nor `UndoService` performs any moves in Sprint 1; `app/safety/fs_ops.py` remains an unimplemented stub.
- **I3 (Scan is read-only):** Confirmed. `FolderScanner` and `ScanService` only perform `os.scandir` / `stat` / `mimetypes.guess_type` reads and write scan metadata strictly to ClutterAI's SQLite database.
- **Core isolation:** `tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6` **PASSED**.
