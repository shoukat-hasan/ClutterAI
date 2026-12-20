"""Read-only document classification and single-pass analyze_session service (Sprint 2B)."""

from __future__ import annotations

import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.ai.cloud_gate import CloudPolicy
from app.config import (
    CONFIDENCE_HIGH_THRESHOLD,
    CONFIDENCE_REVIEW_THRESHOLD,
    DEFAULT_GROQ_MODEL,
    MAX_EXTRACTION_WORKERS,
)
from app.core.classifier import DocumentClassifier
from app.core.filename import sanitize_filename
from app.db import repositories
from app.domain.categories import is_needs_review_category, is_valid_category
from app.domain.enums import ConfidenceBand
from app.domain.models import Classification, ScannedFile
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner, JobSignals
from app.services.extraction_service import (
    ExtractionService,
    compute_excerpt_hash,
    map_extraction_status,
)
from app.services.settings_service import SettingsService


class ClassificationError(Exception):
    """Typed service error raised when classification or review action fails."""


@dataclass(frozen=True)
class AnalysisSummaryDTO:
    """Summary returned after ClassificationService.analyze_session completes."""

    session_id: int
    total_files: int
    by_status: dict[str, int]
    by_band: dict[str, int]
    by_error_code: dict[str, int]
    duration_seconds: float
    status: str  # "completed" | "cancelled"
    cloud_unreachable: bool = False
    cloud_notice: str | None = None


@dataclass(frozen=True)
class ReviewItemDTO:
    """Read-only DTO representing one file and its current classification in the Review UI."""

    file_id: int
    filename: str
    extension: str
    size_bytes: int
    modified_at: datetime
    original_path: str
    extraction_status: str
    extraction_error: str | None
    used_ocr: bool
    category: str
    subcategory: str
    document_type: str
    confidence: float
    confidence_band: str  # "confident" | "worth_a_look" | "needs_review" | "failed"
    source: str
    suggested_filename: str
    reason: str
    sensitive: bool
    is_reviewed: bool


def _band_for_item(
    extraction_status: str,
    category: str,
    subcategory: str,
    confidence: float,
    source: str = "rule",
) -> str:
    if extraction_status in {"failed", "no_text"}:
        return "failed"
    if (extraction_status == "skipped" and source != "manual") or is_needs_review_category(
        category, subcategory
    ):
        return ConfidenceBand.NEEDS_REVIEW.value
    if confidence >= CONFIDENCE_HIGH_THRESHOLD:
        return ConfidenceBand.CONFIDENT.value
    if confidence >= CONFIDENCE_REVIEW_THRESHOLD:
        return ConfidenceBand.WORTH_A_LOOK.value
    return ConfidenceBand.NEEDS_REVIEW.value


class ClassificationService:
    """Runs extract->classify->persist in one pass without storing text, plus review actions."""

    _STAGE = "analyze"

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        job_runner: JobRunner,
        extraction_service: ExtractionService,
        classifier: DocumentClassifier | None = None,
        settings_service: SettingsService | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._job_runner = job_runner
        self._extraction_service = extraction_service
        self._classifier = classifier or DocumentClassifier()
        self._settings_service = settings_service

    def _current_cloud_config(self) -> tuple[CloudPolicy | None, str]:
        if self._settings_service is None:
            return None, DEFAULT_GROQ_MODEL
        return (
            self._settings_service.build_cloud_policy(),
            self._settings_service.get_settings().groq_model,
        )

    def _analyze_and_persist_one(
        self,
        file_meta: ScannedFile,
        file_id: int,
        cancel_token: CancelToken | None,
        policy: CloudPolicy | None,
        groq_model: str,
    ) -> tuple[str, str | None, bool]:
        if cancel_token is not None and cancel_token.cancelled:
            return "pending", None, False

        result, extract_ms = self._extraction_service.extract_one(
            file_meta.path,
            file_meta.extension,
            is_cloud_only=file_meta.is_cloud_only,
        )
        status = map_extraction_status(result)
        error_code = None if result.success else (result.error_code or "io_error")
        excerpt_hash = compute_excerpt_hash(result.text) if result.success else None

        t_cls = time.perf_counter()
        classification, audit_event, cloud_unreachable = self._classifier.classify_with_audit(
            file_meta,
            result,
            policy=policy,
            groq_model=groq_model,
        )
        cls_ms = (time.perf_counter() - t_cls) * 1000.0
        # Discard extracted text immediately after in-memory classification
        result.text = ""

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
            if audit_event is not None:
                repositories.insert_cloud_audit(
                    thread_db,
                    file_id=file_id,
                    model=audit_event.model,
                    excerpt_chars=audit_event.excerpt_chars,
                    excerpt_hash=audit_event.excerpt_hash,
                    category_hint=audit_event.category_hint,
                )
            if not repositories.has_manual_current_classification(thread_db, file_id):
                repositories.insert_classification(thread_db, file_id, classification)
            thread_db.commit()

        logger.debug(
            "Analyzed file={} file_id={} status={} source={} category={}/{} conf={:.2f} "
            "extract_ms={:.1f} ocr={} classify_ms={:.1f}",
            file_meta.filename,
            file_id,
            status,
            classification.source,
            classification.category,
            classification.subcategory,
            classification.confidence,
            extract_ms,
            result.used_ocr,
            cls_ms,
        )
        return status, error_code, cloud_unreachable

    def run_analysis_sync(
        self,
        session_id: int,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> AnalysisSummaryDTO:
        """Extract and classify all files in `session_id` synchronously across worker threads."""
        started = time.perf_counter()
        with self._session_factory() as db:
            scan_session = repositories.get_scan_session(db, session_id)
            if scan_session is None:
                raise ClassificationError(f"Scan session not found: {session_id}")
            repositories.mark_session_files_pending(db, session_id)
            db.commit()
            rows = repositories.list_files_for_session(db, session_id)
            items = [
                (
                    r.id,
                    ScannedFile(
                        path=r.original_path,
                        filename=r.filename,
                        extension=r.extension,
                        size_bytes=r.size_bytes,
                        modified_at=r.modified_at,
                        mime_type=r.mime_type,
                        is_cloud_only=r.is_cloud_only,
                    ),
                )
                for r in rows
            ]

        total = len(items)
        policy, groq_model = self._current_cloud_config()
        any_cloud_unreachable = False
        logger.info("Analysis started for session_id={} ({} files)", session_id, total)

        if total > 0:
            done = 0
            with ThreadPoolExecutor(max_workers=MAX_EXTRACTION_WORKERS) as pool:
                future_to_name: dict[Future[tuple[str, str | None, bool]], str] = {}
                for file_id, scanned_file in items:
                    if cancel_token is not None and cancel_token.cancelled:
                        break
                    fut = pool.submit(
                        self._analyze_and_persist_one,
                        scanned_file,
                        file_id,
                        cancel_token,
                        policy,
                        groq_model,
                    )
                    future_to_name[fut] = scanned_file.filename

                for fut in as_completed(future_to_name):
                    filename = future_to_name[fut]
                    try:
                        _st, _err, cloud_unreach = fut.result()
                        if cloud_unreach:
                            any_cloud_unreachable = True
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
        final_status = "cancelled" if cancelled else "completed"

        with self._session_factory() as db:
            rows = repositories.list_files_for_session(db, session_id)
            status_counts = Counter(r.extraction_status for r in rows)
            error_counts = Counter(
                r.extraction_error for r in rows if r.extraction_error is not None
            )
            band_counts = repositories.get_classification_counts_by_band(db, session_id)

        logger.info(
            "Analysis finished for session_id={}: files={}, status={}, duration={:.2f}s, bands={}",
            session_id,
            total,
            final_status,
            elapsed_s,
            band_counts,
        )
        return AnalysisSummaryDTO(
            session_id=session_id,
            total_files=total,
            by_status=dict(status_counts),
            by_band=band_counts,
            by_error_code=dict(error_counts),
            duration_seconds=elapsed_s,
            status=final_status,
            cloud_unreachable=any_cloud_unreachable,
            cloud_notice=(
                "Can't reach Groq. Continuing on this PC only."
                if any_cloud_unreachable
                else None
            ),
        )

    def analyze_session(self, session_id: int) -> tuple[JobSignals, CancelToken]:
        """Single entry point scheduling extract+classify on JobRunner."""
        if self._job_runner.is_running("execute") or self._job_runner.is_running("undo"):
            raise ClassificationError("Cannot analyze documents while a file operation is running.")
        with self._session_factory() as db:
            if repositories.get_scan_session(db, session_id) is None:
                raise ClassificationError(f"Scan session not found: {session_id}")

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> AnalysisSummaryDTO:
            return self.run_analysis_sync(
                session_id, cancel_token=token, progress_cb=emit_progress
            )

        return self._job_runner.submit(self._STAGE, _worker)

    def cancel(self) -> None:
        """Cancel the currently running analysis job, if any."""
        self._job_runner.cancel(self._STAGE)

    def list_items(
        self, session_id: int, band_filter: str | None = None
    ) -> list[ReviewItemDTO]:
        """Return ReviewItemDTO rows for `session_id`, optionally filtered by band."""
        with self._session_factory() as db:
            pairs = repositories.list_current_for_session(db, session_id)
            items: list[ReviewItemDTO] = []
            for file_row, cls_row in pairs:
                if cls_row is None:
                    category = "Other"
                    subcategory = "Needs_Review"
                    document_type = "Unclassified"
                    confidence = 0.0
                    source = "rule"
                    suggested = sanitize_filename(file_row.filename)
                    reason = "Not analyzed yet."
                    sensitive = False
                    is_reviewed = False
                else:
                    category = cls_row.category
                    subcategory = cls_row.subcategory
                    document_type = cls_row.document_type
                    confidence = cls_row.confidence
                    source = cls_row.source
                    suggested = cls_row.suggested_filename
                    reason = cls_row.reason
                    sensitive = cls_row.sensitive
                    is_reviewed = cls_row.is_reviewed

                band = _band_for_item(
                    file_row.extraction_status, category, subcategory, confidence, source
                )
                if band_filter and band_filter != "all":
                    if band_filter == "needs_review":
                        if band not in {"needs_review", "failed"}:
                            continue
                    elif band != band_filter:
                        continue

                items.append(
                    ReviewItemDTO(
                        file_id=file_row.id,
                        filename=file_row.filename,
                        extension=file_row.extension,
                        size_bytes=file_row.size_bytes,
                        modified_at=file_row.modified_at,
                        original_path=file_row.original_path,
                        extraction_status=file_row.extraction_status,
                        extraction_error=file_row.extraction_error,
                        used_ocr=file_row.used_ocr,
                        category=category,
                        subcategory=subcategory,
                        document_type=document_type,
                        confidence=confidence,
                        confidence_band=band,
                        source=source,
                        suggested_filename=suggested,
                        reason=reason,
                        sensitive=sensitive,
                        is_reviewed=is_reviewed,
                    )
                )
            return items

    def get_counts(self, session_id: int) -> dict[str, int]:
        """Return review bucket counts (`all`, `confident`, `worth_a_look`, `needs_review`, `failed`)."""
        with self._session_factory() as db:
            return repositories.get_classification_counts_by_band(db, session_id)

    def accept(self, file_id: int) -> bool:
        """Accept the current classification for `file_id`."""
        with self._session_factory() as db:
            ok = repositories.accept_classification(db, file_id)
            db.commit()
            return ok

    def accept_all_confident(self, session_id: int) -> int:
        """Accept all confident (>=0.90) items for `session_id`; never touches Needs Review."""
        with self._session_factory() as db:
            count = repositories.accept_all_confident(db, session_id)
            db.commit()
            return count

    def set_category(
        self, file_id: int, category: str, subcategory: str
    ) -> ReviewItemDTO:
        """Validate (category, subcategory) against CATEGORY_TREE and insert a manual row."""
        if not is_valid_category(category, subcategory):
            raise ClassificationError(
                f"Invalid category/subcategory: {category}/{subcategory}"
            )

        with self._session_factory() as db:
            file_row = repositories.get_file_record(db, file_id)
            if file_row is None:
                raise ClassificationError(f"File record not found: {file_id}")
            prev = repositories.get_current_classification(db, file_id)
            manual_cls = Classification(
                category=category,
                subcategory=subcategory,
                document_type=subcategory.replace("_", " "),
                suggested_filename=sanitize_filename(file_row.filename),
                confidence=1.0,
                source="manual",
                reason="Set by you",
                sensitive=prev.sensitive if prev is not None else False,
            )
            record = repositories.insert_classification(
                db, file_id, manual_cls, is_reviewed=True
            )
            db.commit()
            band = _band_for_item(
                file_row.extraction_status,
                record.category,
                record.subcategory,
                record.confidence,
                record.source,
            )
            return ReviewItemDTO(
                file_id=file_row.id,
                filename=file_row.filename,
                extension=file_row.extension,
                size_bytes=file_row.size_bytes,
                modified_at=file_row.modified_at,
                original_path=file_row.original_path,
                extraction_status=file_row.extraction_status,
                extraction_error=file_row.extraction_error,
                used_ocr=file_row.used_ocr,
                category=record.category,
                subcategory=record.subcategory,
                document_type=record.document_type,
                confidence=record.confidence,
                confidence_band=band,
                source=record.source,
                suggested_filename=record.suggested_filename,
                reason=record.reason,
                sensitive=record.sensitive,
                is_reviewed=record.is_reviewed,
            )
