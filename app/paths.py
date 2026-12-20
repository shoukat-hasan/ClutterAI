"""Runtime path helpers that work identically from source and PyInstaller frozen builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "ClutterAI"
ENV_DATA_DIR = "CLUTTERAI_DATA_DIR"


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def resource_base_dir() -> Path:
    """Return the root directory containing bundled app resources and migrations."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def resource_path(relative: str | Path) -> Path:
    """Resolve a relative bundled asset path in both source and frozen modes."""
    rel = Path(relative)
    if rel.is_absolute():
        return rel
    return resource_base_dir() / rel


def data_dir() -> Path:
    """Return the writable user data directory (%LOCALAPPDATA%/ClutterAI unless overridden).

    Setting the ``CLUTTERAI_DATA_DIR`` environment variable overrides the location so tests
    and self-tests never touch the user's real database or settings.
    """
    override = os.environ.get(ENV_DATA_DIR, "").strip()
    if override:
        return Path(override).expanduser()
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    base = Path(local_app_data) if local_app_data else Path.home()
    return base / APP_DIR_NAME


def db_path() -> Path:
    """Return path to the SQLite database file, creating parent directories if needed."""
    target_dir = data_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir / "clutterai.db"


def logs_dir() -> Path:
    """Return path to the rotating logs directory, creating it if needed."""
    target_dir = data_dir() / "logs"
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def settings_path() -> Path:
    """Return path to settings.json inside the data directory, creating parent dirs."""
    target_dir = data_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir / "settings.json"


def safe_print(message: str) -> None:
    """Write a line to stdout only if a usable stream exists (windowed builds have None)."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(f"{message}\n")
        stream.flush()
    except Exception:
        pass
