"""Integration tests for migration 0002, ExtractionService, previews, and SettingsService OCR."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pypdf
import pytest
from alembic import command
from alembic.config import Config
from docx import Document
from reportlab.pdfgen import canvas
from sqlalchemy import inspect

from app.db import repositories
from app.db.engine import build_engine, build_session_factory
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner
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
    ws.append([text, "Value"])
    wb.save(path)
    wb.close()


def test_migration_0002_and_extraction_service_20_mixed_fixtures(tmp_path: Path) -> None:
    db_path = tmp_path / "extract_test.db"
    settings_path = tmp_path / "settings.json"
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")

    engine = build_engine(db_path)
    cols = {col["name"] for col in inspect(engine).get_columns("files")}
    assert {"extraction_error", "page_count", "used_ocr", "text_excerpt_hash"}.issubset(cols)

    docs_dir = tmp_path / "mixed_docs"
    docs_dir.mkdir()

    # 18 readable fixtures + 1 corrupt PDF + 1 encrypted PDF = 20 fixtures
    for i in range(6):
        _write_pdf(
            docs_dir / f"bill_{i}.pdf",
            f"Monthly utility statement invoice number 100{i} total payable 5000",
        )
    for i in range(4):
        _write_docx(docs_dir / f"memo_{i}.docx", f"Project status memo number {i}")
    for i in range(4):
        _write_xlsx(docs_dir / f"sheet_{i}.xlsx", f"Budget row {i}")
    for i in range(4):
        (docs_dir / f"note_{i}.txt").write_text(f"Plain text document note {i}", encoding="utf-8")

    (docs_dir / "broken.pdf").write_bytes(b"corrupt-random-bytes-not-a-pdf")

    plain = tmp_path / "plain_tmp.pdf"
    _write_pdf(plain, "Confidential bank statement")
    reader = pypdf.PdfReader(plain)
    writer = pypdf.PdfWriter()
    writer.add_page(reader.pages[0])
    writer.encrypt("secret")
    with open(docs_dir / "locked.pdf", "wb") as fh:
        writer.write(fh)
    plain.unlink()

    session_factory = build_session_factory(engine)
    job_runner = JobRunner()
    settings_service = SettingsService(settings_path)
    scan_service = ScanService(session_factory=session_factory, job_runner=job_runner)
    extraction_service = ExtractionService(
        session_factory=session_factory,
        job_runner=job_runner,
        settings_service=settings_service,
    )

    scan_payload = scan_service.run_scan_sync(docs_dir)
    assert scan_payload.total_files == 20

    summary = extraction_service.run_extraction_sync(scan_payload.session_id)
    assert summary.status == "completed"
    assert summary.total_files == 20
    assert summary.by_status["ok"] == 18
    assert summary.by_status["failed"] == 2
    assert summary.by_error_code["corrupt"] == 1
    assert summary.by_error_code["password_protected"] == 1

    with session_factory() as db:
        rows = repositories.list_files_for_session(db, scan_payload.session_id)
        ok_rows = [r for r in rows if r.extraction_status == "ok"]
        assert len(ok_rows) == 18
        assert all(r.text_excerpt_hash and len(r.text_excerpt_hash) == 64 for r in ok_rows)

    pdf_item = next(f for f in scan_service.list_files(scan_payload.session_id) if f.filename == "bill_0.pdf")
    preview = extraction_service.get_preview(pdf_item.id)
    assert "Monthly utility statement" in preview.text_excerpt
    assert preview.thumbnail_png is not None
    assert preview.thumbnail_png.startswith(b"\x89PNG")


def test_extraction_service_cancellation(tmp_path: Path) -> None:
    db_path = tmp_path / "cancel_test.db"
    settings_path = tmp_path / "settings.json"
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")

    docs_dir = tmp_path / "cancel_docs"
    docs_dir.mkdir()
    for i in range(12):
        (docs_dir / f"doc_{i}.txt").write_text(f"Document content {i}", encoding="utf-8")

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

    scan_payload = scan_service.run_scan_sync(docs_dir)
    token = CancelToken()

    def _cancel_on_first(done: int, _total: int, _name: str) -> None:
        if done >= 1:
            token.cancel()

    summary = extraction_service.run_extraction_sync(
        scan_payload.session_id,
        cancel_token=token,
        progress_cb=_cancel_on_first,
    )
    assert summary.status == "cancelled"


def test_settings_service_validates_tesseract_path(tmp_path: Path) -> None:
    settings_service = SettingsService(tmp_path / "settings.json")
    missing = tmp_path / "missing_tesseract.exe"
    with pytest.raises(ValueError):
        settings_service.set_tesseract_path(str(missing))

    fake_txt = tmp_path / "not_exe.txt"
    fake_txt.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError):
        settings_service.set_tesseract_path(str(fake_txt))

    status = settings_service.set_tesseract_path(None)
    assert status.path is None or isinstance(status.path, str)
