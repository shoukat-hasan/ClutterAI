"""QThreadPool wrapper, job signals, and 10 updates/sec progress throttling."""

from __future__ import annotations

import time
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.jobs.cancel import CancelToken


class JobSignals(QObject):
    """Standard signals emitted by background jobs."""

    progress = Signal(int, int, str)  # done, total, current item
    finished = Signal(object)         # result payload
    failed = Signal(str)              # user-readable error
    cancelled = Signal()


class ProgressThrottler:
    """Limits UI progress signal emission to at most `max_per_sec` updates."""

    def __init__(self, max_per_sec: float = 10.0) -> None:
        self._min_interval = 1.0 / max_per_sec if max_per_sec > 0 else 0.0
        self._last_emit = 0.0

    def should_emit(self, *, force: bool = False) -> bool:
        now = time.monotonic()
        if force or (now - self._last_emit) >= self._min_interval:
            self._last_emit = now
            return True
        return False


class _CallableWorker(QRunnable):
    """Executes a background task callable and emits JobSignals safely."""

    def __init__(
        self,
        task_fn: Callable[[CancelToken, Callable[[int, int, str], None]], Any],
        cancel_token: CancelToken,
        signals: JobSignals,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self._task_fn = task_fn
        self._cancel_token = cancel_token
        self.signals = signals
        self._throttler = ProgressThrottler(max_per_sec=10.0)
        self._on_complete = on_complete

    def _emit_progress(self, done: int, total: int, current_item: str, force: bool = False) -> None:
        if self._throttler.should_emit(force=force):
            self.signals.progress.emit(done, total, current_item)

    def run(self) -> None:
        try:
            result = self._task_fn(self._cancel_token, self._emit_progress)
            if self._cancel_token.cancelled:
                self.signals.cancelled.emit()
            else:
                self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        finally:
            if self._on_complete is not None:
                self._on_complete()


class JobRunner:
    """Manages one background job at a time per stage via QThreadPool."""

    def __init__(self, pool: QThreadPool | None = None) -> None:
        self._pool = pool or QThreadPool.globalInstance()
        self._active_tokens: dict[str, CancelToken] = {}
        self._guarded_stages: set[str] = set()

    def set_stage_guard(self, stage: str, active: bool) -> None:
        """Mark a stage as busy even during transition windows around worker submission."""
        if active:
            self._guarded_stages.add(stage)
        else:
            self._guarded_stages.discard(stage)

    def submit(
        self,
        stage: str,
        task_fn: Callable[[CancelToken, Callable[[int, int, str], None]], Any],
    ) -> tuple[JobSignals, CancelToken]:
        """Cancel any active job for `stage` and schedule a new worker runnable."""
        self.cancel(stage)
        token = CancelToken()
        signals = JobSignals()
        self._active_tokens[stage] = token

        def _cleanup() -> None:
            if self._active_tokens.get(stage) is token:
                self._active_tokens.pop(stage, None)

        worker = _CallableWorker(task_fn, token, signals, on_complete=_cleanup)
        self._pool.start(worker)
        return signals, token

    def is_running(self, stage: str) -> bool:
        """Return True if a job or guard for `stage` is currently active."""
        return stage in self._active_tokens or stage in self._guarded_stages

    def cancel(self, stage: str) -> None:
        """Request cancellation for the active job on `stage`, if any."""
        token = self._active_tokens.get(stage)
        if token is not None:
            token.cancel()

    def wait_for_done(self, msecs: int = -1) -> bool:
        """Wait for thread pool completion (useful in tests and shutdown)."""
        return self._pool.waitForDone(msecs)
