"""Reverse-order operation undo manager supporting full and partial restoration.

Follows Architecture.md section 9 and Sprint 5 Part 1:
- All filesystem operations go strictly through app/safety/fs_ops.py.
- Processes eligible items (status='done' and reversal_status NULL/'failed') in
  reverse executed_at order (no double undo).
- Commits reversal_status='in_progress' BEFORE each move.
- Restores edited files anyway with note "File was edited after it was moved".
- Recreates deleted original parent folders via fs_ops.ensure_dir.
- Never overwrites: if original path is occupied, restores beside it as
  `name (restored).ext`, `name (restored 2).ext`, etc.
- Removes only empty directories listed in operations.created_dirs_json, deepest first.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from loguru import logger
from sqlalchemy.orm import Session, sessionmaker

from app.config import MAX_HASH_SIZE_BYTES, OUTPUT_DIR_NAME
from app.db import repositories
from app.db.models import OperationItemRecord
from app.domain.enums import OpStatus
from app.jobs.cancel import CancelToken
from app.safety import fs_ops

EDITED_NOTE = "File was edited after it was moved"
MISSING_DEST_ERROR = "File is no longer there"


@dataclass(frozen=True)
class UndoResult:
    """Small summary payload returned when UndoManager completes or stops."""

    operation_id: int
    restored_count: int
    failed_count: int
    edited_count: int
    conflict_count: int
    remaining_eligible: int
    removed_dirs: int
    cancelled: bool
    undo_state: str  # "none" | "partially_undone" | "undone"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def resolve_restored_path(original_path: Path) -> Path:
    """Return `name (restored).ext` or `name (restored N).ext` that does not exist on disk."""
    parent = original_path.parent
    stem = original_path.stem
    suffix = original_path.suffix
    candidate = parent / f"{stem} (restored){suffix}"
    if not os.path.lexists(fs_ops.to_long_path(candidate)):
        return candidate
    counter = 2
    while True:
        candidate = parent / f"{stem} (restored {counter}){suffix}"
        if not os.path.lexists(fs_ops.to_long_path(candidate)):
            return candidate
        counter += 1


def compute_restore_conflict_path(original_path: Path | str) -> Path | None:
    """Read-only check returning the safe `(restored)` path if `original_path` is occupied."""
    target = Path(os.path.abspath(str(original_path)))
    if not os.path.lexists(fs_ops.to_long_path(target)):
        return None
    return resolve_restored_path(target)


def derive_undo_state(items: Iterable[OperationItemRecord]) -> str:
    """Compute derived undo state (`none`, `partially_undone`, `undone`) without altering plan status."""
    done_items = [it for it in items if it.status == OpStatus.DONE.value]
    if not done_items:
        return "none"
    restored = sum(1 for it in done_items if it.reversal_status == OpStatus.DONE.value)
    if restored == 0:
        return "none"
    if restored == len(done_items):
        return "undone"
    return "partially_undone"


def _is_under_output_root(directory: Path, root_path: Path | None) -> bool:
    if root_path is None:
        return False
    output_root = os.path.normcase(os.path.abspath(str(root_path / OUTPUT_DIR_NAME)))
    cand = os.path.normcase(os.path.abspath(str(directory)))
    if cand == output_root:
        return True
    prefix = output_root if output_root.endswith(os.sep) else output_root + os.sep
    return cand.startswith(prefix)


class UndoManager:
    """Restores moved files safely using `name (restored).ext` on collision."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def undo(
        self,
        operation_id: int,
        *,
        item_ids: set[int] | None = None,
        cancel_token: CancelToken | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> UndoResult:
        """Undo all eligible items (or selected `item_ids`) of an operation in reverse order."""
        with self._session_factory() as db:
            op_row = repositories.get_operation(db, operation_id)
            if op_row is None:
                raise ValueError(f"Operation not found: {operation_id}")

            plan = repositories.get_organization_plan(db, op_row.plan_id)
            scan_session = (
                repositories.get_scan_session(db, plan.scan_session_id)
                if plan is not None
                else None
            )
            root_path = Path(os.path.abspath(scan_session.root_path)) if scan_session else None

            eligible = repositories.list_eligible_undo_items(db, operation_id, item_ids=item_ids)
            total = len(eligible)
            restored_count = 0
            failed_count = 0
            edited_count = 0
            conflict_count = 0
            cancelled = False

            logger.info(
                "Undo started: operation_id={}, eligible_items={}",
                operation_id,
                total,
            )

            for idx, item in enumerate(eligible):
                if cancel_token is not None and cancel_token.cancelled:
                    cancelled = True
                    break

                src_path = Path(item.source_path)
                dst_path = Path(item.destination_path)
                if progress_cb is not None:
                    progress_cb(idx, total, src_path.name)

                # Commit reversal_status='in_progress' BEFORE touching the filesystem.
                item.reversal_status = OpStatus.IN_PROGRESS.value
                db.commit()

                dst_lp = fs_ops.to_long_path(dst_path)
                if not os.path.lexists(dst_lp):
                    item.reversal_status = OpStatus.FAILED.value
                    item.error_message = MISSING_DEST_ERROR
                    db.commit()
                    failed_count += 1
                    continue

                notes: list[str] = []
                was_edited = False
                try:
                    st = os.stat(dst_lp)
                    if item.size_bytes is not None and st.st_size != item.size_bytes:
                        was_edited = True
                    elif (
                        item.sha256_before is not None
                        and st.st_size <= MAX_HASH_SIZE_BYTES
                        and fs_ops.sha256_file(dst_path) != item.sha256_before
                    ):
                        was_edited = True
                except OSError:
                    # Could not read metadata; attempt move below so real error surfaces clearly.
                    pass

                if was_edited:
                    notes.append(EDITED_NOTE)
                    edited_count += 1

                # Recreate original parent directory if deleted.
                try:
                    fs_ops.ensure_dir(src_path.parent)
                except (PermissionError, OSError) as exc:
                    item.reversal_status = OpStatus.FAILED.value
                    item.error_message = (
                        f"Could not recreate original folder ({exc.strerror or exc}). "
                        "Check that the drive is connected."
                    )
                    db.commit()
                    failed_count += 1
                    continue

                # Avoid overwriting if something occupies the original path.
                target_path = src_path
                if os.path.lexists(fs_ops.to_long_path(target_path)):
                    target_path = resolve_restored_path(src_path)
                    notes.append(f"Restored beside original as {target_path.name}")
                    conflict_count += 1

                try:
                    fs_ops.move_file(dst_path, target_path)
                except (PermissionError, FileExistsError, FileNotFoundError, OSError) as exc:
                    item.reversal_status = OpStatus.FAILED.value
                    item.error_message = (
                        f"Could not restore file ({exc.strerror or exc})."
                    )
                    db.commit()
                    failed_count += 1
                    continue

                item.reversal_status = OpStatus.DONE.value
                item.reversed_at = _utcnow()
                item.error_message = "; ".join(notes) if notes else None
                db.commit()
                restored_count += 1

                if progress_cb is not None:
                    progress_cb(idx + 1, total, src_path.name)

            # Remove only empty directories that ClutterAI created, deepest first.
            removed_dirs = self._cleanup_created_dirs(op_row.created_dirs_json, root_path)

            all_items = repositories.list_operation_items(db, operation_id)
            remaining = len(repositories.list_eligible_undo_items(db, operation_id))
            undo_state = derive_undo_state(all_items)

            logger.info(
                "Undo finished: operation_id={}, restored={}, failed={}, removed_dirs={}, state={}",
                operation_id,
                restored_count,
                failed_count,
                removed_dirs,
                undo_state,
            )
            return UndoResult(
                operation_id=operation_id,
                restored_count=restored_count,
                failed_count=failed_count,
                edited_count=edited_count,
                conflict_count=conflict_count,
                remaining_eligible=remaining,
                removed_dirs=removed_dirs,
                cancelled=cancelled,
                undo_state=undo_state,
            )

    @staticmethod
    def _cleanup_created_dirs(created_dirs_json: str | None, root_path: Path | None) -> int:
        try:
            raw = json.loads(created_dirs_json or "[]")
            if not isinstance(raw, list):
                return 0
        except json.JSONDecodeError:
            return 0

        dirs = [Path(str(d)) for d in raw]
        # Deepest first so nested empty folders collapse bottom-up.
        dirs.sort(key=lambda p: (len(p.parts), len(str(p))), reverse=True)

        removed = 0
        seen: set[str] = set()
        for directory in dirs:
            key = os.path.normcase(os.path.abspath(str(directory)))
            if key in seen:
                continue
            seen.add(key)
            if not _is_under_output_root(directory, root_path):
                continue
            try:
                fs_ops.remove_empty_dir(directory)
                removed += 1
            except OSError:
                # Folder is already gone or contains user files — leave it alone.
                continue
        return removed
