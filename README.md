# ClutterAI

ClutterAI is a local-first Windows desktop document organizer built with Python 3.12 and PySide6. It reads your documents on this PC, proposes a clean folder layout before touching anything, moves files only after you hold the **Seal** to approve, journals every move in SQLite, and supports full or partial Undo and crash recovery.

## Features

- **Read-only until you apply:** Scan, text extraction, local rule-based classification, review, and plan preview never modify your files.
- **Supported document types:** `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.txt`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.tiff`, `.bmp`, and `.webp`.
- **Optional local OCR:** Scanned PDFs and document images can be read using Tesseract OCR (not bundled in v1.0; all other formats work without it).
- **Safe execution:** Never overwrites and never deletes user files. Name collisions get numeric suffixes (`name (2).pdf`). All moves go through a single guarded module (`app/safety/fs_ops.py`).
- **Optional Groq AI for uncertain files (off by default):** Opt-in BYOK checking sends only a masked excerpt (up to 2,000 characters) for uncertain, non-sensitive documents using `openai/gpt-oss-120b`. Every send is recorded in `cloud_audit` (hash and length only).
- **Software-project & system protection:** Refuses whole drives and system folders, skips software project folders (`node_modules`, `.git`, folders containing `package.json`, `pyproject.toml`, `requirements.txt`, etc.), and shows an inline note when unsupported files (like `.xls`) are skipped.
- **Operation journal & Undo:** Every move is journaled before and after it happens. Undo restores files in reverse order, never overwrites, recreates missing parent folders, and removes only empty folders ClutterAI created.
- **Crash recovery:** On startup, ClutterAI checks the disk for interrupted operations (read-only) and prompts you to **Resume**, **Undo what moved**, or **Leave as is**.
- **Themes:** Follows Windows appearance by default (`Daylight` light theme or `Night desk` dark theme), configurable in **Settings**.

## Privacy summary

ClutterAI runs locally on this PC by default. Optional Groq checking is **off by default**, strictly opt-in via a consent dialog, excludes sensitive files and sensitive categories, masks emails/CNIC/IBAN/phones/long digit runs, stores your API key solely in Windows Credential Manager (`keyring`), and records only hash and character length in `cloud_audit`. See [docs/Privacy.md](docs/Privacy.md).

## Requirements

- **End users:** Windows 10/11 (64-bit). Optional: [Tesseract OCR (UB Mannheim)](https://github.com/UB-Mannheim/tesseract/wiki) for scanned PDFs and photos of documents.
- **Developers:** Windows 10/11 (64-bit), Python 3.12, optional Inno Setup 6 (`ISCC.exe`) to compile the setup installer.

## Install (end users)

1. Download `ClutterAI-Setup-1.0.0.exe` (unsigned in v1.0; see [docs/ReleaseChecklist.md](docs/ReleaseChecklist.md) for SmartScreen guidance and SHA-256 verification).
2. Run the installer. It installs per-user into `%LOCALAPPDATA%\Programs\ClutterAI` (no administrator rights required).
3. Launch **ClutterAI** from the Start menu (or optional desktop shortcut).

## Build from source

```powershell
# Run from the repository root using the existing .venv
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
```

Optional flags:
- `-CleanVenv` — create a fresh `.venv-build` from `requirements.txt` and `requirements-dev.txt` before building.
- `-SkipInstaller` — build `dist\ClutterAI\ClutterAI.exe` and run its self-test, skipping Inno Setup compilation.

Outputs (gitignored):
- Portable bundle: `dist\ClutterAI\ClutterAI.exe`
- Self-test report: `dist\selftest.json`
- Installer: `installer\Output\ClutterAI-Setup-1.0.0.exe`

## Run tests and self-test

```powershell
# Run the full automated test suite
.\.venv\Scripts\python.exe -m pytest -v

# Run the headless self-test from source (uses an isolated temp data dir)
.\.venv\Scripts\python.exe -m app.main --selftest --selftest-out dist\selftest-source.json

# Run the headless self-test on the frozen executable
.\dist\ClutterAI\ClutterAI.exe --selftest --selftest-out dist\selftest.json
```

## Project layout

```text
app/
  main.py            # Bootstrap, --selftest CLI, logging, crash recovery, MainWindow
  paths.py           # Runtime paths (source & PyInstaller _MEIPASS) + CLUTTERAI_DATA_DIR
  config.py          # Settings model, limits, supported extensions, excluded patterns
  context.py         # Manual dependency injection (AppContext)
  selftest.py        # Automated 9-check self-test runner
  domain/            # CATEGORY_TREE, enums, dataclasses
  core/              # Scanner, rule engine, sensitive detector, classifier, organizer
  extractors/        # pypdf, pypdfium2, docx, xlsx, pptx, image, text/csv
  ocr/               # Optional Tesseract OCR wrapper
  safety/            # fs_ops (only writer), PathValidator, ConflictResolver, executor, undo, recovery
  services/          # Scan, Extraction, Classification, Plan, Execution, Undo, History, Settings
  db/                # SQLAlchemy ORM, repositories, Alembic migrations (programmatic config)
  ui/                # PySide6 screens, custom widgets (Seal, ScanDial, Timeline), theme, fonts
resources/           # Bundled OFL fonts, icon, selftest_sample.pdf
tools/               # Build script, icon generator, PDF generator, category tree renderer
installer/           # Inno Setup script (ClutterAI.iss) and version_info.txt
docs/                # UserGuide, Privacy, ReleaseChecklist, Sprint reports
tests/               # unit, integration, and pytest-qt UI tests
```

## Documentation

- [User Guide](docs/UserGuide.md)
- [Privacy Policy](docs/Privacy.md)
- [Release Checklist](docs/ReleaseChecklist.md)
- [Third-Party Licenses](THIRD_PARTY_LICENSES.md)

## Streamlit web demo (optional)

A separate browser demo lives in `web/streamlit_app.py` (uses the same Archival Spruce & Carbon-Pine palette and pure-Python engine, zero changes to the desktop app):

```powershell
python -m pip install -r requirements-streamlit.txt
streamlit run web/streamlit_app.py
```

On Streamlit Community Cloud, point the app entrypoint to `web/streamlit_app.py` and dependencies to `requirements-streamlit.txt`.
