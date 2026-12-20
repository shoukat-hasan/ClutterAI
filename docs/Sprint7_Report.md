# ClutterAI — Sprint 7 Report (M8: Windows Build, Installer, Docs, Frozen Self-Test)

## 1. Scope

- **Milestone:** Sprint 7 (M8) — Runtime path helpers, console-less safety, programmatic Alembic migrations, headless `--selftest` CLI (9 checks), multi-size `.ico` icon, PyInstaller `onedir` bundle (`clutterai.spec`), Inno Setup 6 per-user installer (`installer/ClutterAI.iss`), `Settings > OCR` "How to install" button, `Settings > About` licences card, user/privacy/release docs, `THIRD_PARTY_LICENSES.md`, and unit tests.
- **Date:** 2026-12-20
- **Environment:** Windows, **Python 3.12.10** (`.venv`), **PyInstaller 6.22.3**, **Inno Setup 6** (`C:\Users\Dell\AppData\Local\Programs\Antigravity IDE\resources\app\node_modules\innosetup\bin\ISCC.exe`).
- **Explicitly left out:**
  - No new product features; no Groq/cloud integration (planned, off, not available in this version).
  - Tesseract OCR is not bundled in v1.0.
  - Installer was **not** installed or run on this machine, and `%LOCALAPPDATA%\ClutterAI` was **not** touched.

---

## 2. Files Created or Modified

### Part 0 — Preflight & Versioning
- `app/__init__.py` — Set `__version__ = "1.0.0"` as the single version source.
- `requirements-dev.txt` — Added `pyinstaller>=6.0` (not in `requirements.txt`).
- `.gitignore` — Added `installer/Output/`, `*.spec.bak`, `*.spec.backup` (`build/` and `dist/` were already ignored).

### Part 1 — Runtime Paths, Console Safety, Programmatic Alembic & Self-Test
- `app/paths.py` — Added `is_frozen()`, `resource_base_dir()`, `resource_path()`, `data_dir()` (respects `CLUTTERAI_DATA_DIR`), `db_path()`, `logs_dir()`, `settings_path()`, and `safe_print()`.
- `app/config.py` — Reads `APP_VERSION` from `app.__version__`; delegates all path functions to `app/paths.py`.
- `app/ui/fonts.py` — Loads fonts via `resource_path("resources/fonts")`.
- `app/db/bootstrap.py` — Programmatic Alembic `Config()` (`script_location = resource_path("app/db/migrations")`, `%`-escaped `sqlalchemy.url`) with fast stdlib `sqlite3` head check; no `alembic.ini` needed at runtime.
- `app/main.py` — Added `multiprocessing.freeze_support()`, guarded loguru stderr sink when `sys.stderr is None` / frozen, switched to `app.db.bootstrap.ensure_database_ready()`, and added `--selftest --selftest-out <file.json>` before any window is created.
- `tools/make_selftest_pdf.py` & `resources/assets/selftest_sample.pdf` — Generated and committed tiny 1,697-byte single-page PDF with known invoice text (`K-Electric Electricity Bill`, `Consumer Number: 0400012345678`).
- `app/selftest.py` — Implemented all 9 self-test checks with isolated temp `CLUTTERAI_DATA_DIR` and socket blocking during the run.

### Part 2 & 3 — Icon, PyInstaller, Build Script & Inno Setup Installer
- `tools/make_icon.py` & `resources/icons/ClutterAI.ico` — Generated multi-size icon (16/24/32/48/64/128/256 px, 19,421 bytes): ultramarine `#3A33F2` rounded square, white folder-with-tab, small citron `#E6F23C` dot.
- `installer/version_info.txt` — Windows PE version metadata (`1.0.0`).
- `clutterai.spec` — `onedir`, `console=False`, icon, version info, bundled `resources/`, `app/db/migrations/`, `THIRD_PARTY_LICENSES.md`, `pypdfium2` / `pypdfium2_raw` dynamic libs + data, `keyring.backends`, `sqlalchemy.dialects.sqlite`, `alembic`, `logging.config`, `configparser`, `sqlite3`, `loguru`, lazy extractors; excludes `tests`, `pytest`, `hypothesis`, `reportlab`, and unused Qt modules.
- `tools/build_windows.ps1` — `-CleanVenv` (off by default) and `-SkipInstaller`; builds from `.venv`, runs `pytest`, runs PyInstaller, verifies `pdfium.dll` in `dist`, runs `dist\ClutterAI\ClutterAI.exe --selftest --selftest-out dist\selftest.json` with quoted path and temp `CLUTTERAI_DATA_DIR`, reports `dist` size, locates `ISCC.exe` (exact provided path first, then `PATH`, then defaults), compiles `installer/ClutterAI.iss` with `/DAppVersion=<version>`.
- `installer/ClutterAI.iss` & `docs/InstallerPrivacyNote.txt` — Per-user Inno Setup 6 installer (`PrivilegesRequired=lowest`, `{localappdata}\Programs\ClutterAI`), Start menu shortcut, optional desktop shortcut, uninstaller prompting *"Also remove history and settings?"* (default No), privacy note after install, output `ClutterAI-Setup-1.0.0.exe`.
- `app/ui/settings.py` — Added `Settings > Advanced > OCR` explanation and `"How to install"` button opening `https://github.com/UB-Mannheim/tesseract/wiki` via `QDesktopServices.openUrl`. Added `Settings > About` card with `v1.0.0`, cloud/Groq status, and installed component licenses. Wrapped Settings in a `QScrollArea`.

### Part 4 & 5 — Documentation & Unit Tests
- `tools/render_category_tree.py` — Generates the `ClutterAI_Organized/` folder tree directly from `CATEGORY_TREE`.
- `README.md` — Overview, features, requirements, install, build, tests/self-test, project layout, privacy summary.
- `docs/UserGuide.md` — Plain-language end-to-end guide, exact `Needs Review` executor behavior, generated folder tree, OCR setup, troubleshooting.
- `docs/Privacy.md` — Local-only storage details, no document text in DB/logs, cloud/Groq planned/off/unavailable, deletion instructions.
- `THIRD_PARTY_LICENSES.md` — Exact versions and license identifiers read from installed `.venv` package metadata plus the three SIL OFL 1.1 fonts.
- `docs/ReleaseChecklist.md` — Build checks, `Get-FileHash` SHA-256 verification, unsigned SmartScreen warning guidance, clean Windows machine checklist.
- `tests/unit/test_packaging_and_selftest.py` — Unit tests for `resource_path` normal/frozen, `CLUTTERAI_DATA_DIR` override, `safe_print` & loguru when `stdout`/`stderr` are `None`, and full in-process self-test JSON shape.

---

## 3. Implementation Checklist

- **Part 0 (Preflight, `pyinstaller` in `requirements-dev.txt`, `__version__ = "1.0.0"`):** **Done**
- **Part 1 (`app/paths.py`, console guards, programmatic Alembic, `selftest_sample.pdf`, `--selftest`):** **Done**
- **Part 2 (`clutterai.spec`, `tools/make_icon.py`, `installer/version_info.txt`, `tools/build_windows.ps1`):** **Done**
- **Part 3 (`installer/ClutterAI.iss`, `Settings > OCR` "How to install", `Settings > About`):** **Done**
- **Part 4 (`README.md`, `docs/UserGuide.md`, `docs/Privacy.md`, `THIRD_PARTY_LICENSES.md`, `docs/ReleaseChecklist.md`):** **Done**
- **Part 5 (Unit tests, full `pytest`, `tools/build_windows.ps1` run, frozen exe self-test, installer exe):** **Done**

---

## 4. Exact Outputs & Build Metrics

1. **New dependencies added:**
   - Runtime (`requirements.txt`): **None**
   - Dev only (`requirements-dev.txt`): `pyinstaller>=6.0` (installed version: `6.22.3`)

2. **Preflight versions:**
   - Python: `Python 3.12.10`
   - PyInstaller: `6.22.3`
   - Inno Setup: `Inno Setup 6 Command-Line Compiler` at `C:\Users\Dell\AppData\Local\Programs\Antigravity IDE\resources\app\node_modules\innosetup\bin\ISCC.exe`

3. **Full `pytest` result (run inside `tools/build_windows.ps1`):**
   ```text
   158 passed in 60.03s (0:01:00)
   ```
   *(0 failed, 0 skipped, 0 warnings.)*

4. **Bundle & installer sizes + SHA-256:**
   - `dist\ClutterAI`: **141.06 MB** (`147,907,237` bytes)
   - PDFium DLL verified: `dist\ClutterAI\_internal\pypdfium2_raw\pdfium.dll` (`7,835,648` bytes)
   - `installer\Output\ClutterAI-Setup-1.0.0.exe`: **48.32 MB**
   - SHA-256: `96242B8914966BBB2CA2FFBFA81B1450701F90D710B1EC6ED07CF35D416410D7`
   - Bundle hygiene check: `0` `.env`, `0` `.db` files; all 3 font `OFL.txt` files and `THIRD_PARTY_LICENSES.md` present.

5. **Exact frozen exe self-test JSON (`dist\selftest.json`, exit code `0`):**
   ```json
   {
     "app_version": "1.0.0",
     "frozen": true,
     "python": "3.12.10",
     "overall_passed": true,
     "required_failed": [],
     "checks": [
       {
         "name": "migrations_to_head",
         "required": true,
         "passed": true,
         "elapsed_ms": 431.45,
         "detail": {
           "head": "0005_operations_journal",
           "db_exists": true
         }
       },
       {
         "name": "bundled_fonts",
         "required": true,
         "passed": true,
         "elapsed_ms": 85.04,
         "detail": {
           "display": "Bricolage Grotesque",
           "ui": "Hanken Grotesk",
           "mono": "JetBrains Mono",
           "loaded_count": 4
         }
       },
       {
         "name": "import_all_app_modules",
         "required": true,
         "passed": true,
         "elapsed_ms": 1053.0,
         "detail": {
           "module_count": 64,
           "frozen": true
         }
       },
       {
         "name": "pdf_extract_and_render",
         "required": true,
         "passed": true,
         "elapsed_ms": 38.02,
         "detail": {
           "pdf_path": "D:\\MERNIX Studio\\ClutterAI\\dist\\ClutterAI\\_internal\\resources\\assets\\selftest_sample.pdf",
           "text_chars": 160,
           "rendered_size": [612, 792]
         }
       },
       {
         "name": "keyring_backend",
         "required": false,
         "passed": true,
         "elapsed_ms": 61.9,
         "detail": {
           "backend": "keyring.backends.Windows.WinVaultKeyring",
           "usable": true,
           "priority": 5
         }
       },
       {
         "name": "tesseract_status",
         "required": false,
         "passed": true,
         "elapsed_ms": 711.72,
         "detail": {
           "found": true,
           "version": "v5.5.3.20260724",
           "languages": ["ara", "eng", "equ", "hin", "osd", "urd"],
           "path": "C:\\Program Files\\Tesseract-OCR\\tesseract.EXE"
         }
       },
       {
         "name": "crash_recovery_empty_db",
         "required": true,
         "passed": true,
         "elapsed_ms": 73.97,
         "detail": {
           "reports_count": 0
         }
       },
       {
         "name": "safety_path_roundtrip",
         "required": true,
         "passed": true,
         "elapsed_ms": 586.03,
         "detail": {
           "files_tested": 6,
           "moved_count": 6,
           "restored_count": 6,
           "organized_dir_removed": true,
           "tree_matches_original": true
         }
       },
       {
         "name": "no_network_connections",
         "required": true,
         "passed": true,
         "elapsed_ms": 0.0,
         "detail": {
           "network_attempts": 0,
           "cloud_enabled": false
         }
       }
     ]
   }
   ```

6. **Manual / human verification checklist:**
   - Running `ClutterAI-Setup-1.0.0.exe` on a machine — **Not verified** (prohibited by sprint hard rule)
   - Clean Windows VM test without Python/Tesseract — **Not verified**
   - Unsigned exe SmartScreen prompt (`More info` > `Run anyway`) — **Not verified**
   - Visual look of Start menu / desktop shortcuts and `ClutterAI.ico` in Explorer — **Not verified**
   - Uninstaller prompt (`Also remove history and settings?` Yes/No) — **Not verified**
   - Live click test of `Settings > Advanced > How to install` opening default browser — **Not verified**

---

## 5. Definition of Done Check

- [x] `pytest` passes without warnings — **Yes** (`158 passed in 60.03s`, 0 failures, 0 skipped, 0 warnings).
- [x] `dist\ClutterAI\ClutterAI.exe --selftest` exits `0` with every check passed — **Yes** (`overall_passed: true`, `required_failed: []`).
- [x] Installer exe is produced — **Yes** (`installer\Output\ClutterAI-Setup-1.0.0.exe`, **48.32 MB**).
- [x] Docs exist and match the code — **Yes** (`README.md`, `docs/UserGuide.md`, `docs/Privacy.md`, `THIRD_PARTY_LICENSES.md`, `docs/ReleaseChecklist.md`).

---

## 6. Issues Found & Fixed During Frozen Build

1. **`migrations_to_head` failed on first frozen build (`ModuleNotFoundError: No module named 'logging.config'`):** Added `logging.config`, `configparser`, and `sqlite3` to `hiddenimports` in `clutterai.spec`.
2. **`import_all_app_modules` failed on first frozen build (`ModuleNotFoundError: No module named 'app.main'`):** PyInstaller executes the entry script as `__main__` instead of storing `app.main` in PYZ; removed `app.main` from the frozen explicit module list in `app/selftest.py`.
3. **Spaces in repo path broke `Start-Process -ArgumentList` in `tools/build_windows.ps1`:** Quoted `"$SelfTestJson"` inside a single argument string so `D:\MERNIX Studio\ClutterAI\dist\selftest.json` parses cleanly.
4. **Source self-test DTO mismatch (`ScanResultPayload.processed_files`):** Fixed to `scan_res.total_files` in `app/selftest.py`.

---

## 7. Known Limitations

- Installer is **unsigned** in v1.0 (SmartScreen warning expected; documented in `docs/ReleaseChecklist.md`).
- Tesseract OCR is **not bundled** in v1.0 (user-installed optional dependency linked from `Settings > Advanced`).
- Cloud/Groq checking is **planned, off, and not available in this version**.
- `pypdfium2` warning logs about `tzdata`, `pysqlite2`, and `MySQLdb` in PyInstaller analysis are harmless optional imports not used on Windows/SQLite.

---

## 8. How to Build and Verify

```powershell
# Default build from existing .venv
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1

# Optional flags
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1 -SkipInstaller
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1 -CleanVenv

# Verify installer hash
Get-FileHash .\installer\Output\ClutterAI-Setup-1.0.0.exe -Algorithm SHA256
```

---

## 9. Invariant Check (I1–I10)

- **I1 (UI calls services only):** Confirmed (`test_ui_does_not_import_forbidden_layers` **PASSED**; `SettingsScreen` uses `QDesktopServices` only for external URL help).
- **I2 & I5 (Only `fs_ops.py` modifies user files; never overwrite or delete):** Confirmed (`test_no_destructive_file_ops_outside_fs_ops` **PASSED**; frozen self-test `safety_path_roundtrip` verified exact SHA-256 and tree restoration after undo).
- **I3 & I4 (Read-only stages; approved plan required):** Confirmed in frozen self-test and integration suite.
- **I7, I8, I10 (Offline, cloud off, no secrets):** Confirmed (`no_network_connections`: `network_attempts: 0`, `cloud_enabled: false`; zero `.env` or `.db` files in `dist\ClutterAI`).
- **I9 (Journaled before and after):** Confirmed across all execution and undo tests and frozen self-test.
