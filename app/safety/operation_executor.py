"""Journaled plan execution engine (pre-writes operation_items before moving files).

Follows Architecture.md section 9, Sprint 4 Part 3, and Sprint 5 Addendum:
1. Reject unless plan.status == approved (for new runs).
2. Pre-flight validate EVERY move item's source/destination boundaries so a forged
   plan item outside the root aborts the entire operation before moving anything.
3. Create operations row (executing) and pre-create ALL operation_items as pending, commit.
4. For each move item (deterministic order): revalidate, hash if <=100MB and local,
   ensure destination parent directories, append any newly created dirs to
   operations.created_dirs_json AND commit in_progress BEFORE moving, move_file,
   verify, mark done and commit (one commit per item).
5. Per-file errors mark that item failed with plain-language text and continue.
6. CancelToken finishes the current file, journals it, marks remaining not_started,
   and sets plan -> partially_completed.
7. resume(operation_id) continues pending/not_started items with identical logic.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.config import APP_VERSION, MAX_HASH_SIZE_BYTES
from app.core.metadata import is_cloud_only_stat
from app.db import repositories
from app.db.models import OperationItemRecord, OperationRecord
from app.domain.enums import OperationStatus, OpStatus, PlanStatus
from app.jobs.cancel import CancelToken
from app.safety import fs_ops
from app.safety.conflict_resolver import ConflictResolver
from app.safety.path_validator import PathValidator, SafetyViolation

_MTIME_TOLERANCE_SECONDS = 2.0


class UnapprovedPlanError(Exception):
    """Raised when attempting to execute a plan that is not in `approved` status."""


@dataclass(frozen=True)
class ExecutionResult:
    """Small summary returned when OperationExecutor finishes an operation."""

    operation_id: int
    plan_id: int
    status: str
    total_items: int
    moved_count: int
    failed_count: int
    not_started_count: int
    left_for_review_count: int
    cancelled: bool


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_timestamp_utc(dt: datetime) -> float:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return dt.timestamp()


def _load_created_dirs(raw_json: str | None) -> tuple[list[Path], set[str]]:
    dirs: list[Path] = []
    keys: set[str] = set()
    try:
        parsed = json.loads(raw_json or "[]")
        if isinstance(parsed, list):
            for entry in parsed:
                p = Path(str(entry))
                k = os.path.normcase(str(p))
                if k not in keys:
                    keys.add(k)
                    dirs.append(p)
    except json.JSONDecodeError:
        pass
    return dirs, keys


def _plain_os_error(exc: OSError) -> str:
    if isinstance(exc, FileExistsError):
        return "A file appeared at the destination before moving. The original file was not touched."
    if isinstance(exc, FileNotFoundError):
        return "This file could not be found. It may have been moved or deleted."
    winerr = getattr(exc, "winerror", None)
    if isinstance(exc, PermissionError) or winerr in {5, 32, 33}:
        return "This file is open in another app or couldn't be accessed. Close it and try again."
    return f"Could not move this file ({exc.strerror or exc})."


class OperationExecutor:
    """Executes approved organization plans with per-item journaling and cancellation support."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        app_version: str = APP_VERSION,
    ) -> None:
        self._session_factory = session_factory
        self._app_version = app_version

    def execute(
        self,
        plan_id: int,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> ExecutionResult:
        """Execute an approved organization plan synchronously using a dedicated DB session."""
        with self._session_factory() as db:
            plan = repositories.get_organization_plan(db, plan_id)
            if plan is None:
                raise UnapprovedPlanError(f"Organization plan not found: {plan_id}")
            if plan.status != PlanStatus.APPROVED.value:
                raise UnapprovedPlanError(
                    f"Plan {plan_id} cannot execute from status '{plan.status}'. Approval required."
                )

            scan_session = repositories.get_scan_session(db, plan.scan_session_id)
            if scan_session is None:
                raise UnapprovedPlanError(f"Scan session not found for plan {plan_id}")

            root = Path(os.path.abspath(scan_session.root_path))
            validator = PathValidator(root)
            move_pairs = repositories.list_move_plan_items_joined(db, plan_id)

            # Pre-flight SafetyViolation check BEFORE transitioning or moving anything.
            for plan_item, file_row in move_pairs:
                validator.validate_source_location(Path(file_row.original_path))
                validator.validate_destination(Path(plan_item.destination_path))

            plan.status = PlanStatus.EXECUTING.value
            op_row = repositories.create_operation(db, plan_id, self._app_version)
            op_id = op_row.id

            journal_entries: list[tuple[int, int, int]] = []
            for plan_item, file_row in move_pairs:
                op_item = OperationItemRecord(
                    operation_id=op_id,
                    plan_item_id=plan_item.id,
                    source_path=file_row.original_path,
                    destination_path=plan_item.destination_path,
                    sha256_before=None,
                    size_bytes=None,
                    status=OpStatus.PENDING.value,
                )
                db.add(op_item)
                db.flush()
                journal_entries.append((op_item.id, plan_item.id, file_row.id))

            db.commit()
            logger.info(
                "Execution started: operation_id={}, plan_id={}, items={}",
                op_id,
                plan_id,
                len(journal_entries),
            )
            return self._run_entries(
                db,
                op_row,
                plan,
                validator,
                journal_entries,
                created_dirs=[],
                created_dir_keys=set(),
                taken_destinations=set(),
                cancel_token=cancel_token,
                progress_cb=progress_cb,
            )

    def resume(
        self,
        operation_id: int,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> ExecutionResult:
        """Continue pending/not_started items of an interrupted operation."""
        with self._session_factory() as db:
            op_row = repositories.get_operation(db, operation_id)
            if op_row is None:
                raise UnapprovedPlanError(f"Operation not found: {operation_id}")
            if op_row.status == OperationStatus.EXECUTING.value:
                raise UnapprovedPlanError(
                    f"Operation {operation_id} is still marked executing; run recovery first."
                )

            plan = repositories.get_organization_plan(db, op_row.plan_id)
            if plan is None:
                raise UnapprovedPlanError(f"Plan not found for operation {operation_id}")
            scan_session = repositories.get_scan_session(db, plan.scan_session_id)
            if scan_session is None:
                raise UnapprovedPlanError(f"Scan session not found for operation {operation_id}")

            root = Path(os.path.abspath(scan_session.root_path))
            validator = PathValidator(root)
            all_items = repositories.list_operation_items(db, operation_id)

            taken_destinations: set[str] = set()
            entries_to_run: list[tuple[int, int, int]] = []
            for it in all_items:
                if it.status == OpStatus.DONE.value:
                    taken_destinations.add(os.path.normcase(os.path.abspath(it.destination_path)))
                elif it.status in {OpStatus.PENDING.value, OpStatus.NOT_STARTED.value}:
                    plan_item = repositories.get_plan_item(db, it.plan_item_id)
                    if plan_item is None:
                        continue
                    validator.validate_source_location(Path(it.source_path))
                    validator.validate_destination(Path(it.destination_path))
                    entries_to_run.append((it.id, plan_item.id, plan_item.file_id))

            entries_to_run.sort(key=lambda t: t[0])
            created_dirs, created_dir_keys = _load_created_dirs(op_row.created_dirs_json)

            # Reset any not_started rows back to pending before resuming.
            for op_item_id, _pi_id, _f_id in entries_to_run:
                rem = db.get(OperationItemRecord, op_item_id)
                if rem is not None and rem.status == OpStatus.NOT_STARTED.value:
                    rem.status = OpStatus.PENDING.value

            op_row.status = OperationStatus.EXECUTING.value
            plan.status = PlanStatus.EXECUTING.value
            db.commit()

            logger.info(
                "Execution resumed: operation_id={}, remaining={}",
                operation_id,
                len(entries_to_run),
            )
            return self._run_entries(
                db,
                op_row,
                plan,
                validator,
                entries_to_run,
                created_dirs=created_dirs,
                created_dir_keys=created_dir_keys,
                taken_destinations=taken_destinations,
                cancel_token=cancel_token,
                progress_cb=progress_cb,
            )

    def _run_entries(
        self,
        db: Session,
        op_row: OperationRecord,
        plan,
        validator: PathValidator,
        journal_entries: list[tuple[int, int, int]],
        *,
        created_dirs: list[Path],
        created_dir_keys: set[str],
        taken_destinations: set[str],
        cancel_token: CancelToken | None,
        progress_cb: Callable[[int, int, str], None] | None,
    ) -> ExecutionResult:
        conflict_resolver = ConflictResolver()
        total = len(journal_entries)
        cancelled = False

        for idx, (op_item_id, plan_item_id, file_id) in enumerate(journal_entries):
            if cancel_token is not None and cancel_token.cancelled:
                cancelled = True
                for rem_op_item_id, _rem_plan_id, _rem_file_id in journal_entries[idx:]:
                    rem_item = db.get(OperationItemRecord, rem_op_item_id)
                    if rem_item is not None and rem_item.status == OpStatus.PENDING.value:
                        rem_item.status = OpStatus.NOT_STARTED.value
                db.commit()
                break

            op_item = db.get(OperationItemRecord, op_item_id)
            plan_item = repositories.get_plan_item(db, plan_item_id)
            file_row = repositories.get_file_record(db, file_id)
            if op_item is None or plan_item is None or file_row is None:
                continue

            src_path = Path(op_item.source_path)
            dst_path = Path(op_item.destination_path)
            src_lp = fs_ops.to_long_path(src_path)

            if progress_cb is not None:
                progress_cb(idx, total, file_row.filename)

            if not os.path.lexists(src_lp):
                self._mark_failed(
                    db,
                    op_item,
                    plan_item,
                    "This file could not be found. It may have been moved or deleted.",
                )
                continue

            try:
                validator.validate_source(src_path)
            except SafetyViolation as exc:
                self._mark_failed(db, op_item, plan_item, str(exc))
                continue

            try:
                st = os.stat(src_lp)
            except OSError as exc:
                self._mark_failed(db, op_item, plan_item, _plain_os_error(exc))
                continue

            scanned_mtime = _to_timestamp_utc(file_row.modified_at)
            if (
                st.st_size != file_row.size_bytes
                or abs(st.st_mtime - scanned_mtime) > _MTIME_TOLERANCE_SECONDS
            ):
                self._mark_failed(
                    db,
                    op_item,
                    plan_item,
                    "This file changed since the scan. Review it before it moves.",
                )
                continue

            dst_lp = fs_ops.to_long_path(dst_path)
            dst_norm = os.path.normcase(os.path.abspath(str(dst_path)))
            if os.path.lexists(dst_lp) or dst_norm in taken_destinations:
                dst_path = conflict_resolver.resolve(dst_path, taken_destinations)
                dst_lp = fs_ops.to_long_path(dst_path)
                while os.path.lexists(dst_lp):
                    dst_path = conflict_resolver.resolve(dst_path, taken_destinations)
                    dst_lp = fs_ops.to_long_path(dst_path)
            else:
                taken_destinations.add(dst_norm)

            try:
                validator.validate_destination(dst_path)
            except SafetyViolation as exc:
                self._mark_failed(db, op_item, plan_item, str(exc))
                continue

            sha256_before: str | None = None
            cloud_only = bool(file_row.is_cloud_only) or is_cloud_only_stat(st)
            if not cloud_only and st.st_size <= MAX_HASH_SIZE_BYTES:
                try:
                    sha256_before = fs_ops.sha256_file(src_path)
                except OSError as exc:
                    self._mark_failed(db, op_item, plan_item, _plain_os_error(exc))
                    continue

            # Create destination directories and persist created_dirs_json IMMEDIATELY
            # in the same commit as the item's in_progress journal row.
            try:
                newly_created = fs_ops.ensure_dir(dst_path.parent)
                for d in newly_created:
                    key = os.path.normcase(str(d))
                    if key not in created_dir_keys:
                        created_dir_keys.add(key)
                        created_dirs.append(d)
            except OSError as exc:
                self._mark_failed(db, op_item, plan_item, _plain_os_error(exc))
                continue

            op_item.destination_path = str(dst_path)
            op_item.sha256_before = sha256_before
            op_item.size_bytes = st.st_size
            op_item.status = OpStatus.IN_PROGRESS.value
            plan_item.destination_path = str(dst_path)
            op_row.created_dirs_json = json.dumps([str(d) for d in created_dirs])
            db.commit()

            try:
                move_result = fs_ops.move_file(src_path, dst_path)

                final_dst_lp = fs_ops.to_long_path(dst_path)
                if not os.path.lexists(final_dst_lp):
                    raise OSError("Destination file missing after move.")
                dst_size = os.stat(final_dst_lp).st_size
                if dst_size != st.st_size:
                    raise OSError(
                        f"Destination size mismatch ({dst_size} != {st.st_size})."
                    )
                if move_result.cross_volume and sha256_before is not None:
                    dst_hash = fs_ops.sha256_file(dst_path)
                    if dst_hash != sha256_before:
                        raise OSError("Destination hash mismatch after cross-volume copy.")

                op_item.status = OpStatus.DONE.value
                op_item.executed_at = _utcnow()
                op_item.error_message = None
                plan_item.status = OpStatus.DONE.value
                db.commit()
            except (PermissionError, FileExistsError, FileNotFoundError, OSError) as exc:
                self._mark_failed(db, op_item, plan_item, _plain_os_error(exc))
                continue

            if progress_cb is not None:
                progress_cb(idx + 1, total, file_row.filename)

        # Compute final operation & plan status across ALL items in the operation.
        all_items = repositories.list_operation_items(db, op_row.id)
        moved_count = sum(1 for i in all_items if i.status == OpStatus.DONE.value)
        failed_count = sum(1 for i in all_items if i.status == OpStatus.FAILED.value)
        not_started_count = sum(
            1 for i in all_items if i.status in {OpStatus.NOT_STARTED.value, OpStatus.PENDING.value}
        )
        left_for_review_count = repositories.count_needs_review_plan_items(db, plan.id)

        if cancelled:
            final_op_status = OperationStatus.PARTIALLY_COMPLETED.value
            final_plan_status = PlanStatus.PARTIALLY_COMPLETED.value
        elif failed_count == 0 and not_started_count == 0:
            final_op_status = OperationStatus.COMPLETED.value
            final_plan_status = PlanStatus.COMPLETED.value
        elif moved_count == 0:
            final_op_status = OperationStatus.FAILED.value
            final_plan_status = PlanStatus.FAILED.value
        else:
            final_op_status = OperationStatus.PARTIALLY_COMPLETED.value
            final_plan_status = PlanStatus.PARTIALLY_COMPLETED.value

        op_row.status = final_op_status
        op_row.finished_at = _utcnow()
        op_row.created_dirs_json = json.dumps([str(d) for d in created_dirs])
        plan.status = final_plan_status
        db.commit()

        logger.info(
            "Execution finished: operation_id={}, status={}, moved={}, failed={}, not_started={}",
            op_row.id,
            final_op_status,
            moved_count,
            failed_count,
            not_started_count,
        )
        return ExecutionResult(
            operation_id=op_row.id,
            plan_id=plan.id,
            status=final_op_status,
            total_items=len(all_items),
            moved_count=moved_count,
            failed_count=failed_count,
            not_started_count=not_started_count,
            left_for_review_count=left_for_review_count,
            cancelled=cancelled,
        )

    @staticmethod
    def _mark_failed(db: Session, op_item, plan_item, message: str) -> None:
        op_item.status = OpStatus.FAILED.value
        op_item.error_message = message
        plan_item.status = OpStatus.FAILED.value
        db.commit()
