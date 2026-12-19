# ClutterAI — Sprint 5 Report (M6: Undo, Crash Recovery, History Screen)

## 1. Scope

- **Milestone:** Sprint 5 (M6) — Reverse-order `UndoManager`, startup read-only `CrashRecovery`, Sprint 4 addendum (immediate `created_dirs_json` commit with `in_progress`), `UndoService`, `ExecutionService.resume`, `HistoryService`, History/Rewind screen, Undo buttons on completion view & `ModeStrip`, and startup recovery modal.
- **Date:** 2026-12-19
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`)
- **Explicitly left out:**
  - Groq integration, cloud consent/gate, prompts, response validation (M7)
  - Optional drag-playhead scrub preview on timeline (selection-based `"Will return"` preview implemented instead)

---

## 2. Files Created or Modified

### Part 1 & Sprint 4 Addendum — Safety & Persistence
- `app/db/repositories.py` — Added `list_operations_newest_first`, `list_executing_operations`, `list_operations_with_in_progress_reversals`, and `list_eligible_undo_items` (reverse `executed_at` order).
- `app/safety/operation_executor.py` — **Addendum:** moved `fs_ops.ensure_dir(dst_path.parent)` before the `in_progress` commit so newly created directories are appended to `operations.created_dirs_json` and committed immediately in the same transaction as `in_progress`. Added `resume(operation_id)` reusing the shared `_run_entries` loop for `pending`/`not_started` items.
- `app/safety/undo_manager.py` — Implemented `UndoManager`, `UndoResult`, `resolve_restored_path` (`name (restored).ext`, `(restored 2)`…), `compute_restore_conflict_path`, and `derive_undo_state` (`none` / `partially_undone` / `undone`). Processes eligible items (`status == done`, `reversal_status NULL/failed`) in reverse `executed_at` order; commits `in_progress` before moving; restores edited files with note `"File was edited after it was moved"`; recreates deleted original folders; never overwrites; removes only empty dirs from `created_dirs_json` deepest first (verified inside `<root>/ClutterAI_Organized`).
- `app/safety/recovery.py` — Implemented `CrashRecovery` and `RecoveryReport` (read-only on disk, writes only DB). Reconciles `pending`/`in_progress` move items AND `reversal_status == in_progress` items against real files (`src only`, `dst only` with size/hash check, `both` -> `"Both copies exist. Check them."`, `neither` -> `"File missing"`). Marks stuck operations `partially_completed` and returns plain-language counts.

### Part 2 — Services & Bootstrap
- `app/services/undo_service.py` — Implemented `UndoService` (`undo_operation`, `undo_items`, `cancel`, `is_undoing`) sharing the write mutual-exclusion guard with `ExecutionService` via `JobRunner`.
- `app/services/execution_service.py` — Added `is_write_running` and `resume(op_id)`, sharing the write guard with `"undo"`.
- `app/services/scan_service.py` & `app/services/classification_service.py` — Refuse starting scans or analysis while either `"execute"` or `"undo"` is running.
- `app/services/history_service.py` — Implemented `HistoryService`, `OperationSummaryDTO`, `HistoryItemDTO`, `HistoryOperationDetailDTO`, `list_operations()` (newest first), `get_operation(op_id)` (verified flags via read-only size/hash check + conflict previews), and startup recovery report storage.
- `app/context.py` — Wired `UndoService` and `HistoryService` into `AppContext`.
- `app/main.py` — Runs `CrashRecovery(context.session_factory).reconcile_all()` before constructing/showing `MainWindow` and passes reports into `context.history_service`.

### Part 3 — UI (`Design.md` 6.5, 6.6 & 7)
- `app/ui/mode_strip.py` — Added inline `"Undo"` button (visible in `"done"` state when `undo_available=True`, emits `undo_requested`).
- `app/ui/execution_progress.py` — Added `"Undo all"` button on completion/stopped view (`undo_all_requested`), plus `show_running(..., heading=...)` and `show_undo_summary(...)`.
- `app/ui/activity_history.py` — Implemented `OperationTimelineWidget` (custom-painted horizontal clickable timeline), `HistoryTableModel`, `_HistoryRowDelegate` (mono path diff with changed-segment highlight, danger underline + `"Restore beside it as name (restored).ext"` on conflicts, `"Verified"` badge, selection-based `"Will return"` preview), `"Undo this plan"`, and `"Undo selected files"`.
- `app/ui/main_window.py` — Replaced History placeholder with `ActivityHistoryScreen`, wired `History` tab refresh, wired all Undo/Resume buttons to `UndoService`/`ExecutionService`, updated `ModeStrip` post-undo copy (`"Restored. X files are back where they were. Y need attention."`), added startup recovery modal (`"ClutterAI closed while moving files. X moved, Y not touched."` with `Resume`, `Undo what moved`, `Leave as is`), and guarded `closeEvent` on `is_write_running`.

### Tests & Documentation
- `tests/integration/test_undo_and_recovery.py` — Execute -> undo exact tree restore, conflict `(restored)` preserving occupant, deleted original folder recreation, edited file note + deleted dest failure, user-added file keeps created folder, double-undo prevention + selected-items undo + mid-undo cancel, **addendum** crash-persisted `created_dirs_json` + recovery + undo cleanup, full 4×2 recovery matrix (`pending` & `in_progress`), resume after crash + interrupted-undo recovery, shared write guard, and Hypothesis property test (execute -> undo restores exact tree & hashes).
- `tests/ui/test_history_and_recovery_ui.py` — History screen timeline/verified/conflict text/undo buttons, `ModeStrip` Undo button visibility/signal, and `MainWindow` recovery dialog choices (`Resume`, `Undo what moved`, `Leave as is`).
- `tests/ui/test_seal_and_execution.py` — Updated `ExecutionProgressScreen` summary test to assert `"Undo all"` is visible.
- `docs/Sprint5_Report.md` — This Sprint 5 report.

---

## 3. Implementation Checklist

- **Sprint 4 Addendum (`created_dirs_json` committed immediately with `in_progress` + crash/recovery/undo tests):** **Done**
- **Part 1 (`undo_manager.py` + `recovery.py`):** **Done**
- **Part 2 (`UndoService`, `ExecutionService.resume`, `HistoryService`, shared write guard):** **Done**
- **Part 3 (Startup recovery dialog, Undo buttons on completion & `ModeStrip`, `activity_history.py`, History stage wiring):** **Done** *(Optional drag-playhead scrub preview not done; selection-based `"Will return"` preview implemented instead. Live desktop visuals/interactions marked Not verified below.)*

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
collecting ... collected 152 items

tests/integration/test_classification_service.py::test_migration_0003_and_classification_20_fixtures_no_text_in_db PASSED [  0%]
tests/integration/test_classification_service.py::test_classification_service_cancellation PASSED [  1%]
tests/integration/test_execution_service.py::test_migration_0005_operations_and_skipped_projects PASSED [  1%]
tests/integration/test_execution_service.py::test_execute_50_file_plan_across_categories PASSED [  2%]
tests/integration/test_execution_service.py::test_preexisting_destination_gets_suffix_and_race_fails_safely PASSED [  3%]
tests/integration/test_execution_service.py::test_source_modified_and_deleted_fail_individually PASSED [  3%]
tests/integration/test_execution_service.py::test_locked_file_fails_and_others_continue PASSED [  4%]
tests/integration/test_execution_service.py::test_cancel_in_middle_marks_remaining_not_started PASSED [  5%]
tests/integration/test_execution_service.py::test_unapproved_plan_and_forged_item_rejected_before_any_move PASSED [  5%]
tests/integration/test_execution_service.py::test_cross_volume_copy_verify_remove_and_failure_cleanup PASSED [  6%]
tests/integration/test_execution_service.py::test_simulated_crash_leaves_journal_consistent PASSED [  7%]
tests/integration/test_execution_service.py::test_unicode_names_and_long_path_over_259 PASSED [  7%]
tests/integration/test_execution_service.py::test_property_hashes_count_and_boundaries_preserved PASSED [  8%]
tests/integration/test_execution_service.py::test_global_guard_blocks_scan_and_analysis_while_executing PASSED [  9%]
tests/integration/test_extraction_service.py::test_migration_0002_and_extraction_service_20_mixed_fixtures PASSED [  9%]
tests/integration/test_extraction_service.py::test_extraction_service_cancellation PASSED [ 10%]
tests/integration/test_extraction_service.py::test_settings_service_validates_tesseract_path PASSED [ 11%]
tests/integration/test_plan_service.py::test_migration_0004_and_plan_state_machine PASSED [ 11%]
tests/integration/test_plan_service.py::test_plan_service_lifecycle_needs_review_and_zero_file_mutation PASSED [ 12%]
tests/integration/test_plan_service.py::test_cloud_only_file_never_opened_and_routed_to_needs_review PASSED [ 13%]
tests/integration/test_plan_service.py::test_5000_item_plan_builds_quickly PASSED [ 13%]
tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip PASSED [ 14%]
tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip PASSED [ 15%]
tests/integration/test_undo_and_recovery.py::test_execute_then_undo_restores_exact_tree_and_removes_created_dirs PASSED [ 15%]
tests/integration/test_undo_and_recovery.py::test_undo_conflict_restored_beside_and_occupant_untouched PASSED [ 16%]
tests/integration/test_undo_and_recovery.py::test_undo_recreates_deleted_original_folder PASSED [ 17%]
tests/integration/test_undo_and_recovery.py::test_undo_edited_file_restored_with_note_and_deleted_fails PASSED [ 17%]
tests/integration/test_undo_and_recovery.py::test_undo_keeps_created_folder_if_user_added_file PASSED [ 18%]
tests/integration/test_undo_and_recovery.py::test_double_undo_selected_items_and_cancel PASSED [ 19%]
tests/integration/test_undo_and_recovery.py::test_addendum_created_dirs_persisted_immediately_on_crash_and_cleaned_by_undo PASSED [ 19%]
tests/integration/test_undo_and_recovery.py::test_recovery_matrix_all_four_states_for_pending_and_in_progress PASSED [ 20%]
tests/integration/test_undo_and_recovery.py::test_resume_after_crash_and_recovery_of_interrupted_undo PASSED [ 21%]
tests/integration/test_undo_and_recovery.py::test_shared_write_guard_blocks_concurrent_undo_and_scan PASSED [ 21%]
tests/integration/test_undo_and_recovery.py::test_property_execute_then_undo_restores_exact_original_tree PASSED [ 22%]
tests/ui/test_drift_view.py::test_menu_categories_list_needs_review_once PASSED [ 23%]
tests/ui/test_drift_view.py::test_drift_view_models_reassign_and_summary PASSED [ 23%]
tests/ui/test_drift_view.py::test_5000_item_plan_loads_into_drift_tree_models_smoothly PASSED [ 24%]
tests/ui/test_drift_view.py::test_main_window_build_plan_enables_plan_stage_not_apply PASSED [ 25%]
tests/ui/test_drift_view.py::test_scan_results_shows_skipped_projects_label_and_tooltip PASSED [ 25%]
tests/ui/test_history_and_recovery_ui.py::test_history_screen_timeline_verified_and_conflict_text PASSED [ 26%]
tests/ui/test_history_and_recovery_ui.py::test_mode_strip_undo_button_visibility_and_signal PASSED [ 26%]
tests/ui/test_history_and_recovery_ui.py::test_main_window_recovery_dialog_choices PASSED [ 27%]
tests/ui/test_review_screen.py::test_review_screen_filters_accept_bulk_and_change_category PASSED [ 28%]
tests/ui/test_review_screen.py::test_review_keyboard_accept_and_main_window_stage_enabling PASSED [ 28%]
tests/ui/test_seal_and_execution.py::test_seal_hold_early_release_and_complete PASSED [ 29%]
tests/ui/test_seal_and_execution.py::test_seal_space_hold_works PASSED   [ 30%]
tests/ui/test_seal_and_execution.py::test_seal_enter_opens_confirm_dialog PASSED [ 30%]
tests/ui/test_seal_and_execution.py::test_execution_progress_running_summary_and_stopped_copy PASSED [ 31%]
tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states PASSED [ 32%]
tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size PASSED [ 32%]
tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows PASSED [ 33%]
tests/ui/test_shell_smoke.py::test_main_window_repeated_construction PASSED [ 34%]
tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort PASSED [ 34%]
tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes PASSED [ 35%]
tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families PASSED [ 36%]
tests/ui/test_shell_smoke.py::test_reading_column_labels_tooltips_and_status_filter PASSED [ 36%]
tests/ui/test_shell_smoke.py::test_scan_results_shows_read_documents_and_settings_ocr_section PASSED [ 37%]
tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers PASSED [ 38%]
tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6 PASSED [ 38%]
tests/unit/test_architecture_imports.py::test_no_destructive_file_ops_outside_fs_ops PASSED [ 39%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[CON.pdf-<lambda>] PASSED [ 40%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[prn.TXT-<lambda>] PASSED [ 40%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[LPT1.docx-<lambda>] PASSED [ 41%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[report. . .-<lambda>] PASSED [ 42%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[bad<>:"/\\|?*name.PDF-<lambda>] PASSED [ 42%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[raw_name5-<lambda>] PASSED [ 43%]
tests/unit/test_classification_core.py::test_sensitive_detector_positives_negatives_and_no_leaks PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[K-Electric bill consumer number 4001293 units consumed 350 meter reading 18200 due date 15-ke_electricity.pdf-Finance-confident] PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[LESCO electricity billing statement consumer number 99123 units consumed 420-bill_dec.pdf-Finance-worth_a_look] PASSED [ 45%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SSGC gas charges MMBTU 2.4 meter rent 40 due date 20-ssgc_gas.pdf-Finance-confident] PASSED [ 46%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SNGPL gas bill gas charges 3200 MMBTU 1.8 meter rent 50-gas.pdf-Finance-confident] PASSED [ 46%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[KWSC water and sewerage charges water charges 950 gallons 4000-water_bill.pdf-Finance-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[PTCL broadband internet fiber internet 50 Mbps charges-ptcl_internet.pdf-Finance-worth_a_look] PASSED [ 48%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[StormFiber fiber internet broadband invoice 100 Mbps-stormfiber_internet.pdf-Finance-worth_a_look] PASSED [ 48%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Jazz postpaid bill mobile charges 1800 sim number 0300-jazz_mobile.pdf-Finance-confident] PASSED [ 49%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HBL statement of account opening balance 50000 closing balance 75000 IBAN PK12-hbl_bank_statement.pdf-Finance-confident] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Meezan statement of account opening balance 120000 closing balance 140000-statement.pdf-Finance-confident] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Sales tax invoice invoice number INV-99 STRN 123456 subtotal 40000 billing address-sales_invoice.pdf-Finance-confident] PASSED [ 51%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[FBR income tax return NTN 4455667 withholding challan tax year 2026-fbr_tax_return.pdf-Finance-confident] PASSED [ 51%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Payment receipt paid in full amount received 15000 transaction reference TX99-payment_receipt.pdf-Finance-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[NADRA National Identity Card CNIC identity number date of expiry-nadra_cnic.pdf-Personal-confident] PASSED [ 53%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Machine readable passport passport number issuing authority nationality-my_passport.pdf-Personal-confident] PASSED [ 53%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Family Registration Certificate birth certificate marital status-frc_certificate.pdf-Personal-confident] PASSED [ 54%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Nikahnama marriage registration certificate marital status guardian-nikahnama_certificate.pdf-Personal-worth_a_look] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Personal correspondence dear friend yours sincerely warm regards-personal_letter.docx-Personal-worth_a_look] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HEC academic transcript CGPA 3.85 credit hours 132 semester Fall-hec_transcript.pdf-Education-confident] PASSED [ 56%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Conferred the degree Bachelor of Science university graduation diploma-bs_degree.pdf-Education-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Master of Science conferred the degree university graduation-ms_degree.pdf-Education-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Assignment submission course code CS-401 roll number 22L-1234 instructor-cs_assignment.docx-Education-worth_a_look] PASSED [ 58%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lecture notes syllabus learning objectives chapter summary-week1_notes.pdf-Education-worth_a_look] PASSED [ 59%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Curriculum vitae work experience professional summary technical skills references available-ali_resume.pdf-Work-confident] PASSED [ 59%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Quarterly report executive summary key performance milestone-q4_report.pdf-Work-confident] PASSED [ 60%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Employment agreement offer of employment probation period monthly salary-job_offer.pdf-Work-confident] PASSED [ 61%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Minutes of meeting action items attendees agenda-weekly_minutes.docx-Work-confident] PASSED [ 61%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Executive summary quarterly report key performance metrics-annual_report.pdf-Work-confident] PASSED [ 62%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Non-disclosure agreement hereinafter witnesseth governing law NDA-client_nda_agreement.pdf-Legal-confident] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Legal notice solemnly affirm advocate notary-legal_notice.pdf-Legal-worth_a_look] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Affidavit solemnly affirm notary advocate legal notice-sworn_notice.pdf-Legal-confident] PASSED [ 64%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Privacy policy terms and conditions data retention compliance-privacy_policy.pdf-Legal-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lab report patient name hemoglobin reference range pathology specimen-cbc_lab.pdf-Health-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Medical prescription patient name dosage 500mg tablet physician-dr_prescription.pdf-Health-confident] PASSED [ 66%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Health insurance claim number policyholder deductible-health_insurance.pdf-Health-confident] PASSED [ 67%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Pathology lab report reference range patient name hemoglobin-blood_lab.pdf-Health-confident] PASSED [ 67%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Boarding pass e-ticket PNR XY123 flight number PK304 departure gate-flight_boarding_ticket.pdf-Travel-confident] PASSED [ 68%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Hotel reservation booking reference BR998 check-in check-out itinerary-hotel_booking.pdf-Travel-confident] PASSED [ 69%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Visa application entry permit embassy consulate-schengen_visa.pdf-Travel-confident] PASSED [ 69%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[E-ticket boarding pass flight number PNR-eticket_ticket.pdf-Travel-confident] PASSED [ 70%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Business proposal quotation scope of work valid until 30 days-vendor_quotation_proposal.pdf-Business-confident] PASSED [ 71%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Purchase order delivery challan PO number dispatched vendor code-po_challan.pdf-Business-confident] PASSED [ 71%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Statement of work client deliverables stakeholders acceptance criteria-project_sow.docx-Business-confident] PASSED [ 72%]
tests/unit/test_classification_core.py::test_rule_engine_one_keyword_ambiguity_and_unknown PASSED [ 73%]
tests/unit/test_classification_core.py::test_classifier_failed_sensitive_and_low_confidence PASSED [ 73%]
tests/unit/test_extractors.py::test_docx_extractor_and_handle_release PASSED [ 74%]
tests/unit/test_extractors.py::test_xlsx_extractor_and_handle_release PASSED [ 75%]
tests/unit/test_extractors.py::test_pptx_extractor_and_handle_release PASSED [ 75%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-8] PASSED [ 76%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-16] PASSED [ 76%]
tests/unit/test_extractors.py::test_text_extractor_encodings[cp1252] PASSED [ 77%]
tests/unit/test_extractors.py::test_csv_extractor_header_and_row_cap PASSED [ 78%]
tests/unit/test_extractors.py::test_pdf_text_extractor_does_not_invoke_ocr PASSED [ 78%]
tests/unit/test_extractors.py::test_pdf_encrypted_corrupt_blank_and_oversize PASSED [ 79%]
tests/unit/test_extractors.py::test_pdf_scanned_reports_ocr_unavailable_when_missing PASSED [ 80%]
tests/unit/test_extractors.py::test_ocr_scanned_pdf_and_images_when_tesseract_present PASSED [ 80%]
tests/unit/test_extractors.py::test_registry_supports_only_configured_extensions PASSED [ 81%]
tests/unit/test_extractors.py::test_pdfium_8_threads_over_3_scanned_pdfs_no_crash PASSED [ 82%]
tests/unit/test_organizer_and_safety.py::test_folder_name_and_all_category_destinations PASSED [ 82%]
tests/unit/test_organizer_and_safety.py::test_organizer_skips_already_organized_files PASSED [ 83%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rules PASSED [ 84%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_symlink PASSED [ 84%]
tests/unit/test_organizer_and_safety.py::test_fake_project_yields_zero_planned_files_and_validator_rejects PASSED [ 85%]
tests/unit/test_organizer_and_safety.py::test_drive_root_and_profile_root_refused PASSED [ 86%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_junction_source_and_destination PASSED [ 86%]
tests/unit/test_organizer_and_safety.py::test_conflict_resolver_deterministic_case_insensitive_and_disk PASSED [ 87%]
tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata PASSED [ 88%]
tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files PASSED [ 88%]
tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully PASSED [ 89%]
tests/unit/test_scanner.py::test_scanner_handles_1000_files PASSED       [ 90%]
tests/unit/test_scanner.py::test_scanner_respects_cancel_token PASSED    [ 90%]
tests/unit/test_scanner.py::test_scanner_detects_cloud_only_and_keeps_generic_reparse_points PASSED [ 91%]
tests/unit/test_scanner.py::test_scanner_skips_project_markers_and_excluded_dirs PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Business-#3E5C76] PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Education-#D98A1F] PASSED [ 93%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Finance-#0E8F8A] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Health-#D2554B] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Legal-#8A3FC0] PASSED [ 95%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Needs_Review-#E6F23C] PASSED [ 96%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Other-#8A89A6] PASSED [ 96%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Personal-#C2477F] PASSED [ 97%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Travel-#2E8FD0] PASSED [ 98%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Work-#4F7A28] PASSED [ 98%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[daylight-tokens0] PASSED [ 99%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[night_desk-tokens1] PASSED [100%]

======================= 152 passed in 102.23s (0:01:42) =======================
```
- **Skipped:** 0 (even `test_path_validator_rejects_symlink` **PASSED** on this run).

3. **Startup crash recovery & `MainWindow` launch check:**
   - `RECOVERY_COUNT: 0 MAIN_LAUNCH_RC: 0` (clean startup with zero pending crashes).

4. **Live Desktop Verification Checklist:**
   - History screen visual layout & Daylight/Night desk theme look — **Not verified**
   - Timeline tick painting & clicking with mouse — **Not verified**
   - Live startup recovery modal appearance & interaction — **Not verified**
   - End-to-end interactive Seal -> Move -> Undo flow in live GUI — **Not verified**

---

## 5. Definition of Done Check

- [x] `pytest` passes without warnings — **Yes** (`152 passed, 0 skipped, 0 warnings` in `102.23s`).
- [x] Moving a temp folder and pressing Undo restores it exactly — **Yes** (verified in `test_execute_then_undo_restores_exact_tree_and_removes_created_dirs` and Hypothesis property test `test_property_execute_then_undo_restores_exact_original_tree`; interactive GUI click **Not verified**).
- [x] Killing the process during execution and restarting recovers with correct counts — **Yes** (simulated with `SystemExit` in `test_addendum_created_dirs_persisted_immediately_on_crash_and_cleaned_by_undo`, `test_recovery_matrix_all_four_states_for_pending_and_in_progress`, `test_resume_after_crash_and_recovery_of_interrupted_undo`, and dialog choices in `test_main_window_recovery_dialog_choices`; live OS process kill/restart **Not verified**).

---

## 6. Deviations from Architecture.md or Design.md

1. **Optional timeline drag-playhead scrub preview not done:** Selection-based preview (`"Will return"` on selected eligible rows) is implemented instead per Sprint 5 instructions.
2. **Derived `undo_state` on operations:** `undo_state` (`none`, `partially_undone`, `undone`) is computed dynamically from `operation_items.reversal_status` so `organization_plans.status` stays intact.
3. **Notes stored in `operation_items.error_message`:** Edited-file notes (`"File was edited after it was moved"`) and `(restored)` conflict notes reuse `error_message` when `reversal_status == "done"` to avoid an unnecessary schema migration.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 6 (M7)

- **Not done:** Drag-playhead scrub preview on History timeline (optional); Groq integration & cloud consent dialog (next sprint, M7).
- **Manual live-desktop QA pending:** Visually verify History screen, timeline ticks, mono path diff highlight, conflict underline, recovery modal, and full Seal -> Undo flow in both themes.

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

- **I1 (UI calls services only):** Confirmed (`test_ui_does_not_import_forbidden_layers` **PASSED**; `MainWindow` reads recovery reports through `HistoryService` only).
- **I2 & I5 (Only `fs_ops.py` modifies user files; never overwrite or delete):** Confirmed (`test_no_destructive_file_ops_outside_fs_ops`, `test_undo_conflict_restored_beside_and_occupant_untouched`, `test_undo_keeps_created_folder_if_user_added_file`, and `test_recovery_matrix_all_four_states_for_pending_and_in_progress` **PASSED**).
- **I3 (Read-only stages & recovery disk reads):** Confirmed (`CrashRecovery` never writes to disk).
- **I4 (No file moves without an approved plan):** Confirmed (`test_unapproved_plan_and_forged_item_rejected_before_any_move` **PASSED**).
- **I9 (Journaled before and after):** Confirmed (`created_dirs_json` committed immediately with `in_progress`, `reversal_status='in_progress'` committed before each undo move).
- **I6, I7, I8, I10:** Cloud AI remains off/unimplemented; app runs 100% offline with zero secrets.
