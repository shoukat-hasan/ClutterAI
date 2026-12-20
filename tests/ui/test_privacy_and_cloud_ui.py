"""UI tests for Settings Privacy & cloud consent, masked API key, audit dialog, ModeStrip, and Review."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import keyring
import keyring.backend
import pytest
from alembic import command
from alembic.config import Config
from PySide6.QtWidgets import QLineEdit

from app.context import build_app_context
from app.db import repositories
from app.services.classification_service import ReviewItemDTO
from app.ui.classification_review import ClassificationReviewScreen
from app.ui.mode_strip import ModeStrip
from app.ui.settings import SettingsScreen, _CloudAuditDialog


class _MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 10

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._data.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._data[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self._data.pop((service, username), None)


def _upgrade_db(db_path: Path) -> None:
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")


def test_settings_consent_toggles_masked_key_and_audit_table(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _MemoryKeyring()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    keyring.set_keyring(backend)

    db_path = tmp_path / "ui_cloud.db"
    settings_path = tmp_path / "settings.json"
    _upgrade_db(db_path)
    ctx = build_app_context(db_path=db_path, settings_path=settings_path)

    # Seed one cloud_audit row
    with ctx.session_factory() as db:
        s = repositories.create_scan_session(db, str(tmp_path))
        from app.domain.models import ScannedFile

        repositories.add_scanned_files(
            db,
            s.id,
            [
                ScannedFile(
                    path=str(tmp_path / "memo.txt"),
                    filename="memo.txt",
                    extension=".txt",
                    size_bytes=55,
                    modified_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
                    mime_type="text/plain",
                )
            ],
        )
        db.flush()
        fid = repositories.list_files_for_session(db, s.id)[0].id
        repositories.insert_cloud_audit(
            db,
            file_id=fid,
            model="openai/gpt-oss-120b",
            excerpt_chars=342,
            excerpt_hash="a" * 64,
            category_hint="Other/General",
        )
        db.commit()

    screen = SettingsScreen(ctx.settings_service)
    qtbot.addWidget(screen)
    screen.show()

    # Default off
    assert not ctx.settings_service.get_settings().cloud_enabled
    assert not screen._cloud_toggle.isChecked()
    assert screen._api_key_edit.echoMode() == QLineEdit.EchoMode.Password

    # Cancel consent -> stays off
    monkeypatch.setattr(screen, "_confirm_cloud_consent", lambda: False)
    screen._cloud_toggle.setChecked(True)
    assert not screen._cloud_toggle.isChecked()
    assert not ctx.settings_service.get_settings().cloud_enabled
    assert ctx.settings_service.get_settings().cloud_consent_at is None

    # Accept consent -> turns on and records consent timestamp
    monkeypatch.setattr(screen, "_confirm_cloud_consent", lambda: True)
    screen._cloud_toggle.setChecked(True)
    assert screen._cloud_toggle.isChecked()
    assert ctx.settings_service.get_settings().cloud_enabled is True
    assert ctx.settings_service.get_settings().cloud_consent_at is not None
    assert screen._cloud_pill.text() == "Cloud: on, sensitive files excluded"

    # Toggle a local-only category
    bank_cb = screen._category_checks["Bank Statements"]
    assert bank_cb.isChecked()
    bank_cb.setChecked(False)
    assert "Bank Statements" not in ctx.settings_service.get_settings().cloud_local_only_categories

    # API key saved to keyring, input cleared immediately
    fake_key = "gsk_FAKE_UI_KEY_001122334455667788"
    screen._api_key_edit.setText(fake_key)
    screen._save_key_btn.click()
    assert screen._api_key_edit.text() == ""
    assert ctx.settings_service.has_groq_api_key() is True
    assert fake_key not in settings_path.read_text(encoding="utf-8")

    # Audit dialog shows filename, time, chars — no document text
    audit_dlg = _CloudAuditDialog(ctx.settings_service, screen)
    qtbot.addWidget(audit_dlg)
    assert audit_dlg._table.rowCount() == 1
    assert audit_dlg._table.item(0, 0).text() == "memo.txt"
    assert audit_dlg._table.item(0, 2).text() == "342"

    # ModeStrip cloud text
    strip = ModeStrip()
    qtbot.addWidget(strip)
    strip.set_state("read_only", cloud_enabled=False)
    assert strip._cloud_label.text() == "Cloud: off"
    strip.set_state("read_only", cloud_enabled=True)
    assert strip._cloud_label.text() == "Cloud: on, sensitive files excluded"

    # Review screen shows "Checked with Groq" for source == "ai"
    review = ClassificationReviewScreen(ctx.classification_service, ctx.extraction_service)
    qtbot.addWidget(review)
    review._show_item_details(
        ReviewItemDTO(
            file_id=1,
            filename="memo.txt",
            extension=".txt",
            size_bytes=55,
            modified_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
            original_path=str(tmp_path / "memo.txt"),
            extraction_status="ok",
            extraction_error=None,
            used_ocr=False,
            category="Personal",
            subcategory="Correspondence",
            document_type="Note",
            confidence=0.82,
            confidence_band="worth_a_look",
            source="ai",
            suggested_filename="memo.txt",
            reason="Personal correspondence.",
            sensitive=False,
            is_reviewed=False,
        )
    )
    assert review._source_label.text() == "Checked with Groq"

    screen.close()
    ctx.engine.dispose()
