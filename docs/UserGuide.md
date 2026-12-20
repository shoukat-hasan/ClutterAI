# ClutterAI User Guide

ClutterAI organizes messy folders of documents on your Windows PC. It inspects your files first, lets you review every decision, and moves files only after you hold the **Seal** to approve.

Optional Groq checking for uncertain documents is **off by default** and strictly opt-in via **Settings → Privacy and cloud**. With cloud off, everything happens 100% offline on this PC.

---

## Step-by-step workflow

### 1. Choose a folder
On the home screen, drag and drop a specific folder (such as `Downloads` or `Documents\Taxes`) or click **Browse…**. ClutterAI will refuse whole drives (like `C:\`) and system folders (like `C:\Windows` or `AppData`).

### 2. Scan and read documents
ClutterAI scans supported files (`.pdf`, `.docx`, `.xlsx`, `.pptx`, `.txt`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.tiff`, `.bmp`, `.webp`) without changing anything. If a folder also contains unsupported files (such as legacy `.xls`), an inline note under the folder path shows the skipped count and top extensions (e.g., `"2 unsupported files skipped (.xls 2)"`). Next, it reads document text locally in memory and classifies each file using its local rule engine (and optional Groq checking if you opted in for uncertain non-sensitive files).

### 3. Review classifications
On the **Review** screen you can filter by confidence band (`All`, `Confident`, `Worth a look`, `Needs review`, `Couldn't read`), accept items individually or in bulk (**Accept all confident**), or change any file's category and subcategory manually. The source label shows **"Matched on this PC"**, **"Checked with Groq"**, or **"Set by you"**. Sensitive documents (CNIC, IBAN, account numbers, passport patterns) are marked **Stays on PC**.

### 4. Inspect the organization plan
Click to build a plan and open **Plan**. The before/after view shows where every file would go inside `<your-folder>\ClutterAI_Organized\`.
- **Name collisions** are automatically resolved with numeric suffixes (`invoice (2).pdf`) so nothing is ever overwritten.
- **What happens to "Needs Review" files?** In v1.0, files categorized as `Needs Review` are shown in the plan preview under `ClutterAI_Organized\Needs_Review\` and assigned action `needs_review`. When you execute the plan, **`OperationExecutor` moves only items with action `move`**. `Needs Review` files are **not moved** — they remain in their original location and are counted as **Left for review**.

### 5. Hold the Seal to apply
When you are happy with the plan, press and hold the circular **Seal** (`Hold to apply`) for 1.2 seconds (or hold `Space`). Releasing early cancels safely and changes nothing. Pressing `Enter` opens a plain confirmation dialog as an accessible fallback.

While moving files:
- Each move is recorded in the local SQLite journal before and after it runs.
- You can click **Stop** at any time; ClutterAI finishes the current file, journals it, and leaves the remaining files untouched.
- If you try to close the window mid-run, ClutterAI asks before stopping cleanly.

### 6. Undo a plan or selected files
After a run finishes, you can click **Undo all** from the completion view, **Undo** in the bottom mode strip, or open **History** to undo an entire run or only selected files:
- Files return in reverse order of execution.
- If a file was edited after moving, ClutterAI still restores it and records the note `"File was edited after it was moved"`.
- If the original folder was deleted, ClutterAI recreates it.
- If another file now occupies the original path, ClutterAI never overwrites it — it restores beside it as `name (restored).ext` (`(restored 2)`, etc.).
- Folders created by ClutterAI are removed only if they are completely empty.

### 7. History
The **History** screen shows a timeline of past operations, a fast summary of each run (no freezing on large runs), and an optional **Verify hashes** button that checks SHA-256 integrity in the background.

### 8. Crash recovery
If ClutterAI closes unexpectedly while moving or restoring files, it runs a read-only disk reconciliation on the next launch before opening the main window. When interrupted work is found, it shows a dialog with three choices:
- **Resume** — continue only the remaining pending files.
- **Undo what moved** — restore files that already moved.
- **Leave as is** — keep everything as currently reconciled on disk and in History.

---

## Folder structure (`ClutterAI_Organized`)

Generated directly from `CATEGORY_TREE` (`tools/render_category_tree.py`):

```text
ClutterAI_Organized/
├── Finance/
│   ├── Bank_Statements/
│   ├── Bills/
│   ├── Invoices/
│   ├── Tax_Documents/
│   └── Receipts/
├── Education/
│   ├── Notes/
│   ├── Assignments/
│   ├── Transcripts/
│   └── Certificates/
├── Personal/
│   ├── Identity_Documents/
│   ├── CV/
│   ├── Family/
│   ├── Correspondence/
│   └── Records/
├── Work/
│   ├── Reports/
│   ├── Presentations/
│   ├── Contracts/
│   └── Meeting_Notes/
├── Legal/
│   ├── Agreements/
│   ├── Notices/
│   ├── Policies/
│   └── Court_Documents/
├── Health/
│   ├── Prescriptions/
│   ├── Lab_Reports/
│   ├── Insurance/
│   └── Records/
├── Travel/
│   ├── Tickets/
│   ├── Bookings/
│   ├── Visas/
│   └── Itineraries/
├── Business/
│   ├── Proposals/
│   ├── Client_Docs/
│   ├── Purchase_Documents/
│   └── Accounts/
├── Other/
│   └── General/
└── Needs_Review/  (preview only in v1.0; files stay untouched)
```

---

## Optional OCR setup (Tesseract)

Tesseract OCR is **not bundled** in ClutterAI v1.0.
- Normal PDFs, Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), `.txt`, and `.csv` files work completely **without** Tesseract.
- Only **scanned PDFs** and **photos/images of documents** require Tesseract to read their text.
- To install it, open **Settings → Advanced → How to install**, which opens the [UB Mannheim Tesseract wiki](https://github.com/UB-Mannheim/tesseract/wiki). After installing, return to **Settings → Advanced** and click **Auto-detect** (or **Browse…** to select `tesseract.exe`).

---

## Troubleshooting

- **Password-protected PDFs:** ClutterAI cannot decrypt locked PDFs. They are marked as unreadable/needs review and are never modified.
- **OneDrive online-only files:** Cloud-only placeholder files are never downloaded, opened, or hashed during scanning, planning, or execution. They are routed to `Needs Review` and left untouched.
- **Locked files (open in another app):** If a file is open in Word, Excel, or a PDF viewer when applying a plan, that single file is marked **Failed** with a plain-language message and left untouched while the remaining files continue. Close the other app and run again.
- **Files changed after scan:** Before moving each file, ClutterAI checks its size and modified time against the scan snapshot. If it changed, that file is skipped with `"This file changed since the scan. Review it before it moves."`.
- **Software-project folders are skipped:** ClutterAI never descends into `.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `site-packages`, `.tox`, `.idea`, `.vscode`, `.next`, `.gradle`, `$RECYCLE.BIN`, `System Volume Information`, or `AppData`. It also skips the entire subtree of any folder containing `package.json`, `pyproject.toml`, `requirements.txt`, `setup.py`, `pom.xml`, `build.gradle`, `pubspec.yaml`, `Cargo.toml`, `go.mod`, `composer.json`, `*.sln`, `*.csproj`, or `.git`.
- **Whole drives and system folders are refused:** Selecting a drive root (e.g., `C:\`), your user profile folder itself, `C:\Windows`, `Program Files`, `ProgramData`, `AppData`, or ClutterAI's own data directory is rejected with a safety message.
