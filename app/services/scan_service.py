"""Read-only folder scanning use-case service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.config import WHOLE_DRIVE_OR_SYSTEM_MESSAGE
from app.core.scanner import FolderScanner, ScanStats
from app.db import repositories
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner, JobSignals
from app.safety.path_validator import PathValidator, SafetyViolation


class ScanError(Exception):
    """Typed service error raised when a folder scan cannot start or complete."""


@dataclass(frozen=True)
class ScannedFileItem:
    """Read-only DTO exposed to UI models for a scanned file row."""

    id: int
    filename: str
    extension: str
    size_bytes: int
    modified_at: datetime
    original_path: str
    mime_type: str | None
    extraction_status: str
    extraction_error: str | None = None
    page_count: int | None = None
    used_ocr: bool = False
    is_cloud_only: bool = False


@dataclass(frozen=True)
class ScanSessionSummary:
    """Read-only DTO summarizing a scan session."""

    id: int
    root_path: str
    status: str
    total_files: int
    processed_files: int
    skipped_files: int
    started_at: datetime
    completed_at: datetime | None
    skipped_projects: int = 0


@dataclass(frozen=True)
class ScanResultPayload:
    """Small signal payload returned by background scan completion."""

    session_id: int
    root_path: str
    total_files: int
    skipped_files: int
    skipped_reasons: dict[str, int]
    status: str
    skipped_projects: int = 0
    total_entries_seen: int = 0
    unsupported_files: int = 0
    top_unsupported_extensions: tuple[tuple[str, int], ...] = ()


class ScanService:
    """Coordinates folder scanning and persisting discovered files to SQLite."""

    _STAGE = "scan"
    _BATCH_SIZE = 100

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        job_runner: JobRunner,
        scanner: FolderScanner | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._job_runner = job_runner
        self._scanner = scanner or FolderScanner()

    def _validate_root(self, root: str | Path) -> Path:
        root_path = Path(root)
        if not root_path.exists():
            raise ScanError(f"Selected folder does not exist: {root_path}")
        if not root_path.is_dir():
            raise ScanError(f"Selected path is not a folder: {root_path}")
        resolved = root_path.resolve()
        try:
            PathValidator(resolved)
        except SafetyViolation as exc:
            raise ScanError(WHOLE_DRIVE_OR_SYSTEM_MESSAGE) from exc
        return resolved

    def run_scan_sync(
        self,
        root: str | Path,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> ScanResultPayload:
        """Execute a scan synchronously using a dedicated SQLAlchemy session."""
        root_path = self._validate_root(root)
        stats = ScanStats()
        batch = []
        session_id = -1

        logger.info("Scan started for folder")
        with self._session_factory() as db:
            scan_session = repositories.create_scan_session(db, str(root_path))
            session_id = scan_session.id
            db.commit()

            try:
                for scanned_file in self._scanner.iter_scan(
                    root_path, cancel_token=cancel_token, stats=stats
                ):
                    batch.append(scanned_file)
                    if len(batch) >= self._BATCH_SIZE:
                        repositories.add_scanned_files(db, session_id, batch)
                        db.commit()
                        batch.clear()
                    if progress_cb is not None:
                        progress_cb(stats.discovered_count, 0, scanned_file.filename)

                if batch:
                    repositories.add_scanned_files(db, session_id, batch)
                    batch.clear()

                final_status = (
                    "cancelled"
                    if (cancel_token is not None and cancel_token.cancelled)
                    else "completed"
                )
                repositories.finish_scan_session(
                    db,
                    session_id,
                    status=final_status,
                    total_files=stats.discovered_count,
                    processed_files=stats.discovered_count,
                    skipped_files=stats.skipped_count,
                    skipped_projects=stats.skipped_projects,
                )
                db.commit()
                logger.info(
                    "Scan finished: status={}, total_files={}, skipped={}, skipped_projects={}",
                    final_status,
                    stats.discovered_count,
                    stats.skipped_count,
                    stats.skipped_projects,
                )
                return ScanResultPayload(
                    session_id=session_id,
                    root_path=str(root_path),
                    total_files=stats.discovered_count,
                    skipped_files=stats.skipped_count,
                    skipped_reasons=dict(stats.skipped_reasons),
                    status=final_status,
                    skipped_projects=stats.skipped_projects,
                    total_entries_seen=stats.total_entries_seen,
                    unsupported_files=stats.unsupported_files,
                    top_unsupported_extensions=stats.top_unsupported_extensions(3),
                )
            except Exception as exc:
                db.rollback()
                repositories.finish_scan_session(
                    db,
                    session_id,
                    status="failed",
                    total_files=stats.discovered_count,
                    processed_files=stats.discovered_count,
                    skipped_files=stats.skipped_count,
                    skipped_projects=stats.skipped_projects,
                )
                db.commit()
                logger.exception("Scan failed")
                raise ScanError(f"Could not complete folder scan: {exc}") from exc

    def start_scan(self, root: str | Path) -> tuple[JobSignals, CancelToken]:
        """Validate `root` and start an asynchronous scan worker via JobRunner."""
        if self._job_runner.is_running("execute") or self._job_runner.is_running("undo"):
            raise ScanError("Cannot start a scan while a file operation is running.")
        root_path = self._validate_root(root)

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> ScanResultPayload:
            return self.run_scan_sync(root_path, cancel_token=token, progress_cb=emit_progress)

        return self._job_runner.submit(self._STAGE, _worker)

    def cancel(self) -> None:
        """Cancel the currently running scan job, if any."""
        self._job_runner.cancel(self._STAGE)

    def list_files(self, session_id: int) -> list[ScannedFileItem]:
        """Return discovered file DTOs for a given scan session."""
        with self._session_factory() as db:
            rows = repositories.list_files_for_session(db, session_id)
            return [
                ScannedFileItem(
                    id=row.id,
                    filename=row.filename,
                    extension=row.extension,
                    size_bytes=row.size_bytes,
                    modified_at=row.modified_at,
                    original_path=row.original_path,
                    mime_type=row.mime_type,
                    extraction_status=row.extraction_status,
                    extraction_error=row.extraction_error,
                    page_count=row.page_count,
                    used_ocr=row.used_ocr,
                    is_cloud_only=row.is_cloud_only,
                )
                for row in rows
            ]

    def get_session_summary(self, session_id: int) -> ScanSessionSummary | None:
        """Fetch summary metadata for a single scan session."""
        with self._session_factory() as db:
            row = repositories.get_scan_session(db, session_id)
            if row is None:
                return None
            return ScanSessionSummary(
                id=row.id,
                root_path=row.root_path,
                status=row.status,
                total_files=row.total_files,
                processed_files=row.processed_files,
                skipped_files=row.skipped_files,
                started_at=row.started_at,
                completed_at=row.completed_at,
                skipped_projects=row.skipped_projects,
            )

    def get_recent_sessions(self, limit: int = 5) -> list[ScanSessionSummary]:
        """Return recent scan sessions for the Dashboard."""
        with self._session_factory() as db:
            rows = repositories.list_recent_scan_sessions(db, limit=limit)
            return [
                ScanSessionSummary(
                    id=row.id,
                    root_path=row.root_path,
                    status=row.status,
                    total_files=row.total_files,
                    processed_files=row.processed_files,
                    skipped_files=row.skipped_files,
                    started_at=row.started_at,
                    completed_at=row.completed_at,
                    skipped_projects=row.skipped_projects,
                )
                for row in rows
            ]
