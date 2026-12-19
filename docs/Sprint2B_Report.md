# ClutterAI — Sprint 2B Report (Local Rules + Sensitive Detector + Classifier + Review UI)

## 1. Scope

- **Milestone:** Sprint 2B (M3b) — `pypdfium2` thread-safety lock, per-file timing, single-pass `ClassificationService.analyze_session`, filename sanitizer, sensitive detector, data-driven rule engine, local classifier, migration 0003, and Review screen.
- **Date:** 2026-12-19
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`), Tesseract `v5.5.3.20260724` (`C:\Program Files\Tesseract-OCR\tesseract.EXE`, languages: `ara`, `eng`, `equ`, `hin`, `osd`, `urd`)
- **Explicitly left out:**
  - Groq client, cloud consent/gate, prompts, response validation (M7)
  - Organization plan builder, Drift view, plan transitions (M4)
  - File moves, `fs_ops`, `OperationExecutor`, Seal, Undo, Crash recovery (M5–M6)

---

## 2. Files Created or Modified

### Extractors & Carry-over Fixes (Part 0)
- `app/extractors/pdfium_render.py` — Module-level `_PDFIUM_LOCK` (`threading.Lock`) serializing all `pypdfium2` open/render/close calls (`render_pdf_pages`, `render_pdf_thumbnail_png`).
- `app/extractors/pdf_extractor.py` — Switched PDF OCR rendering to `render_pdf_pages` under `_PDFIUM_LOCK`.

### Core & Domain (Part 2 — no PySide6, read-only)
- `app/config.py` — Added `DEFAULT_LOCAL_ONLY` set of local-only sensitive categories/subcategories.
- `app/domain/categories.py` — Added `Needs_Review` under `Other` (`Other > Needs_Review`) plus `format_category_label` and `is_valid_category`.
- `app/core/filename.py` — Implemented `sanitize_filename(name)` per Windows path rules (strips invalid/control chars, trailing dots/spaces, prefixes reserved names `CON`/`PRN`/`AUX`/`NUL`/`COM1-9`/`LPT1-9`, enforces max 255 chars and lowercase extension).
- `app/core/sensitive_detector.py` — Implemented `SensitiveDetector.scan(text) -> SensitiveFlags(types, count)` detecting dashed CNIC, contextual undashed 13-digit CNIC (`cnic|nic|identity` within 40 chars), Pakistani IBAN (spaces allowed), contextual 10–20 digit account/card runs, and passport keywords without ever returning or logging matched values.
- `app/core/rule_data.py` — Data-driven `DOCUMENT_RULES` covering 33 document types across all 9 categories (`Finance`, `Personal`, `Education`, `Work`, `Legal`, `Health`, `Travel`, `Business`) including Pakistan-specific utility, telecom, tax (`FBR`/`NTN`/`STRN`), NADRA/CNIC, HEC, and bank signals, validated against `CATEGORY_TREE`.
- `app/core/rule_engine.py` — Implemented `RuleEngine.score(text, filename)` with NFKC + lowercase + collapsed-whitespace normalization, precompiled word-boundary regexes, `1 - product(1 - weight)` capped at `0.97`, `-0.15` ambiguity penalty when runner-up is within `0.15`, returning top 3 `RuleCandidate`s.
- `app/core/classifier.py` — Implemented `DocumentClassifier.classify(scanned_file, extraction_result)` (local-only): maps failed extraction to `Other > Needs_Review` with plain-word `error_code` reasons, routes `<0.70` to `Other > Needs_Review` (`"Might be: <doc>"`), computes `sensitive` locally, and sets `suggested_filename = sanitize_filename(...)`.

### Database & Services (Part 1 & Part 3)
- `app/db/models.py` — Added `ClassificationRecord` (`classifications` table) with `sensitive`, `is_current`, `is_reviewed`, `file_id` index, `(file_id, is_current)` index, and partial unique index `uq_classifications_current_per_file` (`WHERE is_current = 1`).
- `app/db/migrations/versions/0003_classifications_table.py` — Alembic migration `0003_classifications_table` creating `classifications` and its indexes.
- `app/db/repositories.py` — Added `get_current_classification`, `has_manual_current_classification`, `insert_classification` (flips prior current row in same transaction), `list_current_for_session`, `get_classification_counts_by_band`, `accept_classification`, and `accept_all_confident`.
- `app/services/extraction_service.py` — Added per-file `extract_one` timing (`DEBUG` elapsed ms), `INFO` summary timing + `duration_seconds` on `ExtractionSummaryDTO`, and reused locked `render_pdf_thumbnail_png`.
- `app/services/classification_service.py` — Implemented `ClassificationService`, `AnalysisSummaryDTO`, and `ReviewItemDTO`; `analyze_session(session_id)` runs single-pass extract → classify → persist extraction + classification → discard text across `ThreadPoolExecutor(4)` with per-thread sessions, `CancelToken`, 10/s progress throttling via `JobRunner`, and per-file `DEBUG` / run `INFO` timings; exposes `list_items`, `get_counts`, `accept`, `accept_all_confident`, and `set_category` (preserving manual rows on re-analysis).
- `app/context.py` — Wired `ClassificationService` into `AppContext` and `build_app_context`.

### UI (Part 4 — calls services only)
- `app/ui/theme.py` — Added `tab-*` tokens, `CATEGORY_TAB_LABEL_COLORS`, `compute_tab_label_color`, and `get_category_tab_colors` guaranteeing `>= 4.5:1` contrast for every category tab label.
- `app/ui/widgets/index_tab.py` — Custom `QPainterPath` folder-tab chip (8px top corners, 0px bottom corners) and `IndexTabWidget`.
- `app/ui/widgets/confidence_mark.py` — Custom `QPainter` three-state confidence mark (solid dot / marker highlight dot / dashed circle) with exact score tooltip (`ConfidenceMarkWidget`).
- `app/ui/widgets/lock_badge.py` — Custom `QPainter` lock-on-device glyph and `LockBadgeWidget` (`"Stays on this PC"`).
- `app/ui/widgets/document_row_delegate.py` — Extended `DocumentRowDelegate` to paint 4px `marker` left edge on `Needs Review` rows, category index tab, confidence mark, and sensitive lock glyph with zero per-row widgets.
- `app/ui/classification_review.py` — Implemented master/detail `ClassificationReviewScreen` with `ReviewTableModel`, `ReviewFilterProxyModel`, filter selector (`All`, `Confident`, `Worth a look`, `Needs review`, `Couldn't read`), `"Accept all N confident files"`, `ExtractionService.get_preview` text/thumbnail display, `"Looks like: ..."`, `"Because: ..."`, `"Matched on this PC"`, `Accept`, `Change category` menu (`CATEGORY_TREE`), and keyboard shortcuts (`Up/Down`, `Enter`, `C`, `Space`).
- `app/ui/scan_results.py` — Updated `"Read documents"` button to run `ClassificationService.analyze_session(session_id)`.
- `app/ui/main_window.py` — Wired `ClassificationReviewScreen`, enabled `Review` stage in `StageBar` upon analysis completion (keeping `Plan` and `Apply` disabled), and kept `ModeStrip` read-only.

### Tests & Documentation
- `tests/unit/test_theme_contrast.py` — Added `test_category_tab_label_contrast_ratios` covering all 10 category tabs.
- `tests/unit/test_extractors.py` — Added `test_pdfium_8_threads_over_3_scanned_pdfs_no_crash` (8 threads, 3 scanned PDFs, mocked OCR).
- `tests/unit/test_classification_core.py` — Added unit tests for `sanitize_filename`, `SensitiveDetector`, 43 synthetic texts across all 9 categories (`RuleEngine`), one-keyword/ambiguity/unknown checks, and `DocumentClassifier`.
- `tests/integration/test_classification_service.py` — Added migration 0003 + 20-fixture `ClassificationService` test (counts, corrupt tolerance, raw SQLite byte grep proving no extracted text stored, manual override preservation, unique `is_current=1`) and cancellation test.
- `tests/ui/test_shell_smoke.py` — Updated `ScanResultsScreen` test constructor argument for `ClassificationService`.
- `tests/ui/test_review_screen.py` — Added UI tests for review filters, `Accept`, `Accept all` excluding `Needs Review`, `Change category`, keyboard accept, and `MainWindow` stage enabling.
- `docs/Sprint2B_Report.md` — This Sprint 2B report.

---

## 3. Implementation Checklist

- **Part 0.1 `pypdfium2` global lock + 8-thread test:** **Done** — `_PDFIUM_LOCK` wraps all `pypdfium2` calls; 8-thread test passed.
- **Part 0.2 Per-file timing + run duration:** **Done** — `DEBUG` elapsed ms logged per file; `INFO` duration + count logged; `duration_seconds` included on summary DTOs.
- **Part 1 Single-pass `ClassificationService.analyze_session`:** **Done** — Extracts in memory (reusing `ExtractionService.extract_one` + OCR semaphore), classifies, persists status + classification, discards text; `"Read documents"` triggers it; `get_preview` preserved.
- **Part 2 Core (`filename`, `sensitive_detector`, `rule_data`, `rule_engine`, `classifier`):** **Done** — All pure Python (no `PySide6`), read-only, 33 document rules over all 9 categories.
- **Part 3 Migration 0003 + Repositories + `ClassificationService`:** **Done** — Partial unique index `uq_classifications_current_per_file`, manual override preservation, `accept`/`accept_all_confident`/`set_category` DTOs.
- **Part 4 Review UI + Widgets + StageBar wiring:** **Done** — Category tab contrast tokens, `IndexTabWidget`, `ConfidenceMarkWidget`, `LockBadgeWidget`, `DocumentRowDelegate`, `ClassificationReviewScreen`, `StageBar` Review enablement. *(Live interactive desktop behavior marked Not verified below.)*

---

## 4. Test Results

1. **Tesseract OCR verification on this host:**
   - `OcrEngine().status()` → `OcrStatus(found=True, path='C:\\Program Files\\Tesseract-OCR\\tesseract.EXE', version='v5.5.3.20260724', languages=('ara', 'eng', 'equ', 'hin', 'osd', 'urd'))`
   - `test_ocr_scanned_pdf_and_images_when_tesseract_present` **RAN and PASSED** (0 skipped tests).

2. **Exact `pytest` output (`.\.venv\Scripts\python.exe -m pytest -v`):**
```text
============================= test session starts =============================
platform win32 -- Python 3.12.10, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\Dell\OneDrive\Pictures\ClutterAI\.venv\Scripts\python.exe
cachedir: .pytest_cache
hypothesis profile 'default'
PySide6 6.12.1 -- Qt runtime 6.12.1 -- Qt compiled 6.12.1
rootdir: C:\Users\Dell\OneDrive\Pictures\ClutterAI
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, hypothesis-6.177.1, qt-4.5.0
collecting ... collected 103 items

tests/integration/test_classification_service.py::test_migration_0003_and_classification_20_fixtures_no_text_in_db PASSED [  0%]
tests/integration/test_classification_service.py::test_classification_service_cancellation PASSED [  1%]
tests/integration/test_extraction_service.py::test_migration_0002_and_extraction_service_20_mixed_fixtures PASSED [  2%]
tests/integration/test_extraction_service.py::test_extraction_service_cancellation PASSED [  3%]
tests/integration/test_extraction_service.py::test_settings_service_validates_tesseract_path PASSED [  4%]
tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip PASSED [  5%]
tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip PASSED [  6%]
tests/ui/test_review_screen.py::test_review_screen_filters_accept_bulk_and_change_category PASSED [  7%]
tests/ui/test_review_screen.py::test_review_keyboard_accept_and_main_window_stage_enabling PASSED [  8%]
tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states PASSED [  9%]
tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size PASSED [ 10%]
tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows PASSED [ 11%]
tests/ui/test_shell_smoke.py::test_main_window_repeated_construction PASSED [ 12%]
tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort PASSED [ 13%]
tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes PASSED [ 14%]
tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families PASSED [ 15%]
tests/ui/test_shell_smoke.py::test_reading_column_labels_tooltips_and_status_filter PASSED [ 16%]
tests/ui/test_shell_smoke.py::test_scan_results_shows_read_documents_and_settings_ocr_section PASSED [ 17%]
tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers PASSED [ 18%]
tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6 PASSED [ 19%]
tests/unit/test_architecture_imports.py::test_no_destructive_file_ops_outside_fs_ops PASSED [ 20%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[CON.pdf-<lambda>] PASSED [ 21%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[prn.TXT-<lambda>] PASSED [ 22%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[LPT1.docx-<lambda>] PASSED [ 23%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[report. . .-<lambda>] PASSED [ 24%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[bad<>:"/\\|?*name.PDF-<lambda>] PASSED [ 25%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[raw_name5-<lambda>] PASSED [ 26%]
tests/unit/test_classification_core.py::test_sensitive_detector_positives_negatives_and_no_leaks PASSED [ 27%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[K-Electric bill consumer number 4001293 units consumed 350 meter reading 18200 due date 15-ke_electricity.pdf-Finance-confident] PASSED [ 28%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[LESCO electricity billing statement consumer number 99123 units consumed 420-bill_dec.pdf-Finance-worth_a_look] PASSED [ 29%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SSGC gas charges MMBTU 2.4 meter rent 40 due date 20-ssgc_gas.pdf-Finance-confident] PASSED [ 30%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SNGPL gas bill gas charges 3200 MMBTU 1.8 meter rent 50-gas.pdf-Finance-confident] PASSED [ 31%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[KWSC water and sewerage charges water charges 950 gallons 4000-water_bill.pdf-Finance-confident] PASSED [ 32%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[PTCL broadband internet fiber internet 50 Mbps charges-ptcl_internet.pdf-Finance-worth_a_look] PASSED [ 33%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[StormFiber fiber internet broadband invoice 100 Mbps-stormfiber_internet.pdf-Finance-worth_a_look] PASSED [ 33%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Jazz postpaid bill mobile charges 1800 sim number 0300-jazz_mobile.pdf-Finance-confident] PASSED [ 34%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HBL statement of account opening balance 50000 closing balance 75000 IBAN PK12-hbl_bank_statement.pdf-Finance-confident] PASSED [ 35%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Meezan statement of account opening balance 120000 closing balance 140000-statement.pdf-Finance-confident] PASSED [ 36%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Sales tax invoice invoice number INV-99 STRN 123456 subtotal 40000 billing address-sales_invoice.pdf-Finance-confident] PASSED [ 37%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[FBR income tax return NTN 4455667 withholding challan tax year 2026-fbr_tax_return.pdf-Finance-confident] PASSED [ 38%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Payment receipt paid in full amount received 15000 transaction reference TX99-payment_receipt.pdf-Finance-confident] PASSED [ 39%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[NADRA National Identity Card CNIC identity number date of expiry-nadra_cnic.pdf-Personal-confident] PASSED [ 40%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Machine readable passport passport number issuing authority nationality-my_passport.pdf-Personal-confident] PASSED [ 41%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Family Registration Certificate birth certificate marital status-frc_certificate.pdf-Personal-confident] PASSED [ 42%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Nikahnama marriage registration certificate marital status guardian-nikahnama_certificate.pdf-Personal-worth_a_look] PASSED [ 43%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Personal correspondence dear friend yours sincerely warm regards-personal_letter.docx-Personal-worth_a_look] PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HEC academic transcript CGPA 3.85 credit hours 132 semester Fall-hec_transcript.pdf-Education-confident] PASSED [ 45%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Conferred the degree Bachelor of Science university graduation diploma-bs_degree.pdf-Education-confident] PASSED [ 46%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Master of Science conferred the degree university graduation-ms_degree.pdf-Education-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Assignment submission course code CS-401 roll number 22L-1234 instructor-cs_assignment.docx-Education-worth_a_look] PASSED [ 48%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lecture notes syllabus learning objectives chapter summary-week1_notes.pdf-Education-worth_a_look] PASSED [ 49%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Curriculum vitae work experience professional summary technical skills references available-ali_resume.pdf-Work-confident] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Quarterly report executive summary key performance milestone-q4_report.pdf-Work-confident] PASSED [ 51%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Employment agreement offer of employment probation period monthly salary-job_offer.pdf-Work-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Minutes of meeting action items attendees agenda-weekly_minutes.docx-Work-confident] PASSED [ 53%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Executive summary quarterly report key performance metrics-annual_report.pdf-Work-confident] PASSED [ 54%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Non-disclosure agreement hereinafter witnesseth governing law NDA-client_nda_agreement.pdf-Legal-confident] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Legal notice solemnly affirm advocate notary-legal_notice.pdf-Legal-worth_a_look] PASSED [ 56%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Affidavit solemnly affirm notary advocate legal notice-sworn_notice.pdf-Legal-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Privacy policy terms and conditions data retention compliance-privacy_policy.pdf-Legal-confident] PASSED [ 58%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lab report patient name hemoglobin reference range pathology specimen-cbc_lab.pdf-Health-confident] PASSED [ 59%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Medical prescription patient name dosage 500mg tablet physician-dr_prescription.pdf-Health-confident] PASSED [ 60%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Health insurance claim number policyholder deductible-health_insurance.pdf-Health-confident] PASSED [ 61%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Pathology lab report reference range patient name hemoglobin-blood_lab.pdf-Health-confident] PASSED [ 62%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Boarding pass e-ticket PNR XY123 flight number PK304 departure gate-flight_boarding_ticket.pdf-Travel-confident] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Hotel reservation booking reference BR998 check-in check-out itinerary-hotel_booking.pdf-Travel-confident] PASSED [ 64%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Visa application entry permit embassy consulate-schengen_visa.pdf-Travel-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[E-ticket boarding pass flight number PNR-eticket_ticket.pdf-Travel-confident] PASSED [ 66%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Business proposal quotation scope of work valid until 30 days-vendor_quotation_proposal.pdf-Business-confident] PASSED [ 66%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Purchase order delivery challan PO number dispatched vendor code-po_challan.pdf-Business-confident] PASSED [ 67%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Statement of work client deliverables stakeholders acceptance criteria-project_sow.docx-Business-confident] PASSED [ 68%]
tests/unit/test_classification_core.py::test_rule_engine_one_keyword_ambiguity_and_unknown PASSED [ 69%]
tests/unit/test_classification_core.py::test_classifier_failed_sensitive_and_low_confidence PASSED [ 70%]
tests/unit/test_extractors.py::test_docx_extractor_and_handle_release PASSED [ 71%]
tests/unit/test_extractors.py::test_xlsx_extractor_and_handle_release PASSED [ 72%]
tests/unit/test_extractors.py::test_pptx_extractor_and_handle_release PASSED [ 73%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-8] PASSED [ 74%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-16] PASSED [ 75%]
tests/unit/test_extractors.py::test_text_extractor_encodings[cp1252] PASSED [ 76%]
tests/unit/test_extractors.py::test_csv_extractor_header_and_row_cap PASSED [ 77%]
tests/unit/test_extractors.py::test_pdf_text_extractor_does_not_invoke_ocr PASSED [ 78%]
tests/unit/test_extractors.py::test_pdf_encrypted_corrupt_blank_and_oversize PASSED [ 79%]
tests/unit/test_extractors.py::test_pdf_scanned_reports_ocr_unavailable_when_missing PASSED [ 80%]
tests/unit/test_extractors.py::test_ocr_scanned_pdf_and_images_when_tesseract_present PASSED [ 81%]
tests/unit/test_extractors.py::test_registry_supports_only_configured_extensions PASSED [ 82%]
tests/unit/test_extractors.py::test_pdfium_8_threads_over_3_scanned_pdfs_no_crash PASSED [ 83%]
tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata PASSED [ 84%]
tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files PASSED [ 85%]
tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully PASSED [ 86%]
tests/unit/test_scanner.py::test_scanner_handles_1000_files PASSED       [ 87%]
tests/unit/test_scanner.py::test_scanner_respects_cancel_token PASSED    [ 88%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Business-#3E5C76] PASSED [ 89%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Education-#D98A1F] PASSED [ 90%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Finance-#0E8F8A] PASSED [ 91%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Health-#D2554B] PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Legal-#8A3FC0] PASSED [ 93%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Needs_Review-#E6F23C] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Other-#8A89A6] PASSED [ 95%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Personal-#C2477F] PASSED [ 96%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Travel-#2E8FD0] PASSED [ 97%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Work-#4F7A28] PASSED [ 98%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[daylight-tokens0] PASSED [ 99%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[night_desk-tokens1] PASSED [100%]

============================ 103 passed in 29.76s =============================
```

3. **App launch & migration `0003_classifications_table`:**
   - Alembic upgraded `%LOCALAPPDATA%\ClutterAI\clutterai.db` cleanly (`Running upgrade 0002_extraction_columns -> 0003_classifications_table, Add classifications table for Sprint 2B.`).
   - `MainWindow` constructed/shown cleanly (`MAIN_LAUNCH_RC: 0`) and `python -m app.main` ran cleanly in background (`RUNNING_AFTER_4S:True`).

4. **Live Desktop Verification Checklist:**
   - Interactive `"Read documents"` on a real folder + UI responsiveness under load — **Not verified**
   - Visual look of `ClassificationReviewScreen`, index tabs, confidence marks, lock glyph, and keyboard navigation on a live desktop — **Not verified**

---

## 5. Definition of Done Check

- [x] `pytest` passes without warnings — **Yes** (`103 passed, 0 skipped, 0 warnings` in `29.76s`, including Tesseract OCR test).
- [x] `python -m app.main` opens — **Yes** (Alembic upgraded to `0003_classifications_table`, `MainWindow` launched cleanly).
- [ ] `"Read documents"` analyses a scanned session without freezing the UI — **Not verified** interactively on a live desktop (`ClassificationService.run_analysis_sync` 20-fixture integration test and `ScanResultsScreen` wiring passed in `pytest`).
- [ ] Review stage opens a list with confidence marks and index tabs — **Partially verified** (`test_review_screen.py` verified model, filters, accept, bulk accept, change category, and `StageBar` enabling; visual rendering on a live desktop is **Not verified**).

---

## 6. Deviations from Architecture.md or Design.md

1. **`Other > Needs_Review` in `CATEGORY_TREE`:** Added `"Needs_Review"` as a second subcategory under `"Other"` (`"Other": ("General", "Needs_Review")`) in `app/domain/categories.py` so `Other > Needs_Review` satisfies `CATEGORY_TREE` membership validation while keeping `"Needs_Review": ("Uncertain",)` intact.
2. **Category tab label text colors (`#0E0D26` vs `#FFFFFF`):** `Finance` (`#0E8F8A`) and `Health` (`#D2554B`) only reach `>= 4.5:1` contrast against `#0E0D26` (the Night desk `bg`/`on-primary` token: `4.81` and `4.66`), whereas `#15133A` gave `4.48` and `4.33`. `compute_tab_label_color` selects between `#0E0D26` and `#FFFFFF` so all 10 tabs pass `>= 4.5:1`.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 3 (M4)

- **Manual live-desktop QA pending:** Run an interactive scan + `"Read documents"` + Review flow on a real desktop folder in both Daylight and Night desk themes to visually inspect index tabs, confidence marks, lock glyph, and keyboard shortcuts.
- **Sprint 3 (M4 — Plan & Drift View):** Implement `core/organizer.py`, `services/plan_service.py`, `organization_plans` + `plan_items` migration, and `ui/organization_preview.py` (Drift view).

---

## 8. How to Run

```powershell
# 1. Activate virtual environment (Python 3.12)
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

- **I1 (UI never touches filesystem; UI calls services only):** Confirmed. `test_ui_does_not_import_forbidden_layers` **PASSED**; `ClassificationReviewScreen` obtains previews via `ExtractionService.get_preview` (`PreviewDTO`) and updates categories/accepts via `ClassificationService`.
- **I2 & I5 (Only `app/safety/fs_ops.py` may move/rename/delete user files):** Confirmed. AST test `test_no_destructive_file_ops_outside_fs_ops` **PASSED**.
- **I3 (Scan, extract, classify, and preview are read-only):** Confirmed. `test_migration_0003_and_classification_20_fixtures_no_text_in_db` verified that raw SQLite database bytes contain zero extracted document text; extracted text exists only briefly in memory during single-pass analysis and on-demand previews.
- **Core & extractor isolation:** `test_core_and_extractors_do_not_import_pyside6` **PASSED**.
