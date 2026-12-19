# ClutterAI — Sprint 4 Report (M5: Safe Execution, Journal, Seal Approval, Progress)

## 1. Scope

- **Milestone:** Sprint 4 (M5) — Whole-drive/system-folder & software-project protection, exclusive `fs_ops.py` writer, migration `0005_operations_journal` (`scan_sessions.skipped_projects`, `operations`, `operation_items`), `OperationExecutor`, `ExecutionService`, `SealWidget`, `ExecutionProgressScreen`, and `MainWindow` writing/done/close lifecycle.
- **Date:** 2026-12-19
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`)
- **Explicitly left out:**
  - Undo, History/Rewind timeline, Crash recovery reconciliation (M6)
  - Groq client, cloud consent/gate, prompts, response validation (M7)

---

## 2. Files Created or Modified

### Part 0 — Guards (before any file move)
- `app/config.py` — Added `APP_VERSION`, `MAX_HASH_SIZE_BYTES` (100 MB), `SYSTEM_EXCLUDED_DIR_NAMES`, `PROJECT_EXCLUDED_DIR_NAMES`, `EXCLUDED_DIR_NAMES`, `PROJECT_MARKER_FILES`, `PROJECT_MARKER_GLOBS`, and `WHOLE_DRIVE_OR_SYSTEM_MESSAGE`.
- `app/core/scanner.py` — Added `is_project_marker_name`, `dir_contains_project_marker`, `ScanStats.skipped_projects` / `record_project_skip()`, whole-subtree project skipping, excluded directory skipping, and long-path `\\?\` `os.scandir` helper (stripping the prefix from emitted `ScannedFile.path`).
- `app/safety/path_validator.py` — Defence in depth: refuses drive roots (`C:\`, etc.), user profile root, and system folders with `WHOLE_DRIVE_OR_SYSTEM_MESSAGE`; rejects sources inside `EXCLUDED_DIR_NAMES` (relative to `authorized_root`) or software-project marker folders; added `validate_source_location` for pre-flight validation; added long-path checks and parent caching (`_is_same_or_under_norm` prefix check, `_checked_protected_parents`, `_checked_excluded_parents`, `_resolved_parents`).
- `app/services/scan_service.py` — `_validate_root` enforces `PathValidator(resolved)` and raises `ScanError(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)`; blocks scan starts while `execute` stage is running; persists/exposes `skipped_projects`.
- `app/services/classification_service.py` — Blocks `analyze_session` while `execute` stage is running.
- `app/ui/scan_results.py` — Shows `"Skipped N software project folder(s)"` with tooltip `"Looks like a software project. Moving files out could break it."` when `skipped_projects > 0`.

### Part 1 — Exclusive Writer (`fs_ops.py`) & AST Rule
- `app/safety/fs_ops.py` — Implemented `MoveResult`, `to_long_path` (`\\?\` prefix for Windows paths > 240 chars to cover `CreateDirectoryW`'s 248-char limit and 259-char file paths), `sha256_file` (1 MB streaming chunks), `ensure_dir` (top-down creation returning only newly created directories), `remove_empty_dir` (`os.rmdir` only), and `move_file` (never overwrites; no `os.replace`; same-volume `lexists` + `os.rename`; cross-volume `OSError` copy to `.clutterai_tmp_<uuid>` inside `dst.parent`, verify size + SHA-256, `os.rename` temp -> final, then `os.unlink` source; cleanup temp on any failure before final rename).
- `tests/unit/test_architecture_imports.py` — Expanded forbidden `os` calls (`replace`, `rename`, `remove`, `unlink`, `rmdir`, `mkdir`, `makedirs`) and `shutil` mutation calls (`move`, `rmtree`, `copy`, `copy2`, `copyfile`, `copytree`, `copystat`, `copymode`) so only `app/safety/fs_ops.py` may touch user files (keeping read-only `shutil.which` allowed and avoiding false positives on `str.replace` / `datetime.replace`).

### Part 2 — Database & Domain
- `app/domain/enums.py` — Added `OpStatus.NOT_STARTED` and `OperationStatus` (`executing`, `completed`, `partially_completed`, `failed`).
- `app/db/models.py` — Added `ScanSession.skipped_projects`, `OperationRecord` (`operations`), and `OperationItemRecord` (`operation_items` with indexes `ix_operation_items_operation_id` and `ix_operation_items_status`).
- `app/db/migrations/versions/0005_operations_and_skipped_projects.py` — Revision `0005_operations_journal` upgrading from `0004_plans_and_cloud_only`.
- `app/db/repositories.py` — Updated `finish_scan_session` for `skipped_projects`; added `create_operation`, `get_operation`, `list_operation_items`, `list_move_plan_items_joined` (deterministic ordering), and `count_needs_review_plan_items`.

### Part 3 & Part 4 — Executor, Service & JobRunner
- `app/jobs/job_runner.py` — Added `set_stage_guard(stage, active)` and `is_running(stage)`.
- `app/safety/operation_executor.py` — Implemented `OperationExecutor`, `UnapprovedPlanError`, and `ExecutionResult` following Architecture section 9: rejects unapproved plans, pre-flight validates all move items for `SafetyViolation` before transitioning or moving anything, pre-creates all `operation_items` as `pending`, revalidates source/mtime (2s tolerance)/size/destination free (re-resolving suffix on conflict), hashes non-cloud-only files <= 100 MB, commits `in_progress` before `move_file`, verifies destination size (and hash on cross-volume), commits `done` per item, handles per-file errors as `failed` and continues, lets `SystemExit` propagate for crash semantics, supports `CancelToken` marking remaining `not_started` and plan `partially_completed`, records `created_dirs_json`.
- `app/services/execution_service.py` — Implemented `ExecutionService`, `ExecutionError`, `OperationDTO`, `OperationItemDTO`, `approve_and_execute(plan_id)`, `cancel()`, `is_executing` (global single-run guard synced with `JobRunner` stage guard), and `get_operation(op_id)`.
- `app/context.py` — Wired `ExecutionService` into `AppContext`.

### Part 5 — UI (`Design.md` 5.6 & 6.5)
- `app/ui/widgets/seal.py` — Implemented circular 72px `SealWidget` (`accessibleName="Apply plan"`, `"Hold to apply"`, 1200 ms linear primary ring fill, 200 ms early-release drain, 3-degree stamped impression with 120 ms settle, Space hold, Enter/Return plain confirm dialog fallback, constructor durations, Windows animation setting honored via `ui/motion.py`).
- `app/ui/organization_preview.py` — Placed `SealWidget` bottom right, enabled only for `awaiting_approval` plans, emitting `apply_requested(int)`.
- `app/ui/execution_progress.py` — Implemented calm progress view (big counter `"812 of 1,212"`, current file in mono, Stop button, no extra animation), completion/stopped summary (three numbers: Moved, Left for review, Failed; failures table with error text; stopped copy `"Stopped. X files moved, Y not touched."`; no Undo control).
- `app/ui/main_window.py` — Enabled `Apply` stage when plan is `awaiting_approval`; wired execution start/progress/done/cancelled/failed to `ExecutionProgressScreen` and `ModeStrip` (`writing` marker state with live counter, `done` state with moved/review counts); disabled navigation while executing; added close confirmation `"Files are being moved. Stop and close?"`.

### Tests & Documentation
- `tests/unit/test_scanner.py` — Added `test_scanner_skips_project_markers_and_excluded_dirs`.
- `tests/unit/test_organizer_and_safety.py` — Added `test_fake_project_yields_zero_planned_files_and_validator_rejects`, `test_drive_root_and_profile_root_refused`, and Windows-only `test_path_validator_rejects_junction_source_and_destination` (`cmd /c mklink /J`). Existing symlink test kept.
- `tests/integration/test_execution_service.py` — Added migration `0005` roundtrip, 50-file execution with SHA-256 verification, pre-existing destination suffix + race failure, modified/deleted sources, Windows exclusive lock file test, mid-run cancellation, unapproved plan + forged item outside root, cross-volume `EXDEV` copy+verify+remove + verification failure cleanup, `SystemExit` simulated crash journal test, Urdu/emoji/spaces + >259 char path test, Hypothesis property test (count, hash multiset, boundaries preserved), and global execution guard test.
- `tests/ui/test_drift_view.py` — Updated `test_main_window_build_plan_enables_plan_stage_not_apply` (verifies `Apply` enabled on `awaiting_approval`, disabled after cancel) and added `test_scan_results_shows_skipped_projects_label_and_tooltip`.
- `tests/ui/test_seal_and_execution.py` — Added `SealWidget` hold/early-release/drain/complete, Space hold, Enter confirm dialog, and `ExecutionProgressScreen` counter/summary/stopped copy/no-Undo tests.
- `docs/Sprint4_Report.md` — This Sprint 4 report.

---

## 3. Implementation Checklist

- **Part 0 (Whole-drive/system refusal, software-project protection, `skipped_projects`, `PathValidator` defence in depth, junction test):** **Done**
- **Part 1 (`fs_ops.py` exclusive writer + AST allow-list):** **Done**
- **Part 2 (Migration `0005_operations_journal` for `skipped_projects`, `operations`, `operation_items`):** **Done**
- **Part 3 (`OperationExecutor` journaled execution, revalidation, hashing, cross-volume verify, cancel, safety abort):** **Done**
- **Part 4 (`ExecutionService`, global guard, 10/s progress throttling via `JobRunner`, close prompt):** **Done**
- **Part 5 (`SealWidget`, `OrganizationPreviewScreen` Seal wiring, `StageBar` Apply enabling, `ExecutionProgressScreen`, `ModeStrip` writing/done states):** **Done** *(Live interactive desktop feel/visuals marked Not verified below.)*

---

## 4. Test Results

1. **New dependencies added:** None (`requirements.txt`, `requirements-dev.txt`, `requirements.lock` unchanged).

2. **Exact `pytest` output (`.\.venv\Scripts\python.exe -m pytest -v`):**
```text
============================= test session starts =============================
platform win32 -- Python 3.12.10, pytest-9.2.0, pluggy-1.7.0 -- D:\MERNIX Studio\ClutterAI\.venv\Scripts\python.exe
cachedir: .pytest_cache
hypothesis profile 'default'
PySide6 6.12.1 -- Qt runtime 6.12.1 -- Qt compiled 6.12.1
rootdir: D:\MERNIX Studio\ClutterAI
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, hypothesis-6.177.1, qt-4.5.0
collecting ... collected 138 items

tests/integration/test_classification_service.py::test_migration_0003_and_classification_20_fixtures_no_text_in_db PASSED [  0%]
tests/integration/test_classification_service.py::test_classification_service_cancellation PASSED [  1%]
tests/integration/test_execution_service.py::test_migration_0005_operations_and_skipped_projects PASSED [  2%]
tests/integration/test_execution_service.py::test_execute_50_file_plan_across_categories PASSED [  2%]
tests/integration/test_execution_service.py::test_preexisting_destination_gets_suffix_and_race_fails_safely PASSED [  3%]
tests/integration/test_execution_service.py::test_source_modified_and_deleted_fail_individually PASSED [  4%]
tests/integration/test_execution_service.py::test_locked_file_fails_and_others_continue PASSED [  5%]
tests/integration/test_execution_service.py::test_cancel_in_middle_marks_remaining_not_started PASSED [  5%]
tests/integration/test_execution_service.py::test_unapproved_plan_and_forged_item_rejected_before_any_move PASSED [  6%]
tests/integration/test_execution_service.py::test_cross_volume_copy_verify_remove_and_failure_cleanup PASSED [  7%]
tests/integration/test_execution_service.py::test_simulated_crash_leaves_journal_consistent PASSED [  7%]
tests/integration/test_execution_service.py::test_unicode_names_and_long_path_over_259 PASSED [  8%]
tests/integration/test_execution_service.py::test_property_hashes_count_and_boundaries_preserved PASSED [  9%]
tests/integration/test_execution_service.py::test_global_guard_blocks_scan_and_analysis_while_executing PASSED [ 10%]
tests/integration/test_extraction_service.py::test_migration_0002_and_extraction_service_20_mixed_fixtures PASSED [ 10%]
tests/integration/test_extraction_service.py::test_extraction_service_cancellation PASSED [ 11%]
tests/integration/test_extraction_service.py::test_settings_service_validates_tesseract_path PASSED [ 12%]
tests/integration/test_plan_service.py::test_migration_0004_and_plan_state_machine PASSED [ 13%]
tests/integration/test_plan_service.py::test_plan_service_lifecycle_needs_review_and_zero_file_mutation PASSED [ 13%]
tests/integration/test_plan_service.py::test_cloud_only_file_never_opened_and_routed_to_needs_review PASSED [ 14%]
tests/integration/test_plan_service.py::test_5000_item_plan_builds_quickly PASSED [ 15%]
tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip PASSED [ 15%]
tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip PASSED [ 16%]
tests/ui/test_drift_view.py::test_menu_categories_list_needs_review_once PASSED [ 17%]
tests/ui/test_drift_view.py::test_drift_view_models_reassign_and_summary PASSED [ 18%]
tests/ui/test_drift_view.py::test_5000_item_plan_loads_into_drift_tree_models_smoothly PASSED [ 18%]
tests/ui/test_drift_view.py::test_main_window_build_plan_enables_plan_stage_not_apply PASSED [ 19%]
tests/ui/test_drift_view.py::test_scan_results_shows_skipped_projects_label_and_tooltip PASSED [ 20%]
tests/ui/test_review_screen.py::test_review_screen_filters_accept_bulk_and_change_category PASSED [ 21%]
tests/ui/test_review_screen.py::test_review_keyboard_accept_and_main_window_stage_enabling PASSED [ 21%]
tests/ui/test_seal_and_execution.py::test_seal_hold_early_release_and_complete PASSED [ 22%]
tests/ui/test_seal_and_execution.py::test_seal_space_hold_works PASSED   [ 23%]
tests/ui/test_seal_and_execution.py::test_seal_enter_opens_confirm_dialog PASSED [ 23%]
tests/ui/test_seal_and_execution.py::test_execution_progress_running_summary_and_stopped_copy PASSED [ 24%]
tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states PASSED [ 25%]
tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size PASSED [ 26%]
tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows PASSED [ 26%]
tests/ui/test_shell_smoke.py::test_main_window_repeated_construction PASSED [ 27%]
tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort PASSED [ 28%]
tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes PASSED [ 28%]
tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families PASSED [ 29%]
tests/ui/test_shell_smoke.py::test_reading_column_labels_tooltips_and_status_filter PASSED [ 30%]
tests/ui/test_shell_smoke.py::test_scan_results_shows_read_documents_and_settings_ocr_section PASSED [ 31%]
tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers PASSED [ 31%]
tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6 PASSED [ 32%]
tests/unit/test_architecture_imports.py::test_no_destructive_file_ops_outside_fs_ops PASSED [ 33%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[CON.pdf-<lambda>] PASSED [ 34%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[prn.TXT-<lambda>] PASSED [ 34%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[LPT1.docx-<lambda>] PASSED [ 35%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[report. . .-<lambda>] PASSED [ 36%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[bad<>:"/\\|?*name.PDF-<lambda>] PASSED [ 36%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[raw_name5-<lambda>] PASSED [ 37%]
tests/unit/test_classification_core.py::test_sensitive_detector_positives_negatives_and_no_leaks PASSED [ 38%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[K-Electric bill consumer number 4001293 units consumed 350 meter reading 18200 due date 15-ke_electricity.pdf-Finance-confident] PASSED [ 39%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[LESCO electricity billing statement consumer number 99123 units consumed 420-bill_dec.pdf-Finance-worth_a_look] PASSED [ 39%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SSGC gas charges MMBTU 2.4 meter rent 40 due date 20-ssgc_gas.pdf-Finance-confident] PASSED [ 40%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SNGPL gas bill gas charges 3200 MMBTU 1.8 meter rent 50-gas.pdf-Finance-confident] PASSED [ 41%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[KWSC water and sewerage charges water charges 950 gallons 4000-water_bill.pdf-Finance-confident] PASSED [ 42%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[PTCL broadband internet fiber internet 50 Mbps charges-ptcl_internet.pdf-Finance-worth_a_look] PASSED [ 42%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[StormFiber fiber internet broadband invoice 100 Mbps-stormfiber_internet.pdf-Finance-worth_a_look] PASSED [ 43%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Jazz postpaid bill mobile charges 1800 sim number 0300-jazz_mobile.pdf-Finance-confident] PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HBL statement of account opening balance 50000 closing balance 75000 IBAN PK12-hbl_bank_statement.pdf-Finance-confident] PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Meezan statement of account opening balance 120000 closing balance 140000-statement.pdf-Finance-confident] PASSED [ 45%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Sales tax invoice invoice number INV-99 STRN 123456 subtotal 40000 billing address-sales_invoice.pdf-Finance-confident] PASSED [ 46%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[FBR income tax return NTN 4455667 withholding challan tax year 2026-fbr_tax_return.pdf-Finance-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Payment receipt paid in full amount received 15000 transaction reference TX99-payment_receipt.pdf-Finance-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[NADRA National Identity Card CNIC identity number date of expiry-nadra_cnic.pdf-Personal-confident] PASSED [ 48%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Machine readable passport passport number issuing authority nationality-my_passport.pdf-Personal-confident] PASSED [ 49%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Family Registration Certificate birth certificate marital status-frc_certificate.pdf-Personal-confident] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Nikahnama marriage registration certificate marital status guardian-nikahnama_certificate.pdf-Personal-worth_a_look] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Personal correspondence dear friend yours sincerely warm regards-personal_letter.docx-Personal-worth_a_look] PASSED [ 51%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HEC academic transcript CGPA 3.85 credit hours 132 semester Fall-hec_transcript.pdf-Education-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Conferred the degree Bachelor of Science university graduation diploma-bs_degree.pdf-Education-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Master of Science conferred the degree university graduation-ms_degree.pdf-Education-confident] PASSED [ 53%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Assignment submission course code CS-401 roll number 22L-1234 instructor-cs_assignment.docx-Education-worth_a_look] PASSED [ 54%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lecture notes syllabus learning objectives chapter summary-week1_notes.pdf-Education-worth_a_look] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Curriculum vitae work experience professional summary technical skills references available-ali_resume.pdf-Work-confident] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Quarterly report executive summary key performance milestone-q4_report.pdf-Work-confident] PASSED [ 56%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Employment agreement offer of employment probation period monthly salary-job_offer.pdf-Work-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Minutes of meeting action items attendees agenda-weekly_minutes.docx-Work-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Executive summary quarterly report key performance metrics-annual_report.pdf-Work-confident] PASSED [ 58%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Non-disclosure agreement hereinafter witnesseth governing law NDA-client_nda_agreement.pdf-Legal-confident] PASSED [ 59%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Legal notice solemnly affirm advocate notary-legal_notice.pdf-Legal-worth_a_look] PASSED [ 60%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Affidavit solemnly affirm notary advocate legal notice-sworn_notice.pdf-Legal-confident] PASSED [ 60%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Privacy policy terms and conditions data retention compliance-privacy_policy.pdf-Legal-confident] PASSED [ 61%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lab report patient name hemoglobin reference range pathology specimen-cbc_lab.pdf-Health-confident] PASSED [ 62%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Medical prescription patient name dosage 500mg tablet physician-dr_prescription.pdf-Health-confident] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Health insurance claim number policyholder deductible-health_insurance.pdf-Health-confident] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Pathology lab report reference range patient name hemoglobin-blood_lab.pdf-Health-confident] PASSED [ 64%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Boarding pass e-ticket PNR XY123 flight number PK304 departure gate-flight_boarding_ticket.pdf-Travel-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Hotel reservation booking reference BR998 check-in check-out itinerary-hotel_booking.pdf-Travel-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Visa application entry permit embassy consulate-schengen_visa.pdf-Travel-confident] PASSED [ 66%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[E-ticket boarding pass flight number PNR-eticket_ticket.pdf-Travel-confident] PASSED [ 67%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Business proposal quotation scope of work valid until 30 days-vendor_quotation_proposal.pdf-Business-confident] PASSED [ 68%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Purchase order delivery challan PO number dispatched vendor code-po_challan.pdf-Business-confident] PASSED [ 68%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Statement of work client deliverables stakeholders acceptance criteria-project_sow.docx-Business-confident] PASSED [ 69%]
tests/unit/test_classification_core.py::test_rule_engine_one_keyword_ambiguity_and_unknown PASSED [ 70%]
tests/unit/test_classification_core.py::test_classifier_failed_sensitive_and_low_confidence PASSED [ 71%]
tests/unit/test_extractors.py::test_docx_extractor_and_handle_release PASSED [ 71%]
tests/unit/test_extractors.py::test_xlsx_extractor_and_handle_release PASSED [ 72%]
tests/unit/test_extractors.py::test_pptx_extractor_and_handle_release PASSED [ 73%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-8] PASSED [ 73%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-16] PASSED [ 74%]
tests/unit/test_extractors.py::test_text_extractor_encodings[cp1252] PASSED [ 75%]
tests/unit/test_extractors.py::test_csv_extractor_header_and_row_cap PASSED [ 76%]
tests/unit/test_extractors.py::test_pdf_text_extractor_does_not_invoke_ocr PASSED [ 76%]
tests/unit/test_extractors.py::test_pdf_encrypted_corrupt_blank_and_oversize PASSED [ 77%]
tests/unit/test_extractors.py::test_pdf_scanned_reports_ocr_unavailable_when_missing PASSED [ 78%]
tests/unit/test_extractors.py::test_ocr_scanned_pdf_and_images_when_tesseract_present PASSED [ 78%]
tests/unit/test_extractors.py::test_registry_supports_only_configured_extensions PASSED [ 79%]
tests/unit/test_extractors.py::test_pdfium_8_threads_over_3_scanned_pdfs_no_crash PASSED [ 80%]
tests/unit/test_organizer_and_safety.py::test_folder_name_and_all_category_destinations PASSED [ 81%]
tests/unit/test_organizer_and_safety.py::test_organizer_skips_already_organized_files PASSED [ 81%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rules PASSED [ 82%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_symlink SKIPPED [ 83%]
tests/unit/test_organizer_and_safety.py::test_fake_project_yields_zero_planned_files_and_validator_rejects PASSED [ 84%]
tests/unit/test_organizer_and_safety.py::test_drive_root_and_profile_root_refused PASSED [ 84%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_junction_source_and_destination PASSED [ 85%]
tests/unit/test_organizer_and_safety.py::test_conflict_resolver_deterministic_case_insensitive_and_disk PASSED [ 86%]
tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata PASSED [ 86%]
tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files PASSED [ 87%]
tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully PASSED [ 88%]
tests/unit/test_scanner.py::test_scanner_handles_1000_files PASSED       [ 89%]
tests/unit/test_scanner.py::test_scanner_respects_cancel_token PASSED    [ 89%]
tests/unit/test_scanner.py::test_scanner_detects_cloud_only_and_keeps_generic_reparse_points PASSED [ 90%]
tests/unit/test_scanner.py::test_scanner_skips_project_markers_and_excluded_dirs PASSED [ 91%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Business-#3E5C76] PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Education-#D98A1F] PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Finance-#0E8F8A] PASSED [ 93%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Health-#D2554B] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Legal-#8A3FC0] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Needs_Review-#E6F23C] PASSED [ 95%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Other-#8A89A6] PASSED [ 96%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Personal-#C2477F] PASSED [ 97%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Travel-#2E8FD0] PASSED [ 97%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Work-#4F7A28] PASSED [ 98%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[daylight-tokens0] PASSED [ 99%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[night_desk-tokens1] PASSED [100%]

================== 137 passed, 1 skipped in 65.72s (0:01:05) ==================
```
- **Skipped (1):** `tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_symlink` — `OS does not permit unprivileged symlink creation`.
- **Windows junction test:** `test_path_validator_rejects_junction_source_and_destination` **PASSED** (no admin required).
- **Windows exclusive lock test:** `test_locked_file_fails_and_others_continue` **PASSED**.

3. **App launch & migration `0005_operations_journal`:**
   - `.\.venv\Scripts\alembic.exe upgrade head` upgraded cleanly (`Running upgrade 0004_plans_and_cloud_only -> 0005_operations_journal`).
   - `MainWindow` constructed/shown/closed cleanly (`MAIN_LAUNCH_RC: 0`).

4. **Live Desktop Verification Checklist:**
   - Seal press-and-hold visual feel, ring fill, 3-degree stamp settle — **Not verified**
   - Execution progress view visual layout and live counter update — **Not verified**
   - Close-while-executing confirmation prompt (`"Files are being moved. Stop and close?"`) — **Not verified**
   - Daylight / Night desk theme look on Seal & ExecutionProgressScreen — **Not verified**

---

## 5. Definition of Done Check

- [x] `pytest` passes without warnings — **Yes** (`137 passed, 1 skipped, 0 warnings` in `65.72s`; skip is OS unprivileged symlink policy).
- [x] `alembic upgrade head` & `MainWindow` launch — **Yes** (`0005_operations_journal` applied, `MAIN_LAUNCH_RC: 0`).
- [x] On a temp folder of real documents, building a plan and executing moves every file into `ClutterAI_Organized`, nothing is overwritten, and the journal records every item — **Yes** (verified in `test_execute_50_file_plan_across_categories`, `test_preexisting_destination_gets_suffix_and_race_fails_safely`, `test_unicode_names_and_long_path_over_259`, and Hypothesis property test; full interactive mouse hold on Seal in live desktop **Not verified**).

---

## 6. Deviations from Architecture.md or Design.md

1. **`_LONG_PATH_THRESHOLD = 240` instead of `259`:** Windows `CreateDirectoryW` (used by `os.mkdir`) fails with `WinError 206` starting around 248 chars without `\\?\`, so `to_long_path` applies the prefix above 240 chars.
2. **AST test preserves read-only `shutil.which` and string/datetime `.replace()`:** Only filesystem mutation calls (`os.replace/rename/remove/unlink/rmdir/mkdir/makedirs`, `shutil.move/rmtree/copy*`, `Path.unlink/rename/rmdir`) are forbidden outside `app/safety/fs_ops.py`.
3. **No `Undo` button or `Pause` button:** Per Sprint 4 instructions, only `Stop` is implemented on `ExecutionProgressScreen` and Undo is deferred to M6.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 5 (M6)

- **Not done (intentionally out of scope):** Undo, History/Rewind timeline, and startup crash recovery reconciliation (next sprint, M6); Groq integration (M7).
- **Manual live-desktop QA pending:** Verify Seal press-and-hold feel, progress counter screen, completion/stopped states, and close-while-executing confirmation dialog in both themes.

---

## 8. How to Run

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
alembic upgrade head
python -m app.main
python -m pytest -v
```

---

## 9. Invariant Check (I1–I10)

- **I1 (UI calls services only):** Confirmed (`test_ui_does_not_import_forbidden_layers` **PASSED**).
- **I2 & I5 (Only `fs_ops.py` moves/creates/removes user files; never overwrite or delete):** Confirmed (`test_no_destructive_file_ops_outside_fs_ops`, `test_preexisting_destination_gets_suffix_and_race_fails_safely`, `test_cross_volume_copy_verify_remove_and_failure_cleanup` **PASSED**).
- **I3 (Scan, extract, classify, plan, preview read-only):** Confirmed (`test_plan_service_lifecycle_needs_review_and_zero_file_mutation` **PASSED**).
- **I4 (No file moves without an approved plan):** Confirmed (`test_unapproved_plan_and_forged_item_rejected_before_any_move` **PASSED**).
- **I9 (Every file change journaled before and after):** Confirmed (`test_execute_50_file_plan_across_categories`, `test_simulated_crash_leaves_journal_consistent` **PASSED**).
- **I6, I7, I8, I10:** Cloud AI remains off/unimplemented; app runs 100% offline with zero secrets.
