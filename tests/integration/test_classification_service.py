"""Integration tests for migration 0003, ClassificationService, privacy, and manual overrides."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pypdf
from alembic import command
from alembic.config import Config
from docx import Document
from reportlab.pdfgen import canvas
from sqlalchemy import inspect, select

from app.db import repositories
from app.db.engine import build_engine, build_session_factory
from app.db.models import ClassificationRecord
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner
from app.services.classification_service import ClassificationService
from app.services.extraction_service import ExtractionService
from app.services.scan_service import ScanService
from app.services.settings_service import SettingsService


def _write_pdf(path: Path, text: str) -> None:
    c = canvas.Canvas(str(path))
    c.drawString(72, 720, text)
    c.save()


def _write_docx(path: Path, text: str) -> None:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(path)


def _write_xlsx(path: Path, text: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([text, "Summary"])
    wb.save(path)
    wb.close()


def _setup_services(tmp_path: Path):
    db_path = tmp_path / "cls_test.db"
    settings_path = tmp_path / "settings.json"
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")

    engine = build_engine(db_path)
    session_factory = build_session_factory(engine)
    job_runner = JobRunner()
    settings_service = SettingsService(settings_path)
    scan_service = ScanService(session_factory=session_factory, job_runner=job_runner)
    extraction_service = ExtractionService(
        session_factory=session_factory,
        job_runner=job_runner,
        settings_service=settings_service,
    )
    classification_service = ClassificationService(
        session_factory=session_factory,
        job_runner=job_runner,
        extraction_service=extraction_service,
    )
    return db_path, engine, session_factory, scan_service, classification_service


def test_migration_0003_and_classification_20_fixtures_no_text_in_db(tmp_path: Path) -> None:
    db_path, engine, session_factory, scan_service, cls_service = _setup_services(tmp_path)

    assert "classifications" in inspect(engine).get_table_names()
    cols = {c["name"] for c in inspect(engine).get_columns("classifications")}
    assert {"sensitive", "is_current", "is_reviewed", "category", "confidence"}.issubset(cols)

    docs = tmp_path / "docs_20"
    docs.mkdir()
    secret_phrase = "UNIQUE_DO_NOT_STORE_PHRASE_XYZ987"

    # 10 confident Finance/Work/Health/Travel docs, 5 Worth a look / Needs review, 1 corrupt, 1 encrypted, 3 misc
    for i in range(6):
        _write_pdf(
            docs / f"ke_electricity_{i}.pdf",
            f"K-Electric bill consumer number 40012{i} units consumed 350 meter reading 18200 {secret_phrase}",
        )
    for i in range(4):
        _write_docx(
            docs / f"nda_agreement_{i}.docx",
            f"Non-disclosure agreement hereinafter witnesseth governing law {secret_phrase}",
        )
    for i in range(4):
        _write_xlsx(
            docs / f"quarterly_report_{i}.xlsx",
            f"Executive summary quarterly report {secret_phrase}",
        )
    for i in range(4):
        (docs / f"misc_note_{i}.txt").write_text(
            f"Unrelated personal diary entry number {i} {secret_phrase}",
            encoding="utf-8",
        )
    (docs / "corrupt_doc.pdf").write_bytes(b"corrupt-non-pdf-bytes-12345")

    plain = tmp_path / "plain_enc.pdf"
    _write_pdf(plain, f"Confidential text {secret_phrase}")
    reader = pypdf.PdfReader(plain)
    writer = pypdf.PdfWriter()
    writer.add_page(reader.pages[0])
    writer.encrypt("pass")
    with open(docs / "locked_doc.pdf", "wb") as fh:
        writer.write(fh)
    plain.unlink()

    scan_payload = scan_service.run_scan_sync(docs)
    assert scan_payload.total_files == 20

    summary = cls_service.run_analysis_sync(scan_payload.session_id)
    assert summary.status == "completed"
    assert summary.total_files == 20
    assert summary.duration_seconds >= 0.0
    assert summary.by_band["confident"] == 10
    assert summary.by_band["failed"] == 2
    assert summary.by_band["needs_review"] >= 6  # 4 misc + 2 failed

    # Privacy check: extracted document text must NOT exist anywhere in the SQLite file
    engine.dispose()
    raw_db_bytes = db_path.read_bytes()
    assert secret_phrase.encode("utf-8") not in raw_db_bytes

    # Manual override must survive re-analysis and maintain unique is_current=1 per file
    items = cls_service.list_items(scan_payload.session_id)
    target_item = next(it for it in items if it.filename == "misc_note_0.txt")
    updated = cls_service.set_category(target_item.file_id, "Travel", "Bookings")
    assert updated.source == "manual"
    assert updated.category == "Travel"
    assert updated.subcategory == "Bookings"
    assert updated.is_reviewed is True

    cls_service.run_analysis_sync(scan_payload.session_id)
    after_items = cls_service.list_items(scan_payload.session_id)
    kept = next(it for it in after_items if it.file_id == target_item.file_id)
    assert kept.source == "manual"
    assert kept.category == "Travel"

    with session_factory() as db:
        all_rows = list(
            db.scalars(
                select(ClassificationRecord).where(
                    ClassificationRecord.file_id == target_item.file_id
                )
            ).all()
        )
        assert sum(1 for r in all_rows if r.is_current) == 1
        assert len(all_rows) == 2


def test_classification_service_cancellation(tmp_path: Path) -> None:
    _, _, _, scan_service, cls_service = _setup_services(tmp_path)
    docs = tmp_path / "cancel_docs"
    docs.mkdir()
    for i in range(12):
        (docs / f"note_{i}.txt").write_text(f"Random text {i}", encoding="utf-8")

    scan_payload = scan_service.run_scan_sync(docs)
    token = CancelToken()

    def _cancel_after_one(done: int, _total: int, _name: str) -> None:
        if done >= 1:
            token.cancel()

    summary = cls_service.run_analysis_sync(
        scan_payload.session_id,
        cancel_token=token,
        progress_cb=_cancel_after_one,
    )
    assert summary.status == "cancelled"
