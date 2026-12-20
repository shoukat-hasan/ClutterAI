"""Operation history and recovery report query service (read-only on user files)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.config import MAX_HASH_SIZE_BYTES
from app.db import repositories
from app.domain.enums import OpStatus
from app.safety import fs_ops
from app.safety.recovery import RecoveryReport
from app.safety.undo_manager import (
    compute_restore_conflict_path,
    derive_undo_state,
)


@dataclass(frozen=True)
class OperationSummaryDTO:
    """Summary row for one executed operation shown in History timeline/list."""

    id: int
    plan_id: int
    root_folder: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    undo_state: str  # "none" | "partially_undone" | "undone"
    total_items: int
    moved_count: int
    failed_count: int
    not_started_count: int
    restored_count: int
    eligible_undo_count: int


@dataclass(frozen=True)
class HistoryItemDTO:
    """Detail row for a single file operation in ActivityHistoryScreen."""

    id: int
    operation_id: int
    plan_item_id: int
    source_path: str
    destination_path: str
    status: str
    error_message: str | None
    reversal_status: str | None
    executed_at: datetime | None
    reversed_at: datetime | None
    verified: bool
    note: str | None
    restore_conflict_path: str | None
    eligible_for_undo: bool


@dataclass(frozen=True)
class HistoryOperationDetailDTO:
    """Full operation detail payload exposed to ActivityHistoryScreen."""

    summary: OperationSummaryDTO
    items: tuple[HistoryItemDTO, ...]


def _verify_file_at(
    path_str: str,
    size_bytes: int | None,
    sha256_before: str | None,
    *,
    check_hash: bool = False,
) -> bool:
    """Read-only file check; size-only by default so History never blocks the UI thread."""
    target = Path(path_str)
    lp = fs_ops.to_long_path(target)
    try:
        st = os.stat(lp)
    except OSError:
        return False
    if size_bytes is not None and st.st_size != size_bytes:
        return False
    if check_hash and sha256_before is not None and st.st_size <= MAX_HASH_SIZE_BYTES:
        try:
            return fs_ops.sha256_file(target) == sha256_before
        except OSError:
            return False
    return True


class HistoryService:
    """Reads scan sessions, operation journals, and startup recovery reports for the UI."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._recovery_reports: tuple[RecoveryReport, ...] = ()

    @property
    def recovery_reports(self) -> tuple[RecoveryReport, ...]:
        """Return startup recovery reports collected before MainWindow launched."""
        return self._recovery_reports

    @property
    def latest_recovery_report(self) -> RecoveryReport | None:
        """Return the most recent startup recovery report, if any."""
        return self._recovery_reports[0] if self._recovery_reports else None

    def set_recovery_reports(self, reports: list[RecoveryReport] | tuple[RecoveryReport, ...]) -> None:
        """Store startup recovery reports for MainWindow to present to the user."""
        self._recovery_reports = tuple(reports)

    def clear_recovery_reports(self) -> None:
        """Dismiss stored startup recovery reports after user action."""
        self._recovery_reports = ()

    def list_operations(self) -> list[OperationSummaryDTO]:
        """Return all executed operations ordered newest first."""
        with self._session_factory() as db:
            ops = repositories.list_operations_newest_first(db)
            summaries: list[OperationSummaryDTO] = []
            for op in ops:
                items = repositories.list_operation_items(db, op.id)
                plan = repositories.get_organization_plan(db, op.plan_id)
                scan_session = (
                    repositories.get_scan_session(db, plan.scan_session_id)
                    if plan is not None
                    else None
                )
                root_folder = scan_session.root_path if scan_session is not None else ""
                moved = sum(1 for i in items if i.status == OpStatus.DONE.value)
                failed = sum(1 for i in items if i.status == OpStatus.FAILED.value)
                not_started = sum(
                    1
                    for i in items
                    if i.status in {OpStatus.NOT_STARTED.value, OpStatus.PENDING.value}
                )
                restored = sum(1 for i in items if i.reversal_status == OpStatus.DONE.value)
                eligible = sum(
                    1
                    for i in items
                    if i.status == OpStatus.DONE.value
                    and (i.reversal_status is None or i.reversal_status == OpStatus.FAILED.value)
                )
                summaries.append(
                    OperationSummaryDTO(
                        id=op.id,
                        plan_id=op.plan_id,
                        root_folder=root_folder,
                        started_at=op.started_at,
                        finished_at=op.finished_at,
                        status=op.status,
                        undo_state=derive_undo_state(items),
                        total_items=len(items),
                        moved_count=moved,
                        failed_count=failed,
                        not_started_count=not_started,
                        restored_count=restored,
                        eligible_undo_count=eligible,
                    )
                )
            return summaries

    def get_operation(
        self, op_id: int, *, verify_hashes: bool = False
    ) -> HistoryOperationDetailDTO | None:
        """Fetch full detail for one operation; skips slow SHA-256 hashing unless requested."""
        with self._session_factory() as db:
            op = repositories.get_operation(db, op_id)
            if op is None:
                return None
            items = repositories.list_operation_items(db, op.id)
            plan = repositories.get_organization_plan(db, op.plan_id)
            scan_session = (
                repositories.get_scan_session(db, plan.scan_session_id)
                if plan is not None
                else None
            )
            root_folder = scan_session.root_path if scan_session is not None else ""

            item_dtos: list[HistoryItemDTO] = []
            for it in items:
                eligible = it.status == OpStatus.DONE.value and (
                    it.reversal_status is None or it.reversal_status == OpStatus.FAILED.value
                )
                verified = False
                note = it.error_message
                conflict_path_str: str | None = None

                if it.reversal_status == OpStatus.DONE.value:
                    if note and "Restored beside original as " in note:
                        verified = False
                    elif note and "edited" in note.lower():
                        verified = False
                    else:
                        verified = _verify_file_at(
                            it.source_path,
                            it.size_bytes,
                            it.sha256_before,
                            check_hash=verify_hashes,
                        )
                elif it.status == OpStatus.DONE.value:
                    verified = _verify_file_at(
                        it.destination_path,
                        it.size_bytes,
                        it.sha256_before,
                        check_hash=verify_hashes,
                    )
                    if eligible:
                        conflict = compute_restore_conflict_path(it.source_path)
                        if conflict is not None:
                            conflict_path_str = str(conflict)

                item_dtos.append(
                    HistoryItemDTO(
                        id=it.id,
                        operation_id=it.operation_id,
                        plan_item_id=it.plan_item_id,
                        source_path=it.source_path,
                        destination_path=it.destination_path,
                        status=it.status,
                        error_message=it.error_message,
                        reversal_status=it.reversal_status,
                        executed_at=it.executed_at,
                        reversed_at=it.reversed_at,
                        verified=verified,
                        note=note,
                        restore_conflict_path=conflict_path_str,
                        eligible_for_undo=eligible,
                    )
                )

            moved = sum(1 for i in items if i.status == OpStatus.DONE.value)
            failed = sum(1 for i in items if i.status == OpStatus.FAILED.value)
            not_started = sum(
                1
                for i in items
                if i.status in {OpStatus.NOT_STARTED.value, OpStatus.PENDING.value}
            )
            restored = sum(1 for i in items if i.reversal_status == OpStatus.DONE.value)
            eligible_count = sum(1 for d in item_dtos if d.eligible_for_undo)

            summary = OperationSummaryDTO(
                id=op.id,
                plan_id=op.plan_id,
                root_folder=root_folder,
                started_at=op.started_at,
                finished_at=op.finished_at,
                status=op.status,
                undo_state=derive_undo_state(items),
                total_items=len(items),
                moved_count=moved,
                failed_count=failed,
                not_started_count=not_started,
                restored_count=restored,
                eligible_undo_count=eligible_count,
            )
            return HistoryOperationDetailDTO(summary=summary, items=tuple(item_dtos))

    def verify_operation_hashes(self, op_id: int) -> dict[int, bool]:
        """Verify SHA-256 hashes for all done/restored items of `op_id` (run off UI thread)."""
        results: dict[int, bool] = {}
        with self._session_factory() as db:
            items = repositories.list_operation_items(db, op_id)
            for it in items:
                if it.reversal_status == OpStatus.DONE.value:
                    note = it.error_message or ""
                    if "Restored beside original as " in note or "edited" in note.lower():
                        results[it.id] = False
                    else:
                        results[it.id] = _verify_file_at(
                            it.source_path, it.size_bytes, it.sha256_before, check_hash=True
                        )
                elif it.status == OpStatus.DONE.value:
                    results[it.id] = _verify_file_at(
                        it.destination_path, it.size_bytes, it.sha256_before, check_hash=True
                    )
        return results
