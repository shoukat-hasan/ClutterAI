"""Startup crash reconciliation inspecting operations stuck in `executing`."""

from __future__ import annotations


class CrashRecovery:
    """Reconciles journal state with actual disk state on application startup."""
