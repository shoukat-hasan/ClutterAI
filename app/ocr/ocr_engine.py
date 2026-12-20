"""Tesseract OCR wrapper with executable discovery, concurrency cap, and safe fallbacks."""

from __future__ import annotations

import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from app.config import MAX_OCR_CONCURRENT, OCR_TIMEOUT_S

if TYPE_CHECKING:
    from PIL import Image

_DEFAULT_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
_OCR_SEMAPHORE = threading.Semaphore(MAX_OCR_CONCURRENT)


@dataclass(frozen=True)
class OcrStatus:
    """Availability and version metadata for the local Tesseract binary."""

    found: bool
    path: str | None
    version: str | None = None
    languages: tuple[str, ...] = ()


@dataclass(frozen=True)
class OcrOutput:
    """Structured result from running OCR on a single image."""

    text: str
    success: bool
    error_code: str | None = None
    warning: str | None = None


class OcrEngine:
    """Local OCR adapter backed by Tesseract (never crashes when Tesseract is absent)."""

    def __init__(
        self,
        tesseract_path: str | None = None,
        path_provider: Callable[[], str | None] | None = None,
    ) -> None:
        self._explicit_path = tesseract_path
        self._path_provider = path_provider

    def _get_configured_path(self) -> str | None:
        if self._path_provider is not None:
            return self._path_provider()
        return self._explicit_path

    def resolve_executable(self) -> Path | None:
        """Locate tesseract executable: configured setting -> PATH -> default Windows path."""
        configured = self._get_configured_path()
        if configured:
            candidate = Path(configured)
            if candidate.is_file():
                return candidate

        on_path = shutil.which("tesseract")
        if on_path:
            candidate = Path(on_path)
            if candidate.is_file():
                return candidate

        if _DEFAULT_WINDOWS_TESSERACT.is_file():
            return _DEFAULT_WINDOWS_TESSERACT
        return None

    def status(self) -> OcrStatus:
        """Inspect Tesseract availability, version, and installed languages."""
        exe = self.resolve_executable()
        if exe is None:
            return OcrStatus(found=False, path=None)

        version: str | None = None
        languages: tuple[str, ...] = ()
        try:
            ver_proc = subprocess.run(
                [str(exe), "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            first_line = (ver_proc.stdout or ver_proc.stderr or "").strip().splitlines()
            if first_line:
                parts = first_line[0].split()
                version = parts[1] if len(parts) >= 2 else first_line[0]
        except (OSError, subprocess.SubprocessError):
            return OcrStatus(found=False, path=str(exe))

        try:
            lang_proc = subprocess.run(
                [str(exe), "--list-langs"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            lines = [line.strip() for line in (lang_proc.stdout or "").splitlines() if line.strip()]
            # First line is typically "List of available languages in ... (N):"
            langs = [line for line in lines if not line.lower().startswith("list of available")]
            languages = tuple(langs)
        except (OSError, subprocess.SubprocessError):
            languages = ()

        return OcrStatus(
            found=True,
            path=str(exe),
            version=version,
            languages=languages,
        )

    def is_available(self) -> bool:
        """Return True if a working Tesseract executable is located."""
        return self.resolve_executable() is not None

    def ocr_image_result(self, image: Image.Image, lang: str = "eng") -> OcrOutput:
        """Run OCR on a PIL Image under the global concurrency semaphore."""
        exe = self.resolve_executable()
        if exe is None:
            return OcrOutput(
                text="",
                success=False,
                error_code="ocr_unavailable",
                warning="Tesseract OCR is not installed.",
            )

        with _OCR_SEMAPHORE:
            import pytesseract

            try:
                pytesseract.pytesseract.tesseract_cmd = str(exe)
                text = pytesseract.image_to_string(image, lang=lang, timeout=OCR_TIMEOUT_S)
                return OcrOutput(text=text or "", success=True)
            except RuntimeError:
                return OcrOutput(
                    text="",
                    success=False,
                    error_code="io_error",
                    warning="OCR timed out while reading document.",
                )
            except (pytesseract.TesseractNotFoundError, FileNotFoundError):
                return OcrOutput(
                    text="",
                    success=False,
                    error_code="ocr_unavailable",
                    warning="Tesseract OCR is not installed.",
                )
            except Exception as exc:
                return OcrOutput(
                    text="",
                    success=False,
                    error_code="io_error",
                    warning=f"OCR failed: {exc}",
                )

    def ocr_image(self, image: Image.Image, lang: str = "eng") -> str:
        """Convenience wrapper returning extracted text or empty string if unavailable."""
        return self.ocr_image_result(image, lang=lang).text
