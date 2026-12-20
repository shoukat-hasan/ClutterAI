"""Application settings management service (theme, Tesseract OCR, privacy/cloud, keyring)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from sqlalchemy.orm import Session, sessionmaker

from app.ai import groq_client
from app.ai.cloud_gate import CloudPolicy
from app.config import AppSettings, load_settings, save_settings
from app.db import repositories
from app.ocr.ocr_engine import OcrEngine, OcrStatus


@dataclass(frozen=True)
class CloudAuditEntryDTO:
    """Read-only row DTO for Settings > Privacy and cloud > View what was sent."""

    id: int
    filename: str
    sent_at: datetime
    excerpt_chars: int
    model: str
    category_hint: str


class SettingsService:
    """Loads and persists AppSettings JSON, keyring API key, OCR config, and audit queries."""

    def __init__(
        self,
        settings_path: Path | None = None,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self._settings_path = settings_path
        self._session_factory = session_factory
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

    def build_cloud_policy(self) -> CloudPolicy:
        """Return an immutable CloudPolicy snapshot derived from current AppSettings."""
        return CloudPolicy(
            cloud_enabled=bool(self._settings.cloud_enabled),
            consent_at=self._settings.cloud_consent_at,
            local_only_categories=frozenset(self._settings.cloud_local_only_categories),
            high_threshold=self._settings.confidence_high_threshold,
            excerpt_chars=self._settings.excerpt_chars,
        )

    def set_cloud_enabled(self, enabled: bool, *, record_consent: bool = False) -> AppSettings:
        """Enable/disable Groq checking; enabling requires recording a consent timestamp."""
        if enabled:
            if record_consent or not self._settings.cloud_consent_at:
                self._settings.cloud_consent_at = datetime.now(timezone.utc).isoformat()
            self._settings.cloud_enabled = True
        else:
            self._settings.cloud_enabled = False
        save_settings(self._settings, self._settings_path)
        return self._settings

    def set_cloud_local_only_categories(self, categories: Iterable[str]) -> AppSettings:
        """Persist the list of category/subcategory labels that must always stay local."""
        self._settings.cloud_local_only_categories = sorted(
            {c.strip() for c in categories if c and c.strip()}
        )
        save_settings(self._settings, self._settings_path)
        return self._settings

    def set_groq_model(self, model: str) -> AppSettings:
        """Persist the Groq model identifier."""
        cleaned = (model or "").strip()
        if not cleaned:
            raise ValueError("Model id cannot be empty.")
        self._settings.groq_model = cleaned
        save_settings(self._settings, self._settings_path)
        return self._settings

    def save_groq_api_key(self, api_key: str) -> None:
        """Save the Groq API key strictly to Windows Credential Manager via keyring."""
        groq_client.set_api_key(api_key)

    def clear_groq_api_key(self) -> None:
        """Delete the stored Groq API key from keyring."""
        groq_client.delete_api_key()

    def has_groq_api_key(self) -> bool:
        """Return True if a Groq API key is stored in keyring (never returns the key)."""
        return groq_client.has_api_key()

    def test_groq_connection(self, *, client: groq_client.GroqClient | None = None) -> tuple[bool, str]:
        """Run a tiny non-document ping against Groq and return `(ok, readable_message)`."""
        target = client or groq_client.GroqClient(model=self._settings.groq_model)
        return target.test_connection(model=self._settings.groq_model)

    def list_cloud_audit(self, limit: int = 200) -> list[CloudAuditEntryDTO]:
        """Return newest-first cloud_audit entries (filename, timestamp, char count only)."""
        if self._session_factory is None:
            return []
        with self._session_factory() as db:
            rows = repositories.list_cloud_audit_with_filenames(db, limit=limit)
            return [
                CloudAuditEntryDTO(
                    id=audit.id,
                    filename=filename,
                    sent_at=audit.sent_at,
                    excerpt_chars=audit.excerpt_chars,
                    model=audit.model,
                    category_hint=audit.category_hint,
                )
                for audit, filename in rows
            ]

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
