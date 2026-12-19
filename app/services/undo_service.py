"""Undo and partial-restore use-case service sharing the write guard with ExecutionService."""

from __future__ import annotations

import threading
from typing import Callable, Iterable

from sqlalchemy.orm import Session, sessionmaker

from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner, JobSignals
from app.safety.undo_manager import UndoManager, UndoResult


class UndoError(Exception):
    """Typed service error raised when an undo operation cannot start."""


class UndoService:
    """Coordinates full or partial reversal of executed operations via UndoManager."""

    _STAGE = "undo"

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        job_runner: JobRunner,
        manager: UndoManager | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._job_runner = job_runner
        self._manager = manager or UndoManager(session_factory)
        self._lock = threading.Lock()
        self._undoing = False
        self._last_operation_id: int | None = None

    @property
    def is_undoing(self) -> bool:
        """Return True while an undo job is active."""
        with self._lock:
            return self._undoing or self._job_runner.is_running(self._STAGE)

    @property
    def last_operation_id(self) -> int | None:
        with self._lock:
            return self._last_operation_id

    def _start(
        self,
        op_id: int,
        item_ids: set[int] | None,
    ) -> tuple[JobSignals, CancelToken]:
        with self._lock:
            if (
                self._undoing
                or self._job_runner.is_running(self._STAGE)
                or self._job_runner.is_running("execute")
            ):
                raise UndoError("Another file operation is already running. Wait until it finishes.")
            self._undoing = True
            self._last_operation_id = op_id
            self._job_runner.set_stage_guard(self._STAGE, True)

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> UndoResult:
            try:
                return self._manager.undo(
                    op_id,
                    item_ids=item_ids,
                    cancel_token=token,
                    progress_cb=emit_progress,
                )
            except Exception as exc:
                raise UndoError(str(exc)) from exc
            finally:
                with self._lock:
                    self._undoing = False
                    self._job_runner.set_stage_guard(self._STAGE, False)

        try:
            return self._job_runner.submit(self._STAGE, _worker)
        except Exception:
            with self._lock:
                self._undoing = False
                self._job_runner.set_stage_guard(self._STAGE, False)
            raise

    def undo_operation(self, op_id: int) -> tuple[JobSignals, CancelToken]:
        """Undo every eligible moved file in `op_id` via JobRunner."""
        return self._start(op_id, item_ids=None)

    def undo_items(
        self, op_id: int, item_ids: Iterable[int]
    ) -> tuple[JobSignals, CancelToken]:
        """Undo only the specified `item_ids` in `op_id` via JobRunner."""
        ids = set(int(i) for i in item_ids)
        if not ids:
            raise UndoError("Select at least one moved file to undo.")
        return self._start(op_id, item_ids=ids)

    def cancel(self) -> None:
        """Request clean cancellation after the current file finishes restoring."""
        self._job_runner.cancel(self._STAGE)
