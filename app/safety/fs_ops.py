"""ONLY module in the codebase permitted to move user files (os.replace / verified copy-move)."""

from __future__ import annotations

from pathlib import Path


def move_user_file(src: Path, dst: Path, expected_sha256: str | None = None) -> None:
    """Safely move a user file without overwriting or deleting without verification."""
    raise NotImplementedError("move_user_file will be implemented in Milestone 5.")
