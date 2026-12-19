"""Integration tests for SQLite persistence, Alembic migrations, and DB roundtrip."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.scanner import FolderScanner, ScanStats
from app.db import repositories
from app.db.engine import build_engine, build_session_factory
from app.db.models import Base


def test_sqlite_pragmas_and_alembic_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "clutterai_test.db"
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")

    engine = build_engine(db_path)
    with engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()
        foreign_keys = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
        assert str(journal_mode).lower() == "wal"
        assert int(foreign_keys) == 1

    scan_dir = tmp_path / "sample_folder"
    scan_dir.mkdir()
    (scan_dir / "invoice.pdf").write_bytes(b"%PDF-1.4")
    (scan_dir / "notes.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (scan_dir / "ignore.tmp").write_text("temp", encoding="utf-8")

    stats = ScanStats()
    scanned = FolderScanner().scan(scan_dir, stats=stats)
    assert len(scanned) == 2
    assert stats.skipped_count == 1

    session_factory = build_session_factory(engine)
    with session_factory() as db:
        scan_session = repositories.create_scan_session(db, str(scan_dir.resolve()))
        repositories.add_scanned_files(db, scan_session.id, scanned)
        repositories.finish_scan_session(
            db,
            scan_session.id,
            status="completed",
            total_files=stats.discovered_count,
            processed_files=stats.discovered_count,
            skipped_files=stats.skipped_count,
        )
        db.commit()
        session_id = scan_session.id

    with session_factory() as db:
        loaded_files = repositories.list_files_for_session(db, session_id)
        assert len(loaded_files) == 2
        assert {f.filename for f in loaded_files} == {"invoice.pdf", "notes.csv"}
        assert all(f.extraction_status == "discovered" for f in loaded_files)

        summary = repositories.get_scan_session(db, session_id)
        assert summary is not None
        assert summary.total_files == 2
        assert summary.skipped_files == 1
        assert summary.status == "completed"

        recent = repositories.list_recent_scan_sessions(db, limit=5)
        assert len(recent) == 1
        assert recent[0].id == session_id


def test_metadata_create_all_empty_session_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "direct.db"
    engine = build_engine(db_path)
    Base.metadata.create_all(engine)

    session_factory = build_session_factory(engine)
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with session_factory() as db:
        scan_session = repositories.create_scan_session(db, str(empty_dir.resolve()))
        repositories.finish_scan_session(
            db,
            scan_session.id,
            status="completed",
            total_files=0,
            processed_files=0,
            skipped_files=0,
        )
        db.commit()
        assert repositories.list_files_for_session(db, scan_session.id) == []
