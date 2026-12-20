"""Read-only text/OCR extraction use-case service (Sprint 2A + 2B reuse)."""

from __future__ import annotations

import hashlib
import io
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.config import DEFAULT_EXCERPT_CHARS, MAX_EXTRACTION_WORKERS
from app.db import repositories
from app.domain.models import ExtractionResult
from app.extractors.registry import ExtractorRegistry
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner, JobSignals
from app.ocr.ocr_engine import OcrEngine
from app.services.settings_service import SettingsService


class ExtractionError(Exception):
    """Typed service error raised when extraction cannot start or locate session/file."""


@dataclass(frozen=True)
class ExtractionSummaryDTO:
    """Summary counts by extraction_status and error_code for a scan session."""

    session_id: int
    total_files: int
    by_status: dict[str, int]
    by_error_code: dict[str, int]
    status: str  # "completed" | "cancelled" | "idle"
    duration_seconds: float = 0.0


@dataclass(frozen=True)
class PreviewDTO:
    """Read-only on-demand document preview returned to the UI as data/bytes."""

    file_id: int
    filename: str
    text_excerpt: str
    thumbnail_png: bytes | None = None
    warning: str | None = None


_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"})


def map_extraction_status(result: ExtractionResult) -> str:
    """Map an ExtractionResult to the DB extraction_status column value."""
    if result.success:
        return "ocr" if result.used_ocr else "ok"
    if result.error_code == "cloud_only":
        return "skipped"
    if result.error_code == "no_text":
        return "no_text"
    return "failed"


def compute_excerpt_hash(text: str) -> str | None:
    """Compute SHA-256 of the bounded text excerpt without storing text."""
    excerpt = text[:DEFAULT_EXCERPT_CHARS]
    if not excerpt:
        return None
    return hashlib.sha256(excerpt.encode("utf-8")).hexdigest()


def _render_thumbnail_png(path: Path, extension: str, max_side: int = 420) -> bytes | None:
    """Render an in-memory PNG thumbnail without returning file handles to callers."""
    ext = extension.lower()
    if ext in _IMAGE_EXTENSIONS:
        from PIL import Image, ImageOps

        buf = io.BytesIO()
        transposed = None
        try:
            with Image.open(path) as img:
                transposed = ImageOps.exif_transpose(img)
                thumb = transposed.convert("RGB")
                try:
                    thumb.thumbnail((max_side, max_side))
                    thumb.save(buf, format="PNG")
                    return buf.getvalue()
                finally:
                    thumb.close()
        except Exception:
            return None
        finally:
            if transposed is not None:
                transposed.close()

    if ext == ".pdf":
        from app.extractors.pdfium_render import render_pdf_thumbnail_png

        return render_pdf_thumbnail_png(path, max_side=max_side)

    return None


class ExtractionService:
    """Coordinates parallel document extraction, OCR fallback, and on-demand previews."""

    _STAGE = "extract"

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        job_runner: JobRunner,
        settings_service: SettingsService,
        registry: ExtractorRegistry | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._job_runner = job_runner
        self._settings_service = settings_service
        ocr_engine = OcrEngine(
            path_provider=lambda: self._settings_service.get_settings().tesseract_path
        )
        self._registry = registry or ExtractorRegistry(ocr_engine=ocr_engine)

    def extract_one(
        self,
        original_path: str,
        extension: str,
        *,
        is_cloud_only: bool = False,
    ) -> tuple[ExtractionResult, float]:
        """Extract text from one file in memory and return (ExtractionResult, elapsed_ms)."""
        t0 = time.perf_counter()
        if is_cloud_only:
            return (
                ExtractionResult(
                    text="",
                    success=False,
                    error_code="cloud_only",
                    warning="Stored in OneDrive and not downloaded. ClutterAI did not open it.",
                ),
                (time.perf_counter() - t0) * 1000.0,
            )
        extractor = self._registry.get_extractor(extension)
        if extractor is None:
            result = ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning="Unsupported file extension.",
            )
        else:
            try:
                result = extractor.extract(original_path)
            except Exception as exc:
                result = ExtractionResult(
                    text="",
                    success=False,
                    error_code="io_error",
                    warning=f"Unexpected extraction error: {exc}",
                )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return result, elapsed_ms

    def _extract_and_persist_one(
        self,
        file_id: int,
        original_path: str,
        filename: str,
        extension: str,
        is_cloud_only: bool,
        cancel_token: CancelToken | None,
    ) -> tuple[str, str | None]:
        """Extract a single file and persist status using a dedicated per-thread DB session."""
        if cancel_token is not None and cancel_token.cancelled:
            return "pending", None

        result, elapsed_ms = self.extract_one(
            original_path, extension, is_cloud_only=is_cloud_only
        )
        status = map_extraction_status(result)
        error_code = None if result.success else (result.error_code or "io_error")
        excerpt_hash = compute_excerpt_hash(result.text) if result.success else None

        with self._session_factory() as thread_db:
            repositories.update_file_extraction(
                thread_db,
                file_id,
                extraction_status=status,
                extraction_error=error_code,
                page_count=result.page_count,
                used_ocr=result.used_ocr,
                text_excerpt_hash=excerpt_hash,
            )
            thread_db.commit()

        logger.debug(
            "Extracted file={} file_id={} status={} error={} used_ocr={} elapsed_ms={:.1f}",
            filename,
            file_id,
            status,
            error_code,
            result.used_ocr,
            elapsed_ms,
        )
        return status, error_code

    def run_extraction_sync(
        self,
        session_id: int,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> ExtractionSummaryDTO:
        """Run extraction synchronously across up to 4 worker threads with per-thread sessions."""
        started = time.perf_counter()
        with self._session_factory() as db:
            scan_session = repositories.get_scan_session(db, session_id)
            if scan_session is None:
                raise ExtractionError(f"Scan session not found: {session_id}")
            repositories.mark_session_files_pending(db, session_id)
            db.commit()
            rows = repositories.list_files_for_session(db, session_id)
            items = [
                (r.id, r.original_path, r.filename, r.extension, r.is_cloud_only)
                for r in rows
            ]

        total = len(items)
        logger.info("Extraction started for session_id={} ({} files)", session_id, total)

        if total == 0:
            return ExtractionSummaryDTO(
                session_id=session_id,
                total_files=0,
                by_status={},
                by_error_code={},
                status="completed",
                duration_seconds=round(time.perf_counter() - started, 3),
            )

        done = 0
        with ThreadPoolExecutor(max_workers=MAX_EXTRACTION_WORKERS) as pool:
            future_to_name: dict[Future[tuple[str, str | None]], str] = {}
            for file_id, original_path, filename, extension, is_cloud_only in items:
                if cancel_token is not None and cancel_token.cancelled:
                    break
                fut = pool.submit(
                    self._extract_and_persist_one,
                    file_id,
                    original_path,
                    filename,
                    extension,
                    is_cloud_only,
                    cancel_token,
                )
                future_to_name[fut] = filename

            for fut in as_completed(future_to_name):
                filename = future_to_name[fut]
                try:
                    fut.result()
                except Exception as exc:
                    logger.debug("Worker exception for {}: {}", filename, exc)
                done += 1
                if progress_cb is not None:
                    progress_cb(done, total, filename)
                if cancel_token is not None and cancel_token.cancelled:
                    for pending_fut in future_to_name:
                        pending_fut.cancel()

        elapsed_s = round(time.perf_counter() - started, 3)
        cancelled = cancel_token is not None and cancel_token.cancelled
        summary = self.get_summary(
            session_id,
            status="cancelled" if cancelled else "completed",
            duration_seconds=elapsed_s,
        )
        logger.info(
            "Extraction finished for session_id={}: files={}, status={}, duration={:.2f}s, by_status={}",
            session_id,
            total,
            summary.status,
            elapsed_s,
            summary.by_status,
        )
        return summary

    def start_extraction(self, session_id: int) -> tuple[JobSignals, CancelToken]:
        """Start asynchronous extraction for `session_id` on JobRunner."""
        with self._session_factory() as db:
            if repositories.get_scan_session(db, session_id) is None:
                raise ExtractionError(f"Scan session not found: {session_id}")

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> ExtractionSummaryDTO:
            return self.run_extraction_sync(
                session_id, cancel_token=token, progress_cb=emit_progress
            )

        return self._job_runner.submit(self._STAGE, _worker)

    def cancel(self) -> None:
        """Cancel the currently running extraction job, if any."""
        self._job_runner.cancel(self._STAGE)

    def get_summary(
        self,
        session_id: int,
        *,
        status: str = "completed",
        duration_seconds: float = 0.0,
    ) -> ExtractionSummaryDTO:
        """Aggregate extraction_status and extraction_error counts from SQLite."""
        with self._session_factory() as db:
            rows = repositories.list_files_for_session(db, session_id)
            status_counts = Counter(row.extraction_status for row in rows)
            error_counts = Counter(
                row.extraction_error for row in rows if row.extraction_error is not None
            )
            return ExtractionSummaryDTO(
                session_id=session_id,
                total_files=len(rows),
                by_status=dict(status_counts),
                by_error_code=dict(error_counts),
                status=status,
                duration_seconds=duration_seconds,
            )

    def get_preview(self, file_id: int) -> PreviewDTO:
        """Re-extract up to 2000 chars and an optional PNG thumbnail on demand (read-only)."""
        with self._session_factory() as db:
            row = repositories.get_file_record(db, file_id)
            if row is None:
                raise ExtractionError(f"File record not found: {file_id}")
            original_path = row.original_path
            filename = row.filename
            extension = row.extension
            is_cloud_only = row.is_cloud_only

        if is_cloud_only:
            return PreviewDTO(
                file_id=file_id,
                filename=filename,
                text_excerpt="",
                thumbnail_png=None,
                warning="Stored in OneDrive and not downloaded. ClutterAI did not open it.",
            )

        extractor = self._registry.get_extractor(extension)
        if extractor is None:
            return PreviewDTO(
                file_id=file_id,
                filename=filename,
                text_excerpt="",
                thumbnail_png=None,
                warning="Unsupported file format.",
            )

        result = extractor.extract(original_path)
        thumbnail = _render_thumbnail_png(Path(original_path), extension)
        return PreviewDTO(
            file_id=file_id,
            filename=filename,
            text_excerpt=result.text[:DEFAULT_EXCERPT_CHARS],
            thumbnail_png=thumbnail,
            warning=result.warning,
        )
