# ClutterAI Privacy Policy (v1.0)

Everything in ClutterAI v1.0 stays on this PC.

## No cloud uploads

- Cloud/Groq checking is **planned, off, and not available in this version**.
- ClutterAI v1.0 makes **zero** network requests during normal operation.
- All scanning, text extraction, optional OCR, classification, planning, file moves, and Undo run strictly offline on your computer.

## What is stored locally

ClutterAI stores its own state inside:

```text
%LOCALAPPDATA%\ClutterAI\
```

This folder contains:
- **`clutterai.db`** (SQLite database):
  - File names, paths, extensions, sizes, modified timestamps, and optional SHA-256 hashes (computed at execution time for local files up to 100 MB).
  - Categories, subcategories, document types, confidence scores, and **matched keywords / short reasons** (for example, `"consumer number"`).
  - Operation journal records (source path, destination path, status, error messages, timestamps, and folders created by ClutterAI).
  - **Never stores full document text.** Extracted text exists only in memory while a file is being analyzed and is discarded afterward.
- **`settings.json`**: theme preference, row density, and optional Tesseract path.
- **`logs\clutterai.log`**: rotating logs (kept for 7 days) containing stage transitions and error messages — **no document text** and no API keys.

## How to delete your ClutterAI data

- **When uninstalling:** The uninstaller asks *"Also remove history and settings?"*. Choose **Yes** to delete `%LOCALAPPDATA%\ClutterAI\`, or **No** (the default) to keep your history and settings.
- **Manually:** Close ClutterAI, then delete `%LOCALAPPDATA%\ClutterAI\` in File Explorer. Deleting that folder does **not** touch any of your organized documents.
