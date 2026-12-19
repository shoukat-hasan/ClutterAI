"""Cooperative cancellation token backed by threading.Event."""

from __future__ import annotations

import threading


class CancelToken:
    """Thin wrapper over threading.Event for cooperative job cancellation."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()
