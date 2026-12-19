# ClutterAI — Sprint 3 Report (M4: Organization Plan + Drift View)

## 1. Scope

- **Milestone:** Sprint 3 (M4) — OneDrive cloud-only placeholder detection, read-only safety validators & conflict resolver, `PlanOrganizer`, migration 0004 (`files.is_cloud_only`, `organization_plans`, `plan_items`), `PlanService`, Needs Review normalization, and Drift view UI.
- **Date:** 2026-12-19
- **Environment:** Windows, **Python 3.12.10** (`.venv`), `PySide6-Essentials 6.12.1` (Qt `6.12.1`), Tesseract `v5.5.3.20260724`
- **Explicitly left out:**
  - File moves, `fs_ops`, `OperationExecutor`, Seal hold-to-apply (M5)
  - Undo, History/Rewind timeline, Crash recovery (M6)
  - Groq client, cloud consent/gate, prompts, response validation (M7)

---

## 2. Files Created or Modified

### Config, Domain & Core (Part 0 & Part 2)
- `app/config.py` — Added `OUTPUT_DIR_NAME = "ClutterAI_Organized"` (preserving `ORGANIZED_DIR_NAME` alias).
- `app/domain/models.py` — Added `is_cloud_only: bool = False` on `ScannedFile`.
- `app/domain/categories.py` — Added `Needs_Review` (`("Uncertain",)`), `is_needs_review_category`, `normalize_category_pair`, and `iter_menu_categories` (listing Needs Review once).
- `app/core/metadata.py` — Added `is_cloud_only_stat` detecting `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_OFFLINE` (`0x00400000 | 0x00040000 | 0x00001000`) without opening files.
- `app/core/scanner.py` — Updated symlink/junction check (`os.path.islink` / `os.path.isjunction` only so OneDrive reparse points are not rejected), recorded `is_cloud_only`, and skipped `OUTPUT_DIR_NAME`.
- `app/core/classifier.py` — Added `classify_cloud_only` using filename signals only, routing to `Other > Needs_Review` with reason `"Stored in OneDrive and not downloaded. ClutterAI did not open it."`.
- `app/core/organizer.py` — Implemented `folder_name`, `build_destination` (normalizing both `Needs_Review` forms to `<root>/ClutterAI_Organized/Needs_Review/`, `Other > General` to `Other/General/`), and `PlanOrganizer.build_plan` (skipping files already inside `ClutterAI_Organized` or already at destination, deterministic ordering).

### Safety (Part 1 — read-only)
- `app/safety/path_validator.py` — Implemented `PathValidator(authorized_root)` and `SafetyViolation` checking source/destination boundaries, traversal, symlinks/junctions in chain, protected roots (`C:\Windows`, `C:\Program Files*`, `C:\ProgramData`, profile root, `AppData`, ClutterAI data dir), Windows reserved names, and 255-char component limits with parent-directory caching.
- `app/safety/conflict_resolver.py` — Implemented `ConflictResolver.resolve` with case-insensitive `name (2).ext`, `name (3).ext` suffixing checking both `taken` plan items and on-disk files via cached directory scans.

### Database & Services (Part 3 & Part 4)
- `app/db/models.py` — Added `FileRecord.is_cloud_only`, `OrganizationPlanRecord` (`organization_plans`), and `PlanItemRecord` (`plan_items` with unique `(plan_id, file_id)` and index `ix_plan_items_plan_id`).
- `app/db/migrations/versions/0004_plans_and_cloud_only.py` — Migration 0004 adding `files.is_cloud_only`, `organization_plans`, and `plan_items`.
- `app/db/repositories.py` — Added `cancel_active_plans_for_session`, `create_organization_plan`, bulk `insert_plan_items`, `get_organization_plan`, `get_latest_active_plan_for_session`, `get_plan_item`, `list_plan_items_joined`, and cloud-only `skipped` count handling.
- `app/services/scan_service.py` — Exposed `is_cloud_only` on `ScannedFileItem`.
- `app/services/extraction_service.py` — Never opens `is_cloud_only` files (`extraction_status="skipped"`, `error_code="cloud_only"`, preview warning without opening file).
- `app/services/classification_service.py` — Updated `_band_for_item` so `skipped` (cloud-only) stays `needs_review` unless manually overridden, while never opening cloud-only files.
- `app/services/plan_service.py` — Implemented `PlanService`, `PlanStateError`, `ALLOWED_PLAN_TRANSITIONS`, `PlanDTO`, `PlanItemDTO`, `PlanStatsDTO`, `build_plan`, `get_plan`, `reassign_item`, `exclude_item`, `include_item`, `cancel_plan`, and `transition`.
- `app/context.py` — Wired `PlanService` into `AppContext`.

### UI (Part 5 — services only)
- `app/ui/motion.py` — Added `animations_enabled()` and `duration_ms()` querying Windows `SPI_GETCLIENTAREAANIMATION` via `ctypes`.
- `app/ui/scan_results.py` — Added `"Skipped"` status label and `"Stored in OneDrive and not downloaded. ClutterAI did not open it."` tooltip for `cloud_only`.
- `app/ui/classification_review.py` — Added primary `"Build plan"` button (`build_plan_requested` signal) and normalized `"Change category"` menu (`iter_menu_categories()`).
- `app/ui/organization_preview.py` — Implemented Drift view (`NowTreeModel`, `AfterTreeModel`, `_DriftRowDelegate`, `_DriftConnectorOverlay`, drag-and-drop reassignment, right-click & `M` `"Move to…"` menu + `"Skip"`/`"Include"` toggle, summary bar, `"Cancel plan"` button, optional 600 ms one-time animation honoring Windows animation setting).
- `app/ui/main_window.py` — Enabled `Plan` stage in `StageBar` once classifications exist, kept `Apply` disabled, wired `OrganizationPreviewScreen` and `PlanService` cancellation back to Review/ModeStrip.

### Tests & Documentation
- `tests/unit/test_scanner.py` — Added `test_scanner_detects_cloud_only_and_keeps_generic_reparse_points`.
- `tests/unit/test_organizer_and_safety.py` — Unit tests for all `CATEGORY_TREE` destinations, Needs Review normalization, already-organized skip, `PathValidator`, symlink check, and `ConflictResolver`.
- `tests/integration/test_plan_service.py` — Integration tests for migration 0004, every legal/illegal `PlanStatus` transition, `PlanService` build/reassign/exclude/include/cancel, Needs Review normalization counts, cloud-only never-opened guarantee, 5,000-item plan build, and zero user-file modification (before/after SHA-256 tree hash).
- `tests/ui/test_drift_view.py` — UI tests for deduplicated Needs Review menu, Drift tree models + drag-and-drop reassign + summary bar, 5,000-item tree model load, and `MainWindow` stage enabling (`Plan` enabled, `Apply` disabled).
- `docs/Sprint3_Report.md` — This Sprint 3 report.

---

## 3. Implementation Checklist

- **Part 0 (OneDrive cloud-only detection + `OUTPUT_DIR_NAME` skip):** **Done** — `is_cloud_only_stat`, `files.is_cloud_only`, `extraction_status="skipped"` / `error_code="cloud_only"`, filename-only classification, and `ClutterAI_Organized` skip.
- **Part 1 (`PathValidator` + `ConflictResolver`):** **Done** — Read-only source/destination validation, protected root checks, case-insensitive deterministic conflict resolution.
- **Part 2 (`PlanOrganizer` + Needs Review normalization):** **Done** — `folder_name`, `build_destination`, skip for already-organized/self-target files, single `Needs_Review/` folder for both representations.
- **Part 3 (Migration 0004 + `PlanStatus` state machine):** **Done** — `0004_plans_and_cloud_only` applied cleanly; every legal and illegal transition verified.
- **Part 4 (`PlanService`):** **Done** — `build_plan`, `get_plan`, `reassign_item`, `exclude_item`, `include_item`, `cancel_plan`, DTOs only.
- **Part 5 (Drift view UI + `"Build plan"` + `StageBar` + `motion.py`):** **Done** — `QTreeView` with virtualizable models (`5,000` items loaded), curved connector overlay, drag-and-drop + `"Move to…"` menu, `"Build plan"` button, 600 ms once-only animation via `ui/motion.py`. *(Live interactive desktop rendering/drag/connector look marked Not verified below.)*

---

## 4. Test Results

1. **New dependencies added:** None (`requirements.txt`, `requirements-dev.txt`, `requirements.lock` unchanged).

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
collecting ... collected 117 items

tests/integration/test_classification_service.py::test_migration_0003_and_classification_20_fixtures_no_text_in_db PASSED [  0%]
tests/integration/test_classification_service.py::test_classification_service_cancellation PASSED [  1%]
tests/integration/test_extraction_service.py::test_migration_0002_and_extraction_service_20_mixed_fixtures PASSED [  2%]
tests/integration/test_extraction_service.py::test_extraction_service_cancellation PASSED [  3%]
tests/integration/test_extraction_service.py::test_settings_service_validates_tesseract_path PASSED [  4%]
tests/integration/test_plan_service.py::test_migration_0004_and_plan_state_machine PASSED [  5%]
tests/integration/test_plan_service.py::test_plan_service_lifecycle_needs_review_and_zero_file_mutation PASSED [  5%]
tests/integration/test_plan_service.py::test_cloud_only_file_never_opened_and_routed_to_needs_review PASSED [  6%]
tests/integration/test_plan_service.py::test_5000_item_plan_builds_quickly PASSED [  7%]
tests/integration/test_scan_db.py::test_sqlite_pragmas_and_alembic_roundtrip PASSED [  8%]
tests/integration/test_scan_db.py::test_metadata_create_all_empty_session_roundtrip PASSED [  9%]
tests/ui/test_drift_view.py::test_menu_categories_list_needs_review_once PASSED [ 10%]
tests/ui/test_drift_view.py::test_drift_view_models_reassign_and_summary PASSED [ 11%]
tests/ui/test_drift_view.py::test_5000_item_plan_loads_into_drift_tree_models_smoothly PASSED [ 11%]
tests/ui/test_drift_view.py::test_main_window_build_plan_enables_plan_stage_not_apply PASSED [ 12%]
tests/ui/test_review_screen.py::test_review_screen_filters_accept_bulk_and_change_category PASSED [ 13%]
tests/ui/test_review_screen.py::test_review_keyboard_accept_and_main_window_stage_enabling PASSED [ 14%]
tests/ui/test_shell_smoke.py::test_stage_bar_and_mode_strip_states PASSED [ 15%]
tests/ui/test_shell_smoke.py::test_main_window_frameless_and_min_size PASSED [ 16%]
tests/ui/test_shell_smoke.py::test_main_window_constructs_and_shows PASSED [ 17%]
tests/ui/test_shell_smoke.py::test_main_window_repeated_construction PASSED [ 17%]
tests/ui/test_shell_smoke.py::test_scan_table_model_filter_and_sort PASSED [ 18%]
tests/ui/test_shell_smoke.py::test_qss_generation_for_both_themes PASSED [ 19%]
tests/ui/test_shell_smoke.py::test_bundled_fonts_load_static_families PASSED [ 20%]
tests/ui/test_shell_smoke.py::test_reading_column_labels_tooltips_and_status_filter PASSED [ 21%]
tests/ui/test_shell_smoke.py::test_scan_results_shows_read_documents_and_settings_ocr_section PASSED [ 22%]
tests/unit/test_architecture_imports.py::test_ui_does_not_import_forbidden_layers PASSED [ 23%]
tests/unit/test_architecture_imports.py::test_core_and_extractors_do_not_import_pyside6 PASSED [ 23%]
tests/unit/test_architecture_imports.py::test_no_destructive_file_ops_outside_fs_ops PASSED [ 24%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[CON.pdf-<lambda>] PASSED [ 25%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[prn.TXT-<lambda>] PASSED [ 26%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[LPT1.docx-<lambda>] PASSED [ 27%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[report. . .-<lambda>] PASSED [ 28%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[bad<>:"/\\|?*name.PDF-<lambda>] PASSED [ 29%]
tests/unit/test_classification_core.py::test_sanitize_filename_cases[raw_name5-<lambda>] PASSED [ 29%]
tests/unit/test_classification_core.py::test_sensitive_detector_positives_negatives_and_no_leaks PASSED [ 30%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[K-Electric bill consumer number 4001293 units consumed 350 meter reading 18200 due date 15-ke_electricity.pdf-Finance-confident] PASSED [ 31%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[LESCO electricity billing statement consumer number 99123 units consumed 420-bill_dec.pdf-Finance-worth_a_look] PASSED [ 32%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SSGC gas charges MMBTU 2.4 meter rent 40 due date 20-ssgc_gas.pdf-Finance-confident] PASSED [ 33%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[SNGPL gas bill gas charges 3200 MMBTU 1.8 meter rent 50-gas.pdf-Finance-confident] PASSED [ 34%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[KWSC water and sewerage charges water charges 950 gallons 4000-water_bill.pdf-Finance-confident] PASSED [ 35%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[PTCL broadband internet fiber internet 50 Mbps charges-ptcl_internet.pdf-Finance-worth_a_look] PASSED [ 35%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[StormFiber fiber internet broadband invoice 100 Mbps-stormfiber_internet.pdf-Finance-worth_a_look] PASSED [ 36%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Jazz postpaid bill mobile charges 1800 sim number 0300-jazz_mobile.pdf-Finance-confident] PASSED [ 37%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HBL statement of account opening balance 50000 closing balance 75000 IBAN PK12-hbl_bank_statement.pdf-Finance-confident] PASSED [ 38%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Meezan statement of account opening balance 120000 closing balance 140000-statement.pdf-Finance-confident] PASSED [ 39%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Sales tax invoice invoice number INV-99 STRN 123456 subtotal 40000 billing address-sales_invoice.pdf-Finance-confident] PASSED [ 40%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[FBR income tax return NTN 4455667 withholding challan tax year 2026-fbr_tax_return.pdf-Finance-confident] PASSED [ 41%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Payment receipt paid in full amount received 15000 transaction reference TX99-payment_receipt.pdf-Finance-confident] PASSED [ 41%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[NADRA National Identity Card CNIC identity number date of expiry-nadra_cnic.pdf-Personal-confident] PASSED [ 42%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Machine readable passport passport number issuing authority nationality-my_passport.pdf-Personal-confident] PASSED [ 43%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Family Registration Certificate birth certificate marital status-frc_certificate.pdf-Personal-confident] PASSED [ 44%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Nikahnama marriage registration certificate marital status guardian-nikahnama_certificate.pdf-Personal-worth_a_look] PASSED [ 45%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Personal correspondence dear friend yours sincerely warm regards-personal_letter.docx-Personal-worth_a_look] PASSED [ 46%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[HEC academic transcript CGPA 3.85 credit hours 132 semester Fall-hec_transcript.pdf-Education-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Conferred the degree Bachelor of Science university graduation diploma-bs_degree.pdf-Education-confident] PASSED [ 47%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Master of Science conferred the degree university graduation-ms_degree.pdf-Education-confident] PASSED [ 48%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Assignment submission course code CS-401 roll number 22L-1234 instructor-cs_assignment.docx-Education-worth_a_look] PASSED [ 49%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lecture notes syllabus learning objectives chapter summary-week1_notes.pdf-Education-worth_a_look] PASSED [ 50%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Curriculum vitae work experience professional summary technical skills references available-ali_resume.pdf-Work-confident] PASSED [ 51%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Quarterly report executive summary key performance milestone-q4_report.pdf-Work-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Employment agreement offer of employment probation period monthly salary-job_offer.pdf-Work-confident] PASSED [ 52%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Minutes of meeting action items attendees agenda-weekly_minutes.docx-Work-confident] PASSED [ 53%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Executive summary quarterly report key performance metrics-annual_report.pdf-Work-confident] PASSED [ 54%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Non-disclosure agreement hereinafter witnesseth governing law NDA-client_nda_agreement.pdf-Legal-confident] PASSED [ 55%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Legal notice solemnly affirm advocate notary-legal_notice.pdf-Legal-worth_a_look] PASSED [ 56%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Affidavit solemnly affirm notary advocate legal notice-sworn_notice.pdf-Legal-confident] PASSED [ 57%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Privacy policy terms and conditions data retention compliance-privacy_policy.pdf-Legal-confident] PASSED [ 58%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Lab report patient name hemoglobin reference range pathology specimen-cbc_lab.pdf-Health-confident] PASSED [ 58%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Medical prescription patient name dosage 500mg tablet physician-dr_prescription.pdf-Health-confident] PASSED [ 59%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Health insurance claim number policyholder deductible-health_insurance.pdf-Health-confident] PASSED [ 60%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Pathology lab report reference range patient name hemoglobin-blood_lab.pdf-Health-confident] PASSED [ 61%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Boarding pass e-ticket PNR XY123 flight number PK304 departure gate-flight_boarding_ticket.pdf-Travel-confident] PASSED [ 62%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Hotel reservation booking reference BR998 check-in check-out itinerary-hotel_booking.pdf-Travel-confident] PASSED [ 63%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Visa application entry permit embassy consulate-schengen_visa.pdf-Travel-confident] PASSED [ 64%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[E-ticket boarding pass flight number PNR-eticket_ticket.pdf-Travel-confident] PASSED [ 64%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Business proposal quotation scope of work valid until 30 days-vendor_quotation_proposal.pdf-Business-confident] PASSED [ 65%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Purchase order delivery challan PO number dispatched vendor code-po_challan.pdf-Business-confident] PASSED [ 66%]
tests/unit/test_classification_core.py::test_rule_engine_40_plus_synthetic_texts[Statement of work client deliverables stakeholders acceptance criteria-project_sow.docx-Business-confident] PASSED [ 67%]
tests/unit/test_classification_core.py::test_rule_engine_one_keyword_ambiguity_and_unknown PASSED [ 68%]
tests/unit/test_classification_core.py::test_classifier_failed_sensitive_and_low_confidence PASSED [ 69%]
tests/unit/test_extractors.py::test_docx_extractor_and_handle_release PASSED [ 70%]
tests/unit/test_extractors.py::test_xlsx_extractor_and_handle_release PASSED [ 70%]
tests/unit/test_extractors.py::test_pptx_extractor_and_handle_release PASSED [ 71%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-8] PASSED [ 72%]
tests/unit/test_extractors.py::test_text_extractor_encodings[utf-16] PASSED [ 73%]
tests/unit/test_extractors.py::test_text_extractor_encodings[cp1252] PASSED [ 74%]
tests/unit/test_extractors.py::test_csv_extractor_header_and_row_cap PASSED [ 75%]
tests/unit/test_extractors.py::test_pdf_text_extractor_does_not_invoke_ocr PASSED [ 76%]
tests/unit/test_extractors.py::test_pdf_encrypted_corrupt_blank_and_oversize PASSED [ 76%]
tests/unit/test_extractors.py::test_pdf_scanned_reports_ocr_unavailable_when_missing PASSED [ 77%]
tests/unit/test_extractors.py::test_ocr_scanned_pdf_and_images_when_tesseract_present PASSED [ 78%]
tests/unit/test_extractors.py::test_registry_supports_only_configured_extensions PASSED [ 79%]
tests/unit/test_extractors.py::test_pdfium_8_threads_over_3_scanned_pdfs_no_crash PASSED [ 80%]
tests/unit/test_organizer_and_safety.py::test_folder_name_and_all_category_destinations PASSED [ 81%]
tests/unit/test_organizer_and_safety.py::test_organizer_skips_already_organized_files PASSED [ 82%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rules PASSED [ 82%]
tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_symlink SKIPPED [ 83%]
tests/unit/test_organizer_and_safety.py::test_conflict_resolver_deterministic_case_insensitive_and_disk PASSED [ 84%]
tests/unit/test_scanner.py::test_scanner_nested_folders_and_metadata PASSED [ 85%]
tests/unit/test_scanner.py::test_scanner_filters_unsupported_and_ignored_temp_files PASSED [ 86%]
tests/unit/test_scanner.py::test_scanner_skips_inaccessible_file_gracefully PASSED [ 87%]
tests/unit/test_scanner.py::test_scanner_handles_1000_files PASSED       [ 88%]
tests/unit/test_scanner.py::test_scanner_respects_cancel_token PASSED    [ 88%]
tests/unit/test_scanner.py::test_scanner_detects_cloud_only_and_keeps_generic_reparse_points PASSED [ 89%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Business-#3E5C76] PASSED [ 90%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Education-#D98A1F] PASSED [ 91%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Finance-#0E8F8A] PASSED [ 92%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Health-#D2554B] PASSED [ 93%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Legal-#8A3FC0] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Needs_Review-#E6F23C] PASSED [ 94%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Other-#8A89A6] PASSED [ 95%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Personal-#C2477F] PASSED [ 96%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Travel-#2E8FD0] PASSED [ 97%]
tests/unit/test_theme_contrast.py::test_category_tab_label_contrast_ratios[Work-#4F7A28] PASSED [ 98%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[daylight-tokens0] PASSED [ 99%]
tests/unit/test_theme_contrast.py::test_theme_token_contrast_ratios[night_desk-tokens1] PASSED [100%]

======================= 116 passed, 1 skipped in 46.86s =======================
```
- **Skipped (1):** `tests/unit/test_organizer_and_safety.py::test_path_validator_rejects_symlink` — `OS does not permit unprivileged symlink creation`.

3. **App launch & migration `0004_plans_and_cloud_only`:**
   - Alembic upgraded `%LOCALAPPDATA%\ClutterAI\clutterai.db` cleanly (`Running upgrade 0003_classifications_table -> 0004_plans_and_cloud_only`).
   - `MainWindow` constructed/shown cleanly (`MAIN_LAUNCH_RC: 0`) and `python -m app.main` ran cleanly (`RUNNING_AFTER_4S:True`).

4. **Live Desktop Verification Checklist:**
   - Drift view visual look (Now/After panes, index tabs, marker edge) — **Not verified**
   - Live mouse drag-and-drop in After tree — **Not verified**
   - Curved Bezier connector line visual rendering — **Not verified**
   - Daylight / Night desk theme look on Drift view — **Not verified**

---

## 5. Definition of Done Check

- [x] `pytest` passes without warnings — **Yes** (`116 passed, 1 skipped, 0 warnings` in `46.86s`; skip is OS unprivileged symlink policy).
- [x] `python -m app.main` opens — **Yes** (`0004_plans_and_cloud_only` applied, `MAIN_LAUNCH_RC: 0`, `RUNNING_AFTER_4S:True`).
- [x] A classified session builds a plan — **Yes** (verified in `test_plan_service_lifecycle_needs_review_and_zero_file_mutation` and `test_main_window_build_plan_enables_plan_stage_not_apply`).
- [x] Drift view shows it and reassigning updates the plan — **Yes** (verified in `test_drift_view_models_reassign_and_summary` and `test_5000_item_plan_loads_into_drift_tree_models_smoothly`; live desktop look **Not verified**).
- [x] No user file was modified — **Yes** (SHA-256 tree hash verified identical before and after plan operations).

---

## 6. Deviations from Architecture.md or Design.md

1. **Both `Needs_Review` forms normalized:** `CATEGORY_TREE` retains `"Needs_Review": ("Uncertain",)` and `"Other": ("General", "Needs_Review")` for backwards compatibility, while `is_needs_review_category`, `PlanOrganizer`, `PlanService`, and `iter_menu_categories` treat both identically and list Needs Review once.
2. **Re-opening `Scan` on an analyzed session:** Opening a previously classified session from Dashboard enables `Review` (and `Plan` if an active plan exists) in `StageBar` automatically from DB state.

---

## 7. Known Issues, Limitations, and TODOs for Sprint 4 (M5)

- **Manual live-desktop QA pending:** Visually test Drift view in Daylight/Night desk themes, live drag-and-drop between folders, curved connector line tracking during scroll/expand, and `"Move to…"` menu.
- **Sprint 4 (M5 — Safe Execution + Seal):** Implement `safety/fs_ops.py` (only module permitted to move user files), `safety/operation_executor.py`, `services/execution_service.py`, `operations` + `operation_items` migration, `ui/widgets/seal.py` (1200ms hold-to-apply), and `ui/execution_progress.py`.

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
- **I2 & I5 (No user file move/overwrite/delete outside `fs_ops.py`):** Confirmed (`test_no_destructive_file_ops_outside_fs_ops` **PASSED**; `stats.overwritten == 0` always).
- **I3 (Scan, extract, classify, plan, preview are read-only):** Confirmed (SHA-256 hash check before/after plan lifecycle identical; cloud-only files never opened).
- **I4, I6, I7, I8, I9, I10:** Execution and cloud AI remain disabled/unimplemented in Sprint 3; app works 100% offline with zero secrets.
