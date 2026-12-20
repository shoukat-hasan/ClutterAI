# ClutterAI Privacy Policy (v1.0)

ClutterAI is local-first. Everything stays on this PC unless you explicitly opt in to Groq checking in **Settings → Privacy and cloud**.

## Optional Groq cloud checking (OFF by default)

- Disabled by default; turning on **"Check uncertain documents with Groq"** opens a plain-language consent dialog and records your consent timestamp (`cloud_consent_at`).
- When enabled, a request is sent **only** when all preconditions hold:
  1. Cloud is enabled and consent is recorded.
  2. Local rule engine confidence is below `0.90` (uncertain documents only).
  3. The file is **not** a OneDrive online-only placeholder.
  4. Text extraction succeeded and returned non-empty text.
  5. The local sensitive detector found **no** sensitive patterns (CNIC, IBAN, account numbers, passport keywords).
  6. The locally guessed category/subcategory is **not** in the local-only list (defaults: `Bank Statements`, `Identity Documents`, `Tax Documents`, `Medical Reports`, `Prescriptions`, `Lab Reports`).
- **What is sent:** Never the file itself — only the first **2,000 characters** with emails masked as `[email]` and CNIC, IBAN, phone numbers, and 6+ digit runs masked as `[number]`.
- **API key storage:** Stored exclusively in **Windows Credential Manager** via `keyring` (`service="ClutterAI"`, `username="groq_api_key"`). It is never written to `.env`, `settings.json`, the SQLite database, the `-wal` file, or logs.
- **Offline safety:** If Groq cannot be reached or returns an error, ClutterAI keeps the local result and continues offline (`"Can't reach Groq. Continuing on this PC only."`).
- **Audit visibility:** Open **Settings → Privacy and cloud → View what was sent** to inspect every recorded call (`cloud_audit`: file name, timestamp, and masked excerpt character count — never document text).
- With cloud off (default), ClutterAI makes **zero** network requests.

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
  - **`cloud_audit` table:** Records `file_id`, `sent_at`, `model`, `excerpt_chars`, `excerpt_hash` (SHA-256), and `category_hint` for optional Groq calls — **never** the excerpt or response text.
  - **Never stores full document text.** Extracted text exists only in memory while a file is being analyzed and is discarded afterward.
- **`settings.json`**: theme preference, row density, optional Tesseract path, and cloud opt-in flags/model/local-only categories (**never** the API key).
- **`logs\clutterai.log`**: rotating logs (kept for 7 days) containing stage transitions, HTTP status codes, and durations — **no document text**, no excerpts, no responses, and no API keys.

## How to delete your ClutterAI data

- **When uninstalling:** The uninstaller asks *"Also remove history and settings?"*. Choose **Yes** to delete `%LOCALAPPDATA%\ClutterAI\`, or **No** (the default) to keep your history and settings.
- **Manually:** Close ClutterAI, then delete `%LOCALAPPDATA%\ClutterAI\` in File Explorer. Deleting that folder does **not** touch any of your organized documents.
