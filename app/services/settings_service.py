"""Application settings management service (theme + Tesseract OCR configuration)."""

from __future__ import annotations

from pathlib import Path

from app.config import AppSettings, load_settings, save_settings
from app.ocr.ocr_engine import OcrEngine, OcrStatus


class SettingsService:
    """Loads and persists AppSettings JSON and validates OCR path configuration."""

    def __init__(self, settings_path: Path | None = None) -> None:
        self._settings_path = settings_path
        self._settings = load_settings(settings_path)

    def get_settings(self) -> AppSettings:
        """Return current in-memory AppSettings."""
        return self._settings

    def set_theme(self, theme: str) -> AppSettings:
        """Update theme preference (`system`, `daylight`, `night_desk`) and persist."""
        if theme not in {"system", "daylight", "night_desk"}:
            raise ValueError(f"Unsupported theme mode: {theme}")
        self._settings.theme = theme
        save_settings(self._settings, self._settings_path)
        return self._settings

    def get_ocr_status(self) -> OcrStatus:
        """Inspect Tesseract availability using configured path or auto-detection."""
        return OcrEngine(tesseract_path=self._settings.tesseract_path).status()

    def set_tesseract_path(self, tesseract_path: str | None) -> OcrStatus:
        """Validate and persist a custom tesseract.exe path (or None for auto-detect)."""
        cleaned = (tesseract_path or "").strip() or None
        if cleaned is not None:
            candidate = Path(cleaned)
            if not candidate.exists() or not candidate.is_file():
                raise ValueError("Selected file does not exist.")
            if candidate.suffix.lower() != ".exe" and candidate.name.lower() != "tesseract":
                raise ValueError("Please select the tesseract.exe executable.")
            status = OcrEngine(tesseract_path=str(candidate)).status()
            if not status.found or status.path != str(candidate):
                raise ValueError("Selected file did not respond as Tesseract OCR.")
            self._settings.tesseract_path = str(candidate)
            save_settings(self._settings, self._settings_path)
            return status

        self._settings.tesseract_path = None
        save_settings(self._settings, self._settings_path)
        return self.get_ocr_status()
