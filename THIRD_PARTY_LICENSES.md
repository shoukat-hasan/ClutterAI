# Third-Party Licenses

ClutterAI v1.0 ships the following third-party open-source components and fonts. Versions and license identifiers were read directly from the installed package metadata in the build environment.

## Python libraries & runtimes

| Component | Version | License | Notes |
| --- | --- | --- | --- |
| PySide6-Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Qt runtime DLLs are dynamically linked as separate files inside the `onedir` bundle (LGPL). |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Qt for Python binding library. |
| pypdf | 7.4.2 | BSD-3-Clause | PDF text extraction. |
| pypdfium2 (with bundled PDFium) | 5.15.2 | BSD-3-Clause, Apache-2.0, dependency licenses | PDF page rendering for optional OCR. PyMuPDF (AGPL) is **not** used. |
| python-docx | 1.2.0 | MIT | `.docx` text extraction. |
| openpyxl | 3.1.5 | MIT | `.xlsx` text extraction. |
| python-pptx | 1.0.2 | MIT | `.pptx` text extraction. |
| Pillow | 13.0.0 | MIT-CMU | Image loading and icon generation. |
| SQLAlchemy | 2.1.10 | MIT | SQLite ORM and core engine. |
| alembic | 1.20.1 | MIT | Database schema migrations. |
| pydantic | 2.14.4 | MIT | Settings and data validation. |
| pydantic-settings | 2.16.4 | MIT | Settings helper library. |
| loguru | 0.8.0 | MIT License | Rotating local logging. |
| keyring | 25.7.0 | MIT | Windows Credential Manager integration (prepared for future optional features). |
| httpx | 0.29.0 | BSD-3-Clause | HTTP client library (not called by ClutterAI v1.0). |
| python-dotenv | 1.2.4 | BSD-3-Clause | Development environment variable loader. |
| pytesseract | 0.3.13 | Apache License 2.0 | Wrapper for optional user-installed Tesseract OCR. |

## Bundled fonts (SIL Open Font License 1.1)

Each font's full `OFL.txt` license file is shipped alongside its font files inside `resources/fonts/`:

- **Bricolage Grotesque** — `resources/fonts/bricolage-grotesque/OFL.txt` (SIL OFL 1.1)
- **Hanken Grotesk** — `resources/fonts/hanken-grotesk/OFL.txt` (SIL OFL 1.1)
- **JetBrains Mono** — `resources/fonts/jetbrains-mono/OFL.txt` (SIL OFL 1.1)

## Optional external software (not bundled)

- **Tesseract OCR** (Apache-2.0) — NOT bundled in ClutterAI v1.0. Users who need OCR for scanned PDFs or photos of documents can install it separately from the UB Mannheim distribution linked in **Settings → Advanced**.
