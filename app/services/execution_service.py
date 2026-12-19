"""Approved plan execution use-case service (delegates file moves to safety layer)."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.db import repositories
from app.domain.enums import OpStatus, PlanStatus
from app.jobs.cancel import CancelToken
from app.jobs.job_runner import JobRunner, JobSignals
from app.safety.operation_executor import ExecutionResult, OperationExecutor, UnapprovedPlanError
from app.services.plan_service import PlanService, PlanStateError


class ExecutionError(Exception):
    """Typed service error raised when execution cannot start or is already running."""


@dataclass(frozen=True)
class OperationItemDTO:
    """Read-only journal row DTO returned to UI."""

    id: int
    operation_id: int
    plan_item_id: int
    source_path: str
    destination_path: str
    sha256_before: str | None
    size_bytes: int | None
    status: str
    error_message: str | None
    executed_at: datetime | None


@dataclass(frozen=True)
class OperationDTO:
    """Read-only summary DTO for one execution operation."""

    id: int
    plan_id: int
    status: str
    started_at: datetime
    finished_at: datetime | None
    app_version: str
    created_dirs: tuple[str, ...]
    moved_count: int
    failed_count: int
    not_started_count: int
    left_for_review_count: int
    items: tuple[OperationItemDTO, ...]
    failures: tuple[OperationItemDTO, ...]


class ExecutionService:
    """Executes only approved plans via OperationExecutor with a global single-run guard."""

    _STAGE = "execute"

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        job_runner: JobRunner,
        plan_service: PlanService,
        executor: OperationExecutor | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._job_runner = job_runner
        self._plan_service = plan_service
        self._executor = executor or OperationExecutor(session_factory)
        self._exec_lock = threading.Lock()
        self._executing = False
        self._last_operation_id: int | None = None

    @property
    def is_executing(self) -> bool:
        """Return True while a plan execution or resume job is in progress."""
        with self._exec_lock:
            return self._executing or self._job_runner.is_running(self._STAGE)

    @property
    def is_write_running(self) -> bool:
        """Return True while any write job (execute, resume, or undo) is running."""
        return self.is_executing or self._job_runner.is_running("undo")

    @property
    def last_operation_id(self) -> int | None:
        """Return the id of the most recently started/completed operation, if any."""
        with self._exec_lock:
            return self._last_operation_id

    def approve_and_execute(self, plan_id: int) -> tuple[JobSignals, CancelToken]:
        """Transition awaiting_approval -> approved and execute via JobRunner (10/s progress)."""
        with self._exec_lock:
            if (
                self._executing
                or self._job_runner.is_running(self._STAGE)
                or self._job_runner.is_running("undo")
            ):
                raise ExecutionError("Another file operation is already running. Wait until it finishes.")
            self._executing = True
            self._job_runner.set_stage_guard(self._STAGE, True)

        try:
            self._plan_service.transition(plan_id, PlanStatus.APPROVED)
        except PlanStateError as exc:
            with self._exec_lock:
                self._executing = False
                self._job_runner.set_stage_guard(self._STAGE, False)
            raise ExecutionError(str(exc)) from exc

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> ExecutionResult:
            try:
                result = self._executor.execute(
                    plan_id,
                    cancel_token=token,
                    progress_cb=emit_progress,
                )
                with self._exec_lock:
                    self._last_operation_id = result.operation_id
                return result
            except UnapprovedPlanError as exc:
                raise ExecutionError(str(exc)) from exc
            finally:
                with self._exec_lock:
                    self._executing = False
                    self._job_runner.set_stage_guard(self._STAGE, False)

        try:
            return self._job_runner.submit(self._STAGE, _worker)
        except Exception:
            with self._exec_lock:
                self._executing = False
                self._job_runner.set_stage_guard(self._STAGE, False)
            raise

    def resume(self, op_id: int) -> tuple[JobSignals, CancelToken]:
        """Resume pending/not_started items of an interrupted operation via JobRunner."""
        with self._exec_lock:
            if (
                self._executing
                or self._job_runner.is_running(self._STAGE)
                or self._job_runner.is_running("undo")
            ):
                raise ExecutionError("Another file operation is already running. Wait until it finishes.")
            self._executing = True
            self._last_operation_id = op_id
            self._job_runner.set_stage_guard(self._STAGE, True)

        def _worker(
            token: CancelToken, emit_progress: Callable[[int, int, str], None]
        ) -> ExecutionResult:
            try:
                return self._executor.resume(
                    op_id,
                    cancel_token=token,
                    progress_cb=emit_progress,
                )
            except UnapprovedPlanError as exc:
                raise ExecutionError(str(exc)) from exc
            finally:
                with self._exec_lock:
                    self._executing = False
                    self._job_runner.set_stage_guard(self._STAGE, False)

        try:
            return self._job_runner.submit(self._STAGE, _worker)
        except Exception:
            with self._exec_lock:
                self._executing = False
                self._job_runner.set_stage_guard(self._STAGE, False)
            raise

    def cancel(self) -> None:
        """Request clean cancellation after the current file finishes moving."""
        self._job_runner.cancel(self._STAGE)

    def get_operation(self, op_id: int) -> OperationDTO | None:
        """Fetch an OperationDTO including all journal items and failure rows."""
        with self._session_factory() as db:
            op_row = repositories.get_operation(db, op_id)
            if op_row is None:
                return None
            rows = repositories.list_operation_items(db, op_id)
            left_for_review = repositories.count_needs_review_plan_items(db, op_row.plan_id)

            try:
                raw_dirs = json.loads(op_row.created_dirs_json or "[]")
                created_dirs = tuple(str(d) for d in raw_dirs) if isinstance(raw_dirs, list) else ()
            except json.JSONDecodeError:
                created_dirs = ()

            items: list[OperationItemDTO] = []
            failures: list[OperationItemDTO] = []
            moved_count = 0
            failed_count = 0
            not_started_count = 0

            for r in rows:
                dto = OperationItemDTO(
                    id=r.id,
                    operation_id=r.operation_id,
                    plan_item_id=r.plan_item_id,
                    source_path=r.source_path,
                    destination_path=r.destination_path,
                    sha256_before=r.sha256_before,
                    size_bytes=r.size_bytes,
                    status=r.status,
                    error_message=r.error_message,
                    executed_at=r.executed_at,
                )
                items.append(dto)
                if r.status == OpStatus.DONE.value:
                    moved_count += 1
                elif r.status == OpStatus.FAILED.value:
                    failed_count += 1
                    failures.append(dto)
                elif r.status == OpStatus.NOT_STARTED.value:
                    not_started_count += 1

            return OperationDTO(
                id=op_row.id,
                plan_id=op_row.plan_id,
                status=op_row.status,
                started_at=op_row.started_at,
                finished_at=op_row.finished_at,
                app_version=op_row.app_version,
                created_dirs=created_dirs,
                moved_count=moved_count,
                failed_count=failed_count,
                not_started_count=not_started_count,
                left_for_review_count=left_for_review,
                items=tuple(items),
                failures=tuple(failures),
            )
