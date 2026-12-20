"""Integration tests for migration 0006_cloud_audit, 20-fixture mocked Groq, and zero key leaks."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
import keyring
import keyring.backend
import pytest
from alembic import command
from alembic.config import Config
from loguru import logger

from app.ai.groq_client import GroqClient, set_api_key
from app.core.classifier import DocumentClassifier
from app.db import repositories
from app.db.engine import build_engine, build_session_factory
from app.jobs.job_runner import JobRunner
from app.services.classification_service import ClassificationService
from app.services.extraction_service import ExtractionService
from app.services.scan_service import ScanService
from app.services.settings_service import SettingsService

FAKE_KEY = "gsk_FAKE_INTEGRATION_KEY_9876543210XYZ"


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


def test_migration_0006_and_20_fixtures_only_uncertain_allowed_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _MemoryKeyring()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    keyring.set_keyring(backend)
    set_api_key(FAKE_KEY)

    log_lines: list[str] = []
    sink_id = logger.add(lambda m: log_lines.append(str(m)), level="DEBUG")

    try:
        db_path = tmp_path / "cloud_test.db"
        settings_path = tmp_path / "settings.json"
        _upgrade_db(db_path)

        engine = build_engine(db_path)
        sf = build_session_factory(engine)
        runner = JobRunner()
        settings_svc = SettingsService(settings_path=settings_path, session_factory=sf)
        settings_svc.set_cloud_enabled(True, record_consent=True)

        # Build 20 fixtures:
        # - 6 clearly confident Finance/Work/Education files (score >= 0.90 -> NOT sent)
        # - 4 sensitive files with CNIC/IBAN/Passport (NOT sent)
        # - 10 uncertain non-sensitive plain notes (SENT to fake Groq)
        docs_dir = tmp_path / "fixtures"
        docs_dir.mkdir()

        for i in range(6):
            (docs_dir / f"ke_bill_{i}.txt").write_text(
                f"K-Electric electricity bill consumer number {1000+i} units consumed 320 meter reading 18200 due date 15",
                encoding="utf-8",
            )
        for i in range(4):
            (docs_dir / f"sensitive_{i}.txt").write_text(
                f"misc note with CNIC 42101-123456{i}-1 and email person{i}@example.com",
                encoding="utf-8",
            )
        for i in range(10):
            (docs_dir / f"uncertain_{i}.txt").write_text(
                f"General reminder note number {i} about team dinner meetup agenda and contact user{i}@example.com ref 99988877{i}",
                encoding="utf-8",
            )

        captured_requests: list[str] = []

        def _fake_groq(req: httpx.Request) -> httpx.Response:
            body = req.content.decode("utf-8")
            captured_requests.append(body)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "category": "Personal",
                                        "subcategory": "Correspondence",
                                        "document_type": "Reminder Note",
                                        "suggested_filename": "reminder_note.txt",
                                        "confidence": 0.84,
                                        "reason": "Casual dinner note.",
                                    }
                                )
                            }
                        }
                    ]
                },
            )

        client = GroqClient(transport=httpx.MockTransport(_fake_groq))
        classifier = DocumentClassifier(groq_client=client)
        scan_svc = ScanService(session_factory=sf, job_runner=runner)
        ext_svc = ExtractionService(session_factory=sf, job_runner=runner, settings_service=settings_svc)
        cls_svc = ClassificationService(
            session_factory=sf,
            job_runner=runner,
            extraction_service=ext_svc,
            classifier=classifier,
            settings_service=settings_svc,
        )

        scan_res = scan_svc.run_scan_sync(docs_dir)
        assert scan_res.total_files == 20

        summary = cls_svc.run_analysis_sync(scan_res.session_id)
        assert summary.status == "completed"
        assert summary.cloud_unreachable is False

        # Exactly the 10 uncertain non-sensitive files should have been sent
        assert len(captured_requests) == 10
        for req_body in captured_requests:
            assert "42101-123456" not in req_body
            assert "@example.com" not in req_body
            assert "99988877" not in req_body
            assert "[email]" in req_body
            assert "[number]" in req_body

        # Check cloud_audit rows store hash and length only (never document text)
        with sf() as db:
            audits = repositories.list_cloud_audit_with_filenames(db)
            assert len(audits) == 10
            for audit, fname in audits:
                assert fname.startswith("uncertain_")
                assert audit.excerpt_chars > 0
                assert len(audit.excerpt_hash) == 64

        items = cls_svc.list_items(scan_res.session_id)
        ai_items = [it for it in items if it.source == "ai"]
        assert len(ai_items) == 10

        # Ensure key never leaked into settings.json, sqlite DB, -wal file, or logs
        settings_text = settings_path.read_text(encoding="utf-8")
        assert FAKE_KEY not in settings_text
        assert "gsk_" not in settings_text

        engine.dispose()
        db_bytes = db_path.read_bytes()
        assert FAKE_KEY.encode("utf-8") not in db_bytes
        wal_path = Path(f"{db_path}-wal")
        if wal_path.exists():
            assert FAKE_KEY.encode("utf-8") not in wal_path.read_bytes()

        with sqlite3.connect(str(db_path)) as conn:
            dump = "\n".join(conn.iterdump())
            assert FAKE_KEY not in dump
            assert "team dinner meetup" not in dump

        joined_logs = "\n".join(log_lines)
        assert FAKE_KEY not in joined_logs
        assert "team dinner meetup" not in joined_logs
    finally:
        logger.remove(sink_id)


def test_offline_groq_never_stops_analysis_and_sets_calm_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _MemoryKeyring()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    keyring.set_keyring(backend)
    set_api_key(FAKE_KEY)

    db_path = tmp_path / "offline.db"
    settings_path = tmp_path / "settings.json"
    _upgrade_db(db_path)
    engine = build_engine(db_path)
    sf = build_session_factory(engine)
    runner = JobRunner()
    settings_svc = SettingsService(settings_path=settings_path, session_factory=sf)
    settings_svc.set_cloud_enabled(True, record_consent=True)

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "random.txt").write_text("just a random uncategorized note", encoding="utf-8")

    def _down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no internet")

    client = GroqClient(
        transport=httpx.MockTransport(_down),
        sleep_fn=lambda _d: None,
        jitter_fn=lambda: 0.0,
    )
    scan_svc = ScanService(session_factory=sf, job_runner=runner)
    ext_svc = ExtractionService(session_factory=sf, job_runner=runner, settings_service=settings_svc)
    cls_svc = ClassificationService(
        session_factory=sf,
        job_runner=runner,
        extraction_service=ext_svc,
        classifier=DocumentClassifier(groq_client=client),
        settings_service=settings_svc,
    )

    scan_res = scan_svc.run_scan_sync(docs_dir)
    summary = cls_svc.run_analysis_sync(scan_res.session_id)
    assert summary.status == "completed"
    assert summary.cloud_unreachable is True
    assert summary.cloud_notice == "Can't reach Groq. Continuing on this PC only."
    engine.dispose()
