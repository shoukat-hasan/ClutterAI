# ClutterAI — Architecture.md

Project architecture for ClutterAI v1.0 (Windows desktop, Python 3.12, PySide6).
Source of truth order: this file > Blueprint PDF for code structure; `Design.md` for UI.
Use this file as the context doc for coding sessions. Do not scan the whole codebase to understand the structure.

---

## 1. Non-negotiable invariants

| # | Rule | Enforced by |
|---|---|---|
| I1 | UI never touches the filesystem. UI calls services only. | Code review + import rule (section 3) |
| I2 | Only `ExecutionService` and `UndoService` may modify user files. | Single module `app/safety/fs_ops.py` is the only place calling `os.replace` / `shutil.move` on user files |
| I3 | Scan, extract, classify, plan, preview are read-only. | No write API exposed to those services |
| I4 | No file moves without an approved plan. | `ExecutionService` rejects any plan not in `approved` state |
| I5 | Never overwrite, never delete user files. | Conflict resolver always suffixes; no `os.remove` on user files exists in the codebase |
| I6 | AI output is data, never a path or a command. | `ResponseValidator` + `PathValidator` |
| I7 | Cloud AI is off by default and per-category opt-in. | `CloudGate` (section 8) |
| I8 | App must fully work offline with cloud disabled. | Local rules + OCR path never depends on Groq |
| I9 | Every file change is journaled before and after it happens. | Operation journal (section 9) |
| I10 | No secrets in code, config files, logs or the executable. | `keyring` (Windows Credential Manager) |

---

## 2. System overview

Modular monolith, local-first. One process, one SQLite file, background workers for long jobs.

```
┌──────────────────────────────────────────────────────────┐
│ UI (PySide6)           signals / slots only              │
├──────────────────────────────────────────────────────────┤
│ Services (application layer, one per use case)           │
│  Scan · Extract · Classify · Plan · Execute · Undo ·     │
│  History · Settings                                      │
├───────────────┬──────────────────┬───────────────────────┤
│ Domain/Core   │ Adapters         │ Safety                │
│ scanner       │ extractors/*     │ path_validator        │
│ rule_engine   │ ocr_engine       │ conflict_resolver     │
│ classifier    │ groq_client      │ fs_ops (only writer)  │
│ organizer     │ keyring_store    │ operation_executor    │
│               │                  │ undo_manager          │
├───────────────┴──────────────────┴───────────────────────┤
│ Persistence: SQLAlchemy 2 + SQLite (WAL) + Alembic       │
└──────────────────────────────────────────────────────────┘
```

Dependency direction is one way: UI → services → core/adapters/safety → persistence. Core never imports UI. Adapters never import services.

---

## 3. Folder structure

```
clutter-ai/
├── app/
│   ├── main.py                    # bootstrap: config, logging, DB, AppContext, MainWindow
│   ├── config.py                  # Settings model (pydantic), paths, thresholds, supported extensions
│   ├── context.py                 # AppContext: wires services (manual dependency injection)
│   ├── jobs/
│   │   ├── job_runner.py          # QThreadPool wrapper, CancelToken, progress signals
│   │   └── cancel.py
│   ├── domain/
│   │   ├── models.py              # dataclasses: ScannedFile, ExtractionResult, Classification, PlanItem...
│   │   ├── categories.py          # controlled category tree (single source of truth)
│   │   └── enums.py               # PlanStatus, ItemAction, OpStatus, ConfidenceBand
│   ├── core/
│   │   ├── scanner.py
│   │   ├── metadata.py
│   │   ├── rule_engine.py         # stage A
│   │   ├── sensitive_detector.py  # regex: CNIC, IBAN, account no., passport
│   │   ├── classifier.py          # orchestrator A -> gate -> C -> D
│   │   ├── organizer.py           # plan builder
│   │   └── filename.py            # sanitize + Windows rules
│   ├── extractors/
│   │   ├── base.py
│   │   ├── pdf_extractor.py       # pypdf (text) + pypdfium2 (page render for OCR)
│   │   ├── docx_extractor.py
│   │   ├── xlsx_extractor.py
│   │   ├── pptx_extractor.py
│   │   ├── image_extractor.py
│   │   ├── text_extractor.py      # txt + csv
│   │   └── registry.py            # extension -> extractor
│   ├── ocr/
│   │   └── ocr_engine.py
│   ├── ai/
│   │   ├── groq_client.py
│   │   ├── cloud_gate.py
│   │   ├── prompts.py
│   │   ├── schemas.py             # pydantic AI response models
│   │   └── response_validator.py
│   ├── safety/
│   │   ├── path_validator.py
│   │   ├── conflict_resolver.py
│   │   ├── fs_ops.py              # ONLY module allowed to move user files
│   │   ├── operation_executor.py
│   │   ├── undo_manager.py
│   │   └── recovery.py            # startup crash reconciliation
│   ├── services/
│   │   ├── scan_service.py
│   │   ├── extraction_service.py
│   │   ├── classification_service.py
│   │   ├── plan_service.py
│   │   ├── execution_service.py
│   │   ├── undo_service.py
│   │   ├── history_service.py
│   │   └── settings_service.py
│   ├── db/
│   │   ├── engine.py              # engine, WAL pragma, session factory
│   │   ├── models.py              # SQLAlchemy ORM tables
│   │   ├── repositories.py        # query functions per aggregate
│   │   └── migrations/            # Alembic
│   └── ui/
│       ├── theme.py               # tokens from Design.md -> QSS
│       ├── fonts.py               # loads bundled fonts
│       ├── main_window.py         # frameless shell, stage bar, mode strip
│       ├── stage_bar.py           # (replaces sidebar.py from blueprint)
│       ├── mode_strip.py
│       ├── widgets/               # seal.py, index_tab.py, confidence_mark.py, document_row_delegate.py
│       ├── dashboard.py
│       ├── folder_selector.py
│       ├── scan_results.py
│       ├── classification_review.py
│       ├── organization_preview.py
│       ├── execution_progress.py
│       ├── activity_history.py
│       └── settings.py
├── resources/
│   ├── fonts/                     # + OFL.txt for each
│   ├── icons/
│   └── assets/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── ui/                        # pytest-qt
│   └── data/                      # sample_documents, duplicates, expected_output
├── docs/                          # Blueprint, Design.md, Architecture.md
├── requirements.txt
├── requirements.lock              # pinned after first successful install
├── alembic.ini
├── pyproject.toml
└── clutterai.spec                 # PyInstaller
```

Import rule (add a test that fails the build if broken):
- `app/ui/**` may import `app.services`, `app.domain`, `app.jobs`. It must not import `os`/`shutil` for file operations, `app.safety.fs_ops`, `app.core`, `app.adapters`, or `app.db`.
- `app/core/**` and `app/extractors/**` must not import `PySide6`.

---

## 4. Key contracts

```python
# app/domain/models.py
@dataclass(frozen=True)
class ScannedFile:
    path: str                  # canonical absolute path
    filename: str
    extension: str             # lowercase, with dot
    size_bytes: int
    modified_at: datetime
    mime_type: str | None

@dataclass
class ExtractionResult:
    text: str
    success: bool
    page_count: int | None = None
    used_ocr: bool = False
    warning: str | None = None
    error_code: str | None = None   # "password_protected", "corrupt", "ocr_unavailable", "empty"

@dataclass
class Classification:
    category: str
    subcategory: str
    document_type: str
    suggested_filename: str
    confidence: float          # 0..1
    source: Literal["rule", "ai", "manual"]
    reason: str
    sensitive: bool            # decided locally, never by the AI
```

```python
# app/extractors/base.py
class BaseExtractor(Protocol):
    def extract(self, file_path: str) -> ExtractionResult: ...
```

```python
# app/core/classifier.py
class DocumentClassifier:
    def classify(self, f: ScannedFile, ex: ExtractionResult, policy: CloudPolicy) -> Classification:
        # 1. rule_engine.score(ex.text, f.filename) -> best candidate + score
        # 2. sensitive_detector.scan(ex.text) -> sensitive flag
        # 3. if score >= HIGH: return rule result
        # 4. if CloudGate.allows(f, classification_candidate, policy): call Groq, validate, return
        # 5. else: return rule result (or Needs Review if below REVIEW threshold)
        ...
```

```python
# app/safety/path_validator.py
class PathValidator:
    def __init__(self, authorized_root: Path): ...
    def validate_source(self, p: Path) -> None: ...          # exists, is file, not symlink/junction, not protected
    def validate_destination(self, p: Path) -> None: ...     # inside root/ClutterAI_Organized, no traversal, no reserved names
```

```python
# app/jobs/job_runner.py
class CancelToken:                      # thin wrapper over threading.Event
    def cancel(self) -> None: ...
    @property
    def cancelled(self) -> bool: ...

class JobSignals(QObject):
    progress = Signal(int, int, str)    # done, total, current item
    finished = Signal(object)           # result payload
    failed = Signal(str)                # user-readable error
    cancelled = Signal()
```

---

## 5. End-to-end flow and states

```
Select folder
   │
   ▼
[ScanService]  read-only ──► files table (status: discovered)
   │
   ▼
[ExtractionService]  read-only ──► extraction_status per file (ok / ocr / failed)
   │
   ▼
[ClassificationService]  read-only ──► classifications (rule or ai)
   │                                      └── low confidence → Needs Review
   ▼
[Review UI]  user accepts / changes category  ──► classification source = manual
   │
   ▼
[PlanService]  read-only ──► organization_plans (draft) + plan_items
   │            (conflicts resolved in preview, not at execution)
   ▼
[Preview UI / Drift view]  status: awaiting_approval
   │  user holds Seal
   ▼
[ExecutionService]  WRITES ──► operations + operation_items (journal)
   │
   ▼
completed | partially_completed | failed
   │
   ▼
[UndoService]  WRITES (reverse) ──► operation_items.reversal_status
```

Plan status machine: `draft → awaiting_approval → approved → executing → completed | partially_completed | failed`, plus `cancelled` from `draft` / `awaiting_approval`. Transitions are validated in one function `PlanService.transition(plan_id, to_status)`. Any other jump raises.

Stage bar in the UI mirrors this: a stage is enabled only when the previous stage's output exists in the DB.

---

## 6. Database (SQLite + SQLAlchemy 2 + Alembic)

Location: `%LOCALAPPDATA%\ClutterAI\clutterai.db`. Pragmas on every connection: `journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`, `busy_timeout=5000`.

Tables from the blueprint, with additions marked (+):

| Table | Key columns |
|---|---|
| `scan_sessions` | id, root_path, status, total_files, processed_files, started_at, completed_at |
| `files` | id, scan_session_id FK, original_path, filename, extension, size_bytes, modified_at, mime_type, extraction_status, (+) extraction_error, (+) sha256 nullable, (+) text_excerpt_hash |
| `classifications` | id, file_id FK, category, subcategory, document_type, confidence, source, suggested_filename, reason, (+) sensitive, (+) is_current, created_at |
| `organization_plans` | id, scan_session_id FK, status, total_items, approved_at, created_at |
| `plan_items` | id, plan_id FK, file_id FK, action, destination_path, suggested_filename, status, (+) conflict_note |
| `operations` | id, plan_id FK, status, started_at, finished_at, (+) app_version |
| `operation_items` | id, operation_id FK, plan_item_id FK, source_path, destination_path, sha256_before, size_bytes, status, error_message, reversal_status, executed_at, reversed_at |
| (+) `cloud_audit` | id, file_id FK, sent_at, model, excerpt_chars, excerpt_hash, category_hint |

Notes:
- `classifications.is_current` lets manual overrides supersede AI/rule rows without deleting history.
- `cloud_audit` stores what was sent (hash and length, not the text), so the History screen can answer "what left my PC?".
- Indexes: `files(scan_session_id)`, `files(original_path)`, `files(sha256)`, `plan_items(plan_id)`, `operation_items(operation_id)`, `operation_items(status)`.
- Unique: `plan_items(plan_id, file_id)`.
- Paths stored as canonical absolute paths (`Path.resolve()`), case preserved, compared case-insensitively on Windows.
- One session per thread. Workers open their own session; sessions are never shared across threads.

---

## 7. Threading model

- Main thread: UI only.
- `JobRunner` (QThreadPool) runs one long job at a time per stage: scan, extract+classify, execute, undo.
- Inside the extract+classify job: `ThreadPoolExecutor(max_workers=4)` for extraction, OCR capped at 2 concurrent (Tesseract is heavy), Groq calls capped at 2 concurrent with backoff.
- Progress is throttled to at most 10 UI updates per second.
- Every job takes a `CancelToken` and checks it between items. Cancel during execution finishes the current file, journals it, then stops.
- Results go back to the UI only via signals carrying small payloads (ids, counts). The UI re-reads from the DB through services.

---

## 8. Classification and privacy pipeline

1. **Normalise text** (lowercase, collapse whitespace, strip diacritics where relevant).
2. **Rule engine** scores each category from weighted signals (word-boundary matches, filename hints, multiple signals required). One keyword is never enough. Output: best category, score, matched signals (used for the "Because" line in the UI).
3. **Sensitive detector** runs locally on the text: CNIC pattern (13 digits with or without dashes), IBAN, long account numbers, "passport", "national identity". A hit sets `sensitive=true`.
4. **Confidence bands** (from blueprint): `>=0.90` confident, `0.70 to 0.89` worth a look, `<0.70` Needs Review. These control recommendation only.
5. **CloudGate.allows(...)** returns true only if all hold:
   - cloud is enabled in settings,
   - the file is not `sensitive`,
   - the locally guessed category is not in the user's local-only list (default: bank statements, identity documents, tax documents, health),
   - the local score is below the high threshold,
   - extraction succeeded and text is non-empty.
6. **Excerpt builder**: first N characters (default 2,000), redacting long digit runs before sending.
7. **Groq call**: structured JSON output, `temperature` low, timeout 20 s, retry with exponential backoff on 429 and 5xx (max 3), API key from `keyring`, never logged.
8. **Validation** (`ResponseValidator`): Pydantic schema, category and subcategory must exist in `categories.py`, confidence clamped to 0..1, filename sanitised, no path separators. On failure: fall back to the rule result and mark Needs Review.
9. **Persist** classification and, if a cloud call happened, a `cloud_audit` row.

The AI never supplies a destination path. `organizer.py` builds paths from `(category, subcategory)` only.

---

## 9. Safety layer and execution

### Path rules (`PathValidator`, `filename.py`)
- Destination must resolve inside `<root>/ClutterAI_Organized/`.
- Reject `..`, absolute paths in suggested names, symlinks and junctions in source or destination chain.
- Reject protected roots: `C:\Windows`, `C:\Program Files*`, `C:\ProgramData`, the user profile root itself, `AppData`, and the ClutterAI data directory.
- Windows filename rules: strip `<>:"/\|?*` and control chars, no trailing dot or space, block reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`), max 255 per component, handle long paths (over 260) with the `\\?\` prefix.
- Conflicts compared case-insensitively. `ConflictResolver` produces `name (2).ext`, `name (3).ext`. Computed at plan time and re-checked at execution time.

### Execution algorithm (`OperationExecutor`)
1. Check plan status is `approved`. Create `operations` row (`executing`).
2. Pre-create all `operation_items` rows with `status=pending`, source and destination recorded. Commit.
3. For each item:
   1. Revalidate: source exists, size and mtime match the scan (or hash if present), destination still free.
   2. Mark item `in_progress`, commit.
   3. `fs_ops.move(src, dst)`: `os.replace` on the same volume; for cross-volume, copy, verify SHA-256, then remove source only after verification.
   4. Verify: destination exists, size equals, hash equals (when hash recorded).
   5. Mark item `done` (or `failed` with the error), commit.
4. On `PermissionError` or a locked file: mark `failed`, continue with the next item.
5. Finish: plan becomes `completed` if all done, else `partially_completed`; `failed` if none moved.

### Crash recovery (`recovery.py`, runs at startup)
For every operation in `executing`, inspect items stuck in `in_progress` or `pending` and look at the real disk:
- source present, destination absent → item reset to `pending` (not moved).
- source absent, destination present → item marked `done` after size/hash check.
- both present → mark `failed` with "needs review"; nothing deleted.
- neither present → `failed` with "file missing".
Then show the "ClutterAI closed while moving files" prompt with Resume / Undo / Leave as is.

### Undo (`UndoManager`)
- Process items in reverse order of `executed_at`.
- Require destination file still exists (and hash matches if recorded). If the user edited it, still restore but record the note.
- Recreate original parent folder if missing.
- If the original path is now occupied, restore beside it as `name (restored).ext`.
- Remove only empty folders that ClutterAI created.
- Record `reversal_status` per item. Partial undo is supported (selected files).

---

## 10. Settings, config and secrets

| Item | Where |
|---|---|
| App settings (theme, compact rows, cloud on/off, per-category cloud rules, thresholds) | `%LOCALAPPDATA%\ClutterAI\settings.json`, validated by a Pydantic model |
| Database | `%LOCALAPPDATA%\ClutterAI\clutterai.db` |
| Logs | `%LOCALAPPDATA%\ClutterAI\logs\` (rotating, 7 days, loguru) |
| Groq API key | Windows Credential Manager via `keyring`. Never in `.env` in production |
| Tesseract path | Setting with auto-detect at common install paths; status shown in Settings |

`.env` via `python-dotenv` is for development only and is gitignored.

Config constants live in `config.py`: supported extensions, confidence thresholds, excerpt size, concurrency caps, ignored patterns (`~$*`, `*.tmp`, `Thumbs.db`, `desktop.ini`, hidden/system files).

---

## 11. Error handling and logging

- Per-file failures never stop a job. They are stored (`extraction_status`, `error_message`) and surfaced in the UI.
- Services raise typed exceptions (`ScanError`, `ExtractionError`, `CloudUnavailable`, `PlanStateError`, `SafetyViolation`). The job layer converts them into user-readable `failed` signals using the copy in Design.md section 7.
- A global `sys.excepthook` logs the traceback and shows a neutral dialog; it must not hide a pending operation state.
- Log levels: INFO for stage transitions, DEBUG for per-file steps. Never log file contents, API keys or full excerpts. File paths are logged at DEBUG only.

---

## 12. Testing

| Layer | What | Tooling |
|---|---|---|
| Unit | rule engine, sensitive detector, filename sanitiser, conflict resolver, path validator, response validator | pytest |
| Integration | scan to plan on `tests/data`, execution with temp dirs, crash simulation (kill between journal and move), undo with conflicts | pytest + `tmp_path` |
| Safety property tests | for random plans: no destination outside root, no overwrite, source count equals destination count | hypothesis (optional) |
| UI | stage enable/disable, Seal hold and release, review keyboard flow | pytest-qt |
| Cloud | Groq client against a fake HTTP server: malformed JSON, 429, timeout, invalid category | httpx mock |
| Manual | 1,000 and 10,000 file folders, clean Windows VM without Python | checklist from blueprint |

Acceptance list is the blueprint's MVP acceptance criteria. Execution and undo modules need the highest coverage.

---

## 13. Build order and milestones

Matches the blueprint: prove safe organisation first, AI last.

| Milestone | Deliverable | Main files |
|---|---|---|
| M1 | App launches with themed frameless shell | `main.py`, `config.py`, `ui/theme.py`, `fonts.py`, `main_window.py`, `stage_bar.py`, `mode_strip.py` |
| M2 | Folder scan, results table, saved to SQLite | `core/scanner.py`, `metadata.py`, `db/*`, `services/scan_service.py`, `ui/dashboard.py`, `scan_results.py`, `jobs/*` |
| M3 | Extraction (PDF, DOCX, XLSX, PPTX, text, images, OCR) | `extractors/*`, `ocr/ocr_engine.py`, `services/extraction_service.py` |
| M3b | Local classification + review screen | `core/rule_engine.py`, `classifier.py`, `ui/classification_review.py` |
| M4 | Plan and Drift view | `core/organizer.py`, `services/plan_service.py`, `ui/organization_preview.py` |
| M5 | Safe execution, Seal, journal | `safety/*`, `services/execution_service.py`, `ui/widgets/seal.py`, `execution_progress.py` |
| M6 | Undo, history, recovery | `undo_manager.py`, `recovery.py`, `ui/activity_history.py` |
| M7 | Groq integration and consent | `ai/*`, `ui/settings.py` |
| M8 | Tests, packaging, installer | PyInstaller spec, Inno Setup script |

Note: Groq moves to M7 (last), as the blueprint recommends. The blueprint's milestone M4 (AI) is renumbered for that reason.

Sprint 1 (M1 + M2) file checklist:
`main.py`, `config.py`, `context.py`, `db/engine.py`, `db/models.py`, `domain/models.py`, `core/scanner.py`, `core/metadata.py`, `jobs/job_runner.py`, `services/scan_service.py`, `ui/theme.py`, `ui/fonts.py`, `ui/main_window.py`, `ui/stage_bar.py`, `ui/mode_strip.py`, `ui/dashboard.py`, `ui/scan_results.py`, first Alembic migration, scanner unit tests.

---

## 14. Changes and additions compared with the Blueprint

| Topic | Blueprint | This architecture | Why |
|---|---|---|---|
| Journal | operation_items stored | Pre-written before each move, plus crash reconciliation | Crash safety without guessing |
| Secrets | "Don't bundle API secrets" | `keyring` for the Groq key | Concrete mechanism |
| Sensitive files | Excluded by category | Local `sensitive_detector` plus category rules, redaction, `cloud_audit` | Category guess can be wrong; text patterns catch CNIC, IBAN |
| Concurrency | Signals and slots | Explicit `JobRunner`, `CancelToken`, per-thread sessions, caps | Needed for 1,000+ files without UI freeze |
| Sidebar | `sidebar.py` | `stage_bar.py` | Matches Design.md |
| Milestones | AI at M4 | AI at M7 | Matches the blueprint's own build-order advice |
| Hashing | Optional | Hash only at plan or execution time, or for duplicate detection (v1.1) | Avoid hashing everything on scan |

---

## 15. Open risks and decisions

1. **PDF stack (decided):** Use `pypdf` for text extraction plus `pypdfium2` for page rendering to OCR. PyMuPDF is **not** used because of its AGPL licence.
2. **PySide6 licence.** LGPL: fine for dynamic linking in PyInstaller builds, keep the licence notice in About.
3. **Tesseract bundling.** Installer must ship or download Tesseract plus `eng.traineddata`; Urdu (`urd`) is a v1.1+ add-on.
4. **Blueprint pages 12 and 25** were images and could not be read (likely the DB relationship and file lifecycle diagrams). This document was derived from the surrounding text. Confirm nothing in those two diagrams differs.
5. **Cross-volume moves.** v1.0 organises inside the selected folder, so moves are same-volume. Cross-volume copy-verify-remove is implemented but should be tested early (mapped drives, USB).
6. **Lockfile.** Resolve and pin versions after the first clean install of PySide6 + Python 3.12 on the target Windows build.