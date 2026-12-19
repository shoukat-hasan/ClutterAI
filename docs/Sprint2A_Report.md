# ClutterAI — Sprint 2A Report (UI Polish + Extraction + OCR + ExtractionService)

## 1. Scope

- **Milestone:** Sprint 2A — Part 0 (UI Review Fixes), Part 1 (Document Extractors), Part 2 (Tesseract OCR Engine & Settings), Part 3 (DB Migration 0002 & `ExtractionService`), Part 4 (`Read documents` UI step)
- **Date:** 2026-12-19
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`), `pypdf 7.4.1`, `pypdfium2 5.15.2`
- **Explicitly left out:**
  - Local rule engine, sensitive detector, classifier, and Review screen (M3b)
  - Cloud AI / Groq client, privacy gate, prompts, response validation (M7)
  - Organization plan builder and Drift view (M4)
  - File moves, `fs_ops`, `OperationExecutor`, Seal, Undo, Crash recovery (M5–M6)

---

## 2. Files Created or Modified

### Config, Architecture & Dependencies
- `Architecture.md` — Recorded PDF stack decision in sections 3 and 15 (`pypdf` for text + `pypdfium2` for OCR page rendering; PyMuPDF rejected due to AGPL).
- `requirements.txt` — Added `pypdfium2>=4.30`.
- `requirements-dev.txt` — Added `reportlab>=4.2` for programmatic PDF test fixtures.
- `requirements.lock` — Regenerated from a clean `.venv` install of `requirements.txt` (0 `WebEngine`, `Addons`, or `PySide6==` entries).
- `app/config.py` — Added extraction & OCR constants (`MAX_TEXT_CHARS`, `MAX_PDF_TEXT_PAGES`, `MAX_OCR_PAGES_PER_PDF`, `OCR_RENDER_SCALE`, `OCR_TIMEOUT_S`, `MIN_TEXT_CHARS_PER_PAGE`, `MIN_OCR_CHARS`, size limits per file group, `get_max_file_size_bytes`).
- `app/context.py` — Wired `ExtractionService` into `AppContext` and `build_app_context`.
- `app/domain/models.py` — Updated `ExtractionResult` docstring with allowed `error_code` values (`password_protected`, `corrupt`, `ocr_unavailable`, `no_text`, `empty`, `too_large`, `io_error`).

### Extractors & OCR
- `app/extractors/text_utils.py` — Shared `normalize_text` (strips control chars, normalizes whitespace, caps at `MAX_TEXT_CHARS`) and `preflight_file` (existence, empty, size cap checks).
- `app/extractors/pdf_extractor.py` — `pypdf.PdfReader(strict=False)` text extraction with empty-password decrypt attempt and selective `pypdfium2` + `OcrEngine` fallback (never OCRs PDFs that already have text; closes all handles).
- `app/extractors/docx_extractor.py` — Extracts paragraphs and table cells via `python-docx` with context-managed file handle.
- `app/extractors/xlsx_extractor.py` — Extracts sheet names + first 50 rows x 20 cols of first 3 sheets via `openpyxl` `read_only=True, data_only=True` and `wb.close()` in `finally`.
- `app/extractors/pptx_extractor.py` — Extracts text frames and tables from the first 30 slides via `python-pptx`.
- `app/extractors/text_extractor.py` — Reads first 100 KB of `.txt`/`.csv` with `utf-16`/`utf-8-sig`/`cp1252` decoding and CSV header + 20-row cap.
- `app/extractors/image_extractor.py` — Pillow EXIF transpose, grayscale conversion, downscaling to max side 3000, and OCR (`MIN_OCR_CHARS` threshold, `no_text` for photo-like images).
- `app/extractors/registry.py` — Maps only `SUPPORTED_EXTENSIONS` to read-only extractor instances.
- `app/ocr/ocr_engine.py` — `OcrEngine`, `OcrStatus`, `OcrOutput`; discovers Tesseract (`settings.tesseract_path`, `PATH`, `C:\Program Files\Tesseract-OCR\tesseract.exe`), enforces module-level semaphore cap of 2 concurrent OCR calls and `OCR_TIMEOUT_S`, never crashes when missing.

### Database & Services
- `app/db/models.py` — Added `page_count` and `used_ocr` columns on `FileRecord`.
- `app/db/repositories.py` — Added `get_file_record`, `mark_session_files_pending`, and `update_file_extraction`.
- `app/db/migrations/versions/0002_extraction_columns.py` — Migration 0002 adding extraction metadata columns (`extraction_error`, `page_count`, `used_ocr`, `text_excerpt_hash` if absent) without storing extracted text.
- `app/services/scan_service.py` — Extended `ScannedFileItem` with `extraction_error`, `page_count`, and `used_ocr`.
- `app/services/settings_service.py` — Added `get_ocr_status()` and `set_tesseract_path()` with executable validation.
- `app/services/extraction_service.py` — Implemented `ExtractionService`, `ExtractionSummaryDTO`, `PreviewDTO`, `ExtractionError`, `ThreadPoolExecutor(4)` with per-thread DB sessions, 10/s throttled progress via `JobRunner`, `CancelToken`, and read-only on-demand `get_preview(file_id)`.

### UI & Resources
- `resources/fonts/` — Pruned unused static font files, keeping only `BricolageGrotesque-SemiBold.ttf`, `BricolageGrotesque_Condensed-SemiBold.ttf`, `HankenGrotesk-{Regular,Medium,SemiBold}.ttf`, `JetBrainsMono-{Regular,Medium}.ttf`, and each `OFL.txt`.
- `app/ui/fonts.py` — Logs resolved `display`, `ui`, and `mono` font family names at startup.
- `app/ui/theme.py` — Added `on-primary` token (`#FFFFFF` / `#0E0D26`), blended `disabled-ink` (~55%+, >= 3:1 against `bg`), WCAG contrast helpers, `_ClutterFocusStyle` (`PE_FrameFocusRect` suppression + 2px `primary` keyboard-only focus ring), zero-horizontal padding on `TertiaryButton`, and updated `QSS`.
- `app/ui/stage_bar.py` — Set `Qt.FocusPolicy.TabFocus` on stage bar buttons.
- `app/ui/mode_strip.py` — Enabled `WA_StyledBackground` and explicit vertical alignment in the 32px strip.
- `app/ui/dashboard.py` — Aligned `_recent_container` left margin (`0`) with headings.
- `app/ui/main_window.py` — Wired `ExtractionService`, `ModeStrip` extraction state (`"Read-only. Reading documents on this PC."`), `WA_StyledBackground` on `_title_bar`, `TabFocus` on window controls, and cleared startup focus.
- `app/ui/scan_results.py` — Added `"Read documents"` primary button, inline progress + Cancel bar, `"Reading"` column (`Read`, `Read with OCR`, `No text`, `Couldn't read`), Design.md section 7 tooltips by `error_code`, status summary line, and status filters in the filter rail.
- `app/ui/settings.py` — Added `"OCR"` section showing `"Found (version, eng)"` / `"Not found"`, executable path field, `Browse…`, and `Auto-detect` wired to `SettingsService`.

### Tests & Documentation
- `tests/unit/test_theme_contrast.py` — Contrast tests for `ink/bg`, `ink-soft/surface`, `on-primary/primary` (>= 4.5) and `disabled-ink/bg` (>= 3.0) in both themes.
- `tests/unit/test_architecture_imports.py` — Added AST test `test_no_destructive_file_ops_outside_fs_ops` with documented `APP_DATA_WRITER_ALLOWLIST`.
- `tests/unit/test_extractors.py` — Unit tests for all extractors, encodings, PDF error modes, OCR skips, and Windows file-handle release (`rename` + `unlink`).
- `tests/integration/test_extraction_service.py` — Migration 0002 roundtrip, 20 mixed fixtures `ExtractionService` test, cancellation test, `PreviewDTO` check, and `SettingsService` path validation test.
- `tests/ui/test_shell_smoke.py` — Added tests for `"Reading"` column labels/tooltips, status filter, `"Read documents"` button visibility, `SettingsScreen` OCR section, and `StageBar` `TabFocus`.
- `docs/Sprint2A_Report.md` — This Sprint 2A report.

---

## 3. Implementation Checklist

- **PDF stack decision + Architecture.md + lockfile:** **Done** — `Architecture.md` updated; `pypdfium2` in `requirements.txt`, `reportlab` in `requirements-dev.txt`; clean `requirements.lock` verified (`0` `WebEngine`/`Addons`/`PySide6==` entries).
- **Part 0.1–0.7 UI fixes + contrast tests:** **Done** — `on-primary`, `disabled-ink`, `TabFocus` + `_ClutterFocusStyle` focus ring, `ModeStrip` `WA_StyledBackground`, Dashboard left alignment, pruned static fonts + startup logging, and `test_theme_contrast.py` passing. *(Visual appearance on a live desktop marked Not verified below.)*
- **Part 1 Extractors (`app/extractors/*`):** **Done** — `text_utils`, `pdf_extractor`, `docx_extractor`, `xlsx_extractor`, `pptx_extractor`, `text_extractor`, `image_extractor`, and `registry` implemented without `PySide6`, releasing all file handles.
- **Part 2 OCR Engine + Settings OCR UI:** **Done** — `OcrEngine` with path lookup, `status()`, semaphore(2), timeout, and `SettingsScreen` OCR panel backed by `SettingsService` validation.
- **Part 3 DB Migration 0002 + `ExtractionService`:** **Done** — `0002_extraction_columns` migrated cleanly; `ExtractionService` runs `ThreadPoolExecutor(4)` with per-thread sessions, 10/s progress throttling, `CancelToken`, `get_summary`, and read-only `get_preview`.
- **Part 4 UI (`scan_results.py` `"Read documents"` flow):** **Done** — `"Read documents"` button, progress/cancel bar, `"Reading"` column + Design.md section 7 tooltips, summary counts, status filters, `ModeStrip` copy, and disabled `Review`/`Plan`/`Apply`.

---

## 4. Test Results

1. **Full `pytest` suite (`.\.venv\Scripts\python.exe -m pytest -v`):**
   - Result: **35 passed, 1 skipped, 0 warnings** in `38.38s` (exit code `0`):
     - `tests/integration/test_extraction_service.py::test_migration_0002_and_extraction_service_20_mixed_fixtures` — **PASSED**
     - `tests/integration/test_extraction_service.py::test_extraction_service_cancellation` — **PASSED**
     - `tests/integration/test_extraction_service.py::test_settings_service_validates_tesseract_path` — **PASSED**
     - `tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip` — **PASSED**
     - `tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_main_window_repeated_construction` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_reading_column_labels_tooltips_and_status_filter` — **PASSED**
     - `tests/ui/test_shell_smoke.py::test_scan_results_shows_read_documents_and_settings_ocr_section` — **PASSED**
     - `tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers` — **PASSED**
     - `tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6` — **PASSED**
     - `tests/unit/test_architecture_imports.py::test_no_destructive_file_ops_outside_fs_ops` — **PASSED**
     - `tests/unit/test_extractors.py::test_docx_extractor_and_handle_release` — **PASSED**
     - `tests/unit/test_extractors.py::test_xlsx_extractor_and_handle_release` — **PASSED**
     - `tests/unit/test_extractors.py::test_pptx_extractor_and_handle_release` — **PASSED**
     - `tests/unit/test_extractors.py::test_text_extractor_encodings[utf-8]` — **PASSED**
     - `tests/unit/test_extractors.py::test_text_extractor_encodings[utf-16]` — **PASSED**
     - `tests/unit/test_extractors.py::test_text_extractor_encodings[cp1252]` — **PASSED**
     - `tests/unit/test_extractors.py::test_csv_extractor_header_and_row_cap` — **PASSED**
     - `tests/unit/test_extractors.py::test_pdf_text_extractor_does_not_invoke_ocr` — **PASSED**
     - `tests/unit/test_extractors.py::test_pdf_encrypted_corrupt_blank_and_oversize` — **PASSED**
     - `tests/unit/test_extractors.py::test_pdf_scanned_reports_ocr_unavailable_when_missing` — **PASSED**
     - `tests/unit/test_extractors.py::test_ocr_scanned_pdf_and_images_when_tesseract_present` — **SKIPPED** (`Tesseract OCR executable not found`)
     - `tests/unit/test_extractors.py::test_registry_supports_only_configured_extensions` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_handles_1000_files` — **PASSED**
     - `tests/unit/test_scanner.py::test_scanner_respects_cancel_token` — **PASSED**
     - `tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[daylight-tokens0]` — **PASSED**
     - `tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[night_desk-tokens1]` — **PASSED**

2. **App launch & DB migration (`0002_extraction_columns`):**
   - Startup check ran `Running upgrade 0001_initial_scan_tables -> 0002_extraction_columns`, logged `Resolved UI fonts: display='Bricolage Grotesque', ui='Hanken Grotesk', mono='JetBrains Mono'`, and `.\.venv\Scripts\python.exe -m app.main` logged `ClutterAI window launched`.

3. **Live Desktop Verification Checklist:**
   - `"Read documents"` on a real folder via interactive GUI — **Not verified**
   - UI freeze check during live interactive extraction — **Not verified**
   - Keyboard focus ring visual rendering — **Not verified**
   - `ModeStrip` visual alignment and background rendering — **Not verified**
   - Daylight / Night desk live theme appearance — **Not verified**

---

## 5. Definition of Done Check

- [x] `python -m pytest` passes with no warnings (skips allowed only for Tesseract-dependent tests) — **Yes** (`35 passed, 1 skipped, 0 warnings` in `38.38s`; skipped test requires Tesseract binary).
- [x] `python -m app.main` opens — **Yes** (Alembic upgraded to `0002_extraction_columns`, fonts resolved, `ClutterAI window launched` logged).
- [ ] `"Read documents"` button runs `ExtractionService` on a scanned session without freezing the UI — **Not verified** interactively on a live desktop (`ScanResultsScreen` button visibility and `ExtractionService` 20-file threaded run verified separately in automated tests).

---

## 6. Deviations from Architecture.md or Design.md

1. **`_compute_disabled_stage_ink` blend weight:** Starting from `0.55`, the helper steps up slightly as needed so `disabled-ink` achieves >= `3.05:1` WCAG contrast against `bg` in both Daylight and Night desk themes (`0.55` exact fell slightly under `3.0:1`).
2. **Stored error codes in `files.extraction_error`:** `ExtractionService` stores canonical `error_code` strings (`password_protected`, `corrupt`, `ocr_unavailable`, etc.) in `files.extraction_error`, and the UI maps them to `Design.md` section 7 copy for tooltips so `get_summary()` can count `by_error_code` directly from SQLite without adding another column.
3. **5-column table header:** Kept `"Reading"` as the 5th column in `ScanResultsScreen` (instead of adding a 6th column) to display `Read`, `Read with OCR`, `No text`, and `Couldn't read` cleanly within `1100x700`.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 2B

- **Tesseract OCR not installed on build host:** Install Tesseract (`eng`) to execute `test_ocr_scanned_pdf_and_images_when_tesseract_present` unskipped and verify Settings OCR `"Found"` state live.
- **Manual desktop QA pending:** Visually inspect focus ring, `ModeStrip`, Daylight/Night desk themes, and live `"Read documents"` flow on a large real folder.
- **Sprint 2B (M3b):** Implement `core/rule_engine.py`, `core/sensitive_detector.py`, `core/classifier.py`, `services/classification_service.py`, `classifications` Alembic migration, and `ui/classification_review.py` (with `get_preview` integration).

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

# 5. Run full test suite
python -m pytest -v
```

---

## 9. Invariant Check (I1–I3)

- **I1 (UI never touches filesystem; UI calls services only):** Confirmed. `test_ui_does_not_import_forbidden_layers` **PASSED**; `SettingsScreen` delegates Tesseract path validation to `SettingsService`, and `ScanResultsScreen` uses `ScanService` and `ExtractionService` only (`PreviewDTO` returns bytes, never paths/handles for UI to open).
- **I2 & I5 (Only `app/safety/fs_ops.py` may move/rename/delete user files):** Confirmed. AST test `test_no_destructive_file_ops_outside_fs_ops` **PASSED**.
- **I3 (Scan and extraction are read-only):** Confirmed. Extractors and `ExtractionService` open user files read-only, release all handles immediately, and never store extracted text in SQLite (only `text_excerpt_hash`).
- **Core & extractor isolation:** `test_core_and_extractors_do_not_import_pyside6` **PASSED**.
