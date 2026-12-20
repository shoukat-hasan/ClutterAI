"""Query functions and repository helpers per aggregate."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import desc, insert, select, update
from sqlalchemy.orm import Session

from app.config import CONFIDENCE_HIGH_THRESHOLD, CONFIDENCE_REVIEW_THRESHOLD
from app.db.models import (
    ClassificationRecord,
    CloudAuditRecord,
    FileRecord,
    OperationItemRecord,
    OperationRecord,
    OrganizationPlanRecord,
    PlanItemRecord,
    ScanSession,
)
from app.domain.categories import is_needs_review_category
from app.domain.models import Classification, PlanItemModel, ScannedFile


def create_scan_session(session: Session, root_path: str) -> ScanSession:
    """Create and flush a new ScanSession row in `scanning` state."""
    scan_session = ScanSession(root_path=root_path, status="scanning")
    session.add(scan_session)
    session.flush()
    return scan_session


def add_scanned_files(
    session: Session, scan_session_id: int, files: list[ScannedFile]
) -> None:
    """Bulk-insert discovered ScannedFile entries for a scan session."""
    records = [
        FileRecord(
            scan_session_id=scan_session_id,
            original_path=f.path,
            filename=f.filename,
            extension=f.extension,
            size_bytes=f.size_bytes,
            modified_at=f.modified_at,
            mime_type=f.mime_type,
            is_cloud_only=f.is_cloud_only,
            extraction_status="discovered",
        )
        for f in files
    ]
    session.add_all(records)


def finish_scan_session(
    session: Session,
    scan_session_id: int,
    *,
    status: str,
    total_files: int,
    processed_files: int,
    skipped_files: int = 0,
    skipped_projects: int = 0,
) -> ScanSession | None:
    """Update scan session final counts, status, and completion timestamp."""
    scan_session = session.get(ScanSession, scan_session_id)
    if scan_session is None:
        return None
    scan_session.status = status
    scan_session.total_files = total_files
    scan_session.processed_files = processed_files
    scan_session.skipped_files = skipped_files
    scan_session.skipped_projects = skipped_projects
    scan_session.completed_at = datetime.now(timezone.utc)
    session.flush()
    return scan_session


def list_files_for_session(session: Session, scan_session_id: int) -> list[FileRecord]:
    """Return all FileRecord rows for a given scan session ordered by id."""
    stmt = (
        select(FileRecord)
        .where(FileRecord.scan_session_id == scan_session_id)
        .order_by(FileRecord.id.asc())
    )
    return list(session.scalars(stmt).all())


def get_file_record(session: Session, file_id: int) -> FileRecord | None:
    """Fetch a single FileRecord by primary key."""
    return session.get(FileRecord, file_id)


def mark_session_files_pending(session: Session, scan_session_id: int) -> None:
    """Reset extraction fields to pending for all files in `scan_session_id`."""
    stmt = (
        update(FileRecord)
        .where(FileRecord.scan_session_id == scan_session_id)
        .values(
            extraction_status="pending",
            extraction_error=None,
            page_count=None,
            used_ocr=False,
            text_excerpt_hash=None,
        )
    )
    session.execute(stmt)


def update_file_extraction(
    session: Session,
    file_id: int,
    *,
    extraction_status: str,
    extraction_error: str | None,
    page_count: int | None,
    used_ocr: bool,
    text_excerpt_hash: str | None,
) -> None:
    """Persist extraction status and metadata for one file (never storing extracted text)."""
    record = session.get(FileRecord, file_id)
    if record is None:
        return
    record.extraction_status = extraction_status
    record.extraction_error = extraction_error
    record.page_count = page_count
    record.used_ocr = used_ocr
    record.text_excerpt_hash = text_excerpt_hash
    session.flush()


def get_current_classification(session: Session, file_id: int) -> ClassificationRecord | None:
    """Fetch the active classification row for `file_id`, if any."""
    stmt = select(ClassificationRecord).where(
        ClassificationRecord.file_id == file_id,
        ClassificationRecord.is_current.is_(True),
    )
    return session.scalar(stmt)


def has_manual_current_classification(session: Session, file_id: int) -> bool:
    """Return True when the active classification for `file_id` was manually set."""
    current = get_current_classification(session, file_id)
    return current is not None and current.source == "manual"


def insert_classification(
    session: Session,
    file_id: int,
    classification: Classification,
    *,
    is_reviewed: bool = False,
) -> ClassificationRecord:
    """Flip any prior current classification row to False and insert the new current row."""
    session.execute(
        update(ClassificationRecord)
        .where(
            ClassificationRecord.file_id == file_id,
            ClassificationRecord.is_current.is_(True),
        )
        .values(is_current=False)
    )
    record = ClassificationRecord(
        file_id=file_id,
        category=classification.category,
        subcategory=classification.subcategory,
        document_type=classification.document_type,
        confidence=classification.confidence,
        source=classification.source,
        suggested_filename=classification.suggested_filename,
        reason=classification.reason,
        sensitive=classification.sensitive,
        is_current=True,
        is_reviewed=is_reviewed,
        created_at=datetime.now(timezone.utc),
    )
    session.add(record)
    session.flush()
    return record


def list_current_for_session(
    session: Session, scan_session_id: int
) -> list[tuple[FileRecord, ClassificationRecord | None]]:
    """Return (FileRecord, current ClassificationRecord) pairs for a session."""
    stmt = (
        select(FileRecord, ClassificationRecord)
        .outerjoin(
            ClassificationRecord,
            (ClassificationRecord.file_id == FileRecord.id)
            & (ClassificationRecord.is_current.is_(True)),
        )
        .where(FileRecord.scan_session_id == scan_session_id)
        .order_by(FileRecord.id.asc())
    )
    return list(session.execute(stmt).all())


def get_classification_counts_by_band(session: Session, scan_session_id: int) -> dict[str, int]:
    """Return counts by UI review filter bucket (`all`, `confident`, `worth_a_look`, `needs_review`, `failed`)."""
    rows = list_current_for_session(session, scan_session_id)
    counts = {
        "all": len(rows),
        "confident": 0,
        "worth_a_look": 0,
        "needs_review": 0,
        "failed": 0,
    }
    for file_row, cls_row in rows:
        if file_row.extraction_status in {"failed", "no_text"}:
            counts["failed"] += 1
            counts["needs_review"] += 1
            continue
        if file_row.extraction_status == "skipped":
            counts["needs_review"] += 1
            continue
        if cls_row is None:
            continue
        if is_needs_review_category(cls_row.category, cls_row.subcategory):
            counts["needs_review"] += 1
        elif cls_row.confidence >= CONFIDENCE_HIGH_THRESHOLD:
            counts["confident"] += 1
        elif cls_row.confidence >= CONFIDENCE_REVIEW_THRESHOLD:
            counts["worth_a_look"] += 1
        else:
            counts["needs_review"] += 1
    return counts


def accept_classification(session: Session, file_id: int) -> bool:
    """Mark the current classification for `file_id` as reviewed/accepted."""
    current = get_current_classification(session, file_id)
    if current is None:
        return False
    current.is_reviewed = True
    session.flush()
    return True


def accept_all_confident(session: Session, scan_session_id: int) -> int:
    """Mark all confident (>=0.90) non-Needs-Review current classifications as reviewed."""
    rows = list_current_for_session(session, scan_session_id)
    updated = 0
    for file_row, cls_row in rows:
        if cls_row is None or cls_row.is_reviewed:
            continue
        if file_row.extraction_status in {"failed", "no_text", "skipped"}:
            continue
        if is_needs_review_category(cls_row.category, cls_row.subcategory):
            continue
        if cls_row.confidence >= CONFIDENCE_HIGH_THRESHOLD:
            cls_row.is_reviewed = True
            updated += 1
    if updated > 0:
        session.flush()
    return updated


def cancel_active_plans_for_session(session: Session, scan_session_id: int) -> int:
    """Cancel any existing draft or awaiting_approval plans for `scan_session_id`."""
    stmt = (
        update(OrganizationPlanRecord)
        .where(
            OrganizationPlanRecord.scan_session_id == scan_session_id,
            OrganizationPlanRecord.status.in_(["draft", "awaiting_approval"]),
        )
        .values(status="cancelled")
    )
    res = session.execute(stmt)
    session.flush()
    return int(res.rowcount or 0)


def create_organization_plan(
    session: Session, scan_session_id: int, total_items: int
) -> OrganizationPlanRecord:
    """Create a new organization plan in `draft` state."""
    plan = OrganizationPlanRecord(
        scan_session_id=scan_session_id,
        status="draft",
        total_items=total_items,
        created_at=datetime.now(timezone.utc),
    )
    session.add(plan)
    session.flush()
    return plan


def insert_plan_items(
    session: Session, plan_id: int, items: list[PlanItemModel]
) -> None:
    """Bulk-insert PlanItemRecord rows for `plan_id`."""
    if not items:
        return
    rows = [
        {
            "plan_id": plan_id,
            "file_id": it.file_id,
            "action": it.action,
            "destination_path": it.destination_path,
            "suggested_filename": it.suggested_filename,
            "status": (
                "excluded"
                if it.action == "skip" and it.conflict_note == "Excluded by user"
                else "pending"
            ),
            "conflict_note": it.conflict_note,
        }
        for it in items
    ]
    session.execute(insert(PlanItemRecord), rows)
    session.flush()


def get_organization_plan(
    session: Session, plan_id: int
) -> OrganizationPlanRecord | None:
    """Fetch an OrganizationPlanRecord by primary key."""
    return session.get(OrganizationPlanRecord, plan_id)


def get_latest_active_plan_for_session(
    session: Session, scan_session_id: int
) -> OrganizationPlanRecord | None:
    """Return the latest non-cancelled plan for `scan_session_id`, if any."""
    stmt = (
        select(OrganizationPlanRecord)
        .where(
            OrganizationPlanRecord.scan_session_id == scan_session_id,
            OrganizationPlanRecord.status != "cancelled",
        )
        .order_by(desc(OrganizationPlanRecord.id))
        .limit(1)
    )
    return session.scalar(stmt)


def get_plan_item(session: Session, plan_item_id: int) -> PlanItemRecord | None:
    """Fetch a PlanItemRecord by primary key."""
    return session.get(PlanItemRecord, plan_item_id)


def list_plan_items_joined(
    session: Session, plan_id: int
) -> list[tuple[PlanItemRecord, FileRecord, ClassificationRecord | None]]:
    """Return (PlanItemRecord, FileRecord, current ClassificationRecord) for `plan_id`."""
    stmt = (
        select(PlanItemRecord, FileRecord, ClassificationRecord)
        .join(FileRecord, PlanItemRecord.file_id == FileRecord.id)
        .outerjoin(
            ClassificationRecord,
            (ClassificationRecord.file_id == FileRecord.id)
            & (ClassificationRecord.is_current.is_(True)),
        )
        .where(PlanItemRecord.plan_id == plan_id)
        .order_by(PlanItemRecord.id.asc())
    )
    return list(session.execute(stmt).all())


def get_scan_session(session: Session, scan_session_id: int) -> ScanSession | None:
    """Fetch a ScanSession by primary key."""
    return session.get(ScanSession, scan_session_id)


def list_recent_scan_sessions(session: Session, limit: int = 5) -> list[ScanSession]:
    """Return the most recent scan sessions ordered newest first."""
    stmt = select(ScanSession).order_by(desc(ScanSession.id)).limit(limit)
    return list(session.scalars(stmt).all())


def create_operation(
    session: Session,
    plan_id: int,
    app_version: str,
) -> OperationRecord:
    """Create a new OperationRecord in `executing` state."""
    op_row = OperationRecord(
        plan_id=plan_id,
        status="executing",
        started_at=datetime.now(timezone.utc),
        app_version=app_version,
        created_dirs_json="[]",
    )
    session.add(op_row)
    session.flush()
    return op_row


def get_operation(session: Session, operation_id: int) -> OperationRecord | None:
    """Fetch an OperationRecord by primary key."""
    return session.get(OperationRecord, operation_id)


def list_operation_items(session: Session, operation_id: int) -> list[OperationItemRecord]:
    """Return all OperationItemRecord rows for `operation_id` ordered by id."""
    stmt = (
        select(OperationItemRecord)
        .where(OperationItemRecord.operation_id == operation_id)
        .order_by(OperationItemRecord.id.asc())
    )
    return list(session.scalars(stmt).all())


def list_move_plan_items_joined(
    session: Session, plan_id: int
) -> list[tuple[PlanItemRecord, FileRecord]]:
    """Return (PlanItemRecord, FileRecord) pairs for `move` items ordered deterministically."""
    stmt = (
        select(PlanItemRecord, FileRecord)
        .join(FileRecord, PlanItemRecord.file_id == FileRecord.id)
        .where(
            PlanItemRecord.plan_id == plan_id,
            PlanItemRecord.action == "move",
        )
    )
    rows = list(session.execute(stmt).all())
    rows.sort(key=lambda pair: (pair[1].original_path.lower(), pair[0].id))
    return rows


def count_needs_review_plan_items(session: Session, plan_id: int) -> int:
    """Count plan items left in needs_review for summary display."""
    stmt = select(PlanItemRecord.id).where(
        PlanItemRecord.plan_id == plan_id,
        PlanItemRecord.action == "needs_review",
    )
    return len(list(session.scalars(stmt).all()))


def list_operations_newest_first(session: Session) -> list[OperationRecord]:
    """Return all OperationRecord rows ordered newest first."""
    stmt = select(OperationRecord).order_by(desc(OperationRecord.id))
    return list(session.scalars(stmt).all())


def list_executing_operations(session: Session) -> list[OperationRecord]:
    """Return all OperationRecord rows stuck in `executing` status."""
    stmt = (
        select(OperationRecord)
        .where(OperationRecord.status == "executing")
        .order_by(OperationRecord.id.asc())
    )
    return list(session.scalars(stmt).all())


def list_operations_with_in_progress_reversals(session: Session) -> list[OperationRecord]:
    """Return operations that have any item stuck in `reversal_status == 'in_progress'`."""
    subq = (
        select(OperationItemRecord.operation_id)
        .where(OperationItemRecord.reversal_status == "in_progress")
        .distinct()
    )
    stmt = (
        select(OperationRecord)
        .where(OperationRecord.id.in_(subq))
        .order_by(OperationRecord.id.asc())
    )
    return list(session.scalars(stmt).all())


def list_eligible_undo_items(
    session: Session,
    operation_id: int,
    item_ids: set[int] | None = None,
) -> list[OperationItemRecord]:
    """Return done items with reversal_status NULL/failed in reverse executed_at order."""
    stmt = select(OperationItemRecord).where(
        OperationItemRecord.operation_id == operation_id,
        OperationItemRecord.status == "done",
        (OperationItemRecord.reversal_status.is_(None))
        | (OperationItemRecord.reversal_status == "failed"),
    )
    if item_ids is not None:
        if not item_ids:
            return []
        stmt = stmt.where(OperationItemRecord.id.in_(item_ids))
    rows = list(session.scalars(stmt).all())
    rows.sort(
        key=lambda r: (
            r.executed_at.timestamp() if r.executed_at is not None else 0.0,
            r.id,
        ),
        reverse=True,
    )
    return rows


def insert_cloud_audit(
    session: Session,
    *,
    file_id: int,
    model: str,
    excerpt_chars: int,
    excerpt_hash: str,
    category_hint: str,
) -> CloudAuditRecord:
    """Persist one cloud_audit metadata row (hash and length only, never document text)."""
    row = CloudAuditRecord(
        file_id=file_id,
        sent_at=datetime.now(timezone.utc),
        model=model,
        excerpt_chars=int(excerpt_chars),
        excerpt_hash=excerpt_hash,
        category_hint=category_hint,
    )
    session.add(row)
    session.flush()
    return row


def list_cloud_audit_with_filenames(
    session: Session, limit: int = 200
) -> list[tuple[CloudAuditRecord, str]]:
    """Return newest-first `(CloudAuditRecord, filename)` tuples without any document text."""
    stmt = (
        select(CloudAuditRecord, FileRecord.filename)
        .join(FileRecord, CloudAuditRecord.file_id == FileRecord.id)
        .order_by(desc(CloudAuditRecord.id))
        .limit(limit)
    )
    return [(audit, fname) for audit, fname in session.execute(stmt).all()]
