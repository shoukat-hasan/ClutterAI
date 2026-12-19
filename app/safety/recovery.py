"""Startup crash reconciliation inspecting operations stuck in `executing` or `in_progress` reversal.

Strictly read-only on disk (never moves, creates, or deletes user files).
Writes only the SQLite operation journal.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.config import MAX_HASH_SIZE_BYTES
from app.db import repositories
from app.db.models import OperationItemRecord
from app.domain.enums import OperationStatus, OpStatus, PlanStatus
from app.safety import fs_ops
from app.safety.undo_manager import EDITED_NOTE

BOTH_COPIES_ERROR = "Both copies exist. Check them."
MISSING_FILE_ERROR = "File missing"
MISMATCH_ERROR = "Destination file does not match original size or hash."


@dataclass(frozen=True)
class RecoveryReport:
    """Summary of one crashed operation reconciled on startup."""

    operation_id: int
    kind: str  # "execute" | "undo"
    moved_count: int
    not_touched_count: int
    failed_count: int
    reconciled_count: int
    message: str


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _matches_recorded(path: Path, item: OperationItemRecord) -> bool:
    """Return True if `path`'s size (and SHA-256 when recorded & <=100MB) match journal."""
    lp = fs_ops.to_long_path(path)
    try:
        st = os.stat(lp)
    except OSError:
        return False
    if item.size_bytes is not None and st.st_size != item.size_bytes:
        return False
    if item.sha256_before is not None and st.st_size <= MAX_HASH_SIZE_BYTES:
        try:
            return fs_ops.sha256_file(path) == item.sha256_before
        except OSError:
            return False
    return True


class CrashRecovery:
    """Reconciles journal state with actual disk state on application startup."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def reconcile_all(self) -> list[RecoveryReport]:
        """Find and reconcile all operations stuck mid-execute or mid-undo."""
        reports: list[RecoveryReport] = []
        with self._session_factory() as db:
            executing_ops = repositories.list_executing_operations(db)
            undo_ops = repositories.list_operations_with_in_progress_reversals(db)

            seen_ids: set[int] = set()
            for op_row in executing_ops:
                seen_ids.add(op_row.id)
                reports.append(self._reconcile_executing(db, op_row))

            for op_row in undo_ops:
                if op_row.id in seen_ids:
                    continue
                reports.append(self._reconcile_undo(db, op_row))

            if reports:
                db.commit()
        return reports

    def _reconcile_executing(self, db: Session, op_row) -> RecoveryReport:
        items = repositories.list_operation_items(db, op_row.id)
        reconciled = 0

        for item in items:
            if item.status not in {OpStatus.PENDING.value, OpStatus.IN_PROGRESS.value}:
                continue
            src = Path(item.source_path)
            dst = Path(item.destination_path)
            src_exists = os.path.lexists(fs_ops.to_long_path(src))
            dst_exists = os.path.lexists(fs_ops.to_long_path(dst))

            if src_exists and not dst_exists:
                item.status = OpStatus.PENDING.value
                item.error_message = None
            elif not src_exists and dst_exists:
                if _matches_recorded(dst, item):
                    item.status = OpStatus.DONE.value
                    item.executed_at = item.executed_at or _utcnow()
                    item.error_message = None
                else:
                    item.status = OpStatus.FAILED.value
                    item.error_message = MISMATCH_ERROR
            elif src_exists and dst_exists:
                item.status = OpStatus.FAILED.value
                item.error_message = BOTH_COPIES_ERROR
            else:
                item.status = OpStatus.FAILED.value
                item.error_message = MISSING_FILE_ERROR
            reconciled += 1

        # Also reconcile any reversal_status='in_progress' rows on the same op if present.
        reconciled += self._reconcile_in_progress_reversals(items)

        op_row.status = OperationStatus.PARTIALLY_COMPLETED.value
        op_row.finished_at = op_row.finished_at or _utcnow()
        plan = repositories.get_organization_plan(db, op_row.plan_id)
        if plan is not None and plan.status == PlanStatus.EXECUTING.value:
            plan.status = PlanStatus.PARTIALLY_COMPLETED.value

        moved = sum(1 for i in items if i.status == OpStatus.DONE.value)
        not_touched = sum(
            1 for i in items if i.status in {OpStatus.PENDING.value, OpStatus.NOT_STARTED.value}
        )
        failed = sum(1 for i in items if i.status == OpStatus.FAILED.value)
        msg = f"ClutterAI closed while moving files. {moved:,} moved, {not_touched:,} not touched."
        logger.info(
            "Crash recovery reconciled op_id={} (execute): moved={}, not_touched={}, failed={}",
            op_row.id,
            moved,
            not_touched,
            failed,
        )
        return RecoveryReport(
            operation_id=op_row.id,
            kind="execute",
            moved_count=moved,
            not_touched_count=not_touched,
            failed_count=failed,
            reconciled_count=reconciled,
            message=msg,
        )

    def _reconcile_undo(self, db: Session, op_row) -> RecoveryReport:
        items = repositories.list_operation_items(db, op_row.id)
        reconciled = self._reconcile_in_progress_reversals(items)

        restored = sum(1 for i in items if i.reversal_status == OpStatus.DONE.value)
        remaining = sum(
            1
            for i in items
            if i.status == OpStatus.DONE.value
            and (i.reversal_status is None or i.reversal_status == OpStatus.FAILED.value)
        )
        failed = sum(1 for i in items if i.reversal_status == OpStatus.FAILED.value)
        msg = f"ClutterAI closed while undoing files. {restored:,} restored, {remaining:,} remaining."
        logger.info(
            "Crash recovery reconciled op_id={} (undo): restored={}, remaining={}, failed={}",
            op_row.id,
            restored,
            remaining,
            failed,
        )
        return RecoveryReport(
            operation_id=op_row.id,
            kind="undo",
            moved_count=restored,
            not_touched_count=remaining,
            failed_count=failed,
            reconciled_count=reconciled,
            message=msg,
        )

    @staticmethod
    def _reconcile_in_progress_reversals(items: list[OperationItemRecord]) -> int:
        count = 0
        for item in items:
            if item.reversal_status != OpStatus.IN_PROGRESS.value:
                continue
            src = Path(item.source_path)
            dst = Path(item.destination_path)
            src_exists = os.path.lexists(fs_ops.to_long_path(src))
            dst_exists = os.path.lexists(fs_ops.to_long_path(dst))

            if src_exists and not dst_exists:
                item.reversal_status = OpStatus.DONE.value
                item.reversed_at = item.reversed_at or _utcnow()
                if not _matches_recorded(src, item):
                    item.error_message = EDITED_NOTE
                else:
                    item.error_message = None
            elif not src_exists and dst_exists:
                # Undo had not moved the file yet — make eligible again.
                item.reversal_status = None
                item.error_message = None
            elif src_exists and dst_exists:
                item.reversal_status = OpStatus.FAILED.value
                item.error_message = BOTH_COPIES_ERROR
            else:
                item.reversal_status = OpStatus.FAILED.value
                item.error_message = MISSING_FILE_ERROR
            count += 1
        return count
