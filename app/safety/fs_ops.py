"""ONLY module in the codebase permitted to move/create/remove user files.

Invariants I2 & I5 (Architecture.md sections 1 & 9):
- Never overwrite an existing destination file.
- Never use os.replace on user files (it overwrites silently on Windows).
- Cross-volume moves copy to a temp file in the destination folder, verify size
  and SHA-256 against the source, rename temp -> final, and only then remove
  the source. Any failure before final rename removes the temp file and leaves
  the source untouched.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

_LONG_PATH_THRESHOLD = 240  # Windows CreateDirectoryW fails at 248+ without \\?\
_DEFAULT_HASH_CHUNK = 1024 * 1024  # 1 MB


@dataclass(frozen=True)
class MoveResult:
    """Outcome metadata returned by move_file."""

    cross_volume: bool
    verified_sha256: str | None = None


def to_long_path(path: Path | str) -> str:
    """Apply the Windows extended-length prefix (\\\\?\\) for paths over 259 chars."""
    raw = str(path)
    if sys.platform != "win32":
        return raw
    if raw.startswith("\\\\?\\"):
        return raw
    if len(raw) <= _LONG_PATH_THRESHOLD and os.path.isabs(raw):
        return raw
    abs_path = os.path.abspath(raw)
    if len(abs_path) <= _LONG_PATH_THRESHOLD:
        return abs_path
    if abs_path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + abs_path[2:]
    return "\\\\?\\" + abs_path


def sha256_file(path: Path | str, chunk: int = _DEFAULT_HASH_CHUNK) -> str:
    """Compute the lowercase hex SHA-256 digest of a file using streaming chunks."""
    digest = hashlib.sha256()
    with open(to_long_path(path), "rb") as handle:
        while True:
            data = handle.read(chunk)
            if not data:
                break
            digest.update(data)
    return digest.hexdigest()


def ensure_dir(path: Path | str) -> list[Path]:
    """Create `path` and missing parents, returning directories actually created.

    Directories are returned top-down (parent before child) so undo can remove
    them cleanly in reverse order.
    """
    target = Path(os.path.abspath(str(path)))
    missing: list[Path] = []
    current = target
    while True:
        cur_lp = to_long_path(current)
        if os.path.isdir(cur_lp):
            break
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent

    missing.reverse()
    created: list[Path] = []
    for directory in missing:
        dir_lp = to_long_path(directory)
        try:
            os.mkdir(dir_lp)
            created.append(directory)
        except FileExistsError:
            if not os.path.isdir(dir_lp):
                raise
    return created


def remove_empty_dir(path: Path | str) -> None:
    """Remove a directory only if it is empty (uses os.rmdir exclusively)."""
    os.rmdir(to_long_path(path))


def _cross_volume_move(src: Path, dst: Path, src_lp: str, dst_lp: str) -> MoveResult:
    """Copy src to a temp file in dst.parent, verify size+SHA-256, rename, then unlink src."""
    if os.path.lexists(dst_lp):
        raise FileExistsError(f"Destination already exists: {dst}")

    src_size = os.stat(src_lp).st_size
    src_hash = sha256_file(src)

    tmp_name = f".clutterai_tmp_{uuid.uuid4().hex}"
    tmp_path = dst.parent / tmp_name
    tmp_lp = to_long_path(tmp_path)
    tmp_created = False
    renamed_to_final = False

    try:
        shutil.copy2(src_lp, tmp_lp)
        tmp_created = True

        tmp_size = os.stat(tmp_lp).st_size
        tmp_hash = sha256_file(tmp_path)
        if tmp_size != src_size or tmp_hash != src_hash:
            raise OSError(
                f"Copy verification failed for {dst.name}: "
                f"size {tmp_size}!={src_size} or hash mismatch."
            )

        if os.path.lexists(dst_lp):
            raise FileExistsError(f"Destination already exists: {dst}")

        os.rename(tmp_lp, dst_lp)
        renamed_to_final = True
    except BaseException:
        if tmp_created and not renamed_to_final and os.path.lexists(tmp_lp):
            try:
                os.unlink(tmp_lp)
            except OSError:
                pass
        raise

    os.unlink(src_lp)
    return MoveResult(cross_volume=True, verified_sha256=src_hash)


def move_file(src: Path | str, dst: Path | str) -> MoveResult:
    """Move a single user file without ever overwriting an existing destination.

    Same volume: pre-check destination does not exist, then os.rename (which
    raises FileExistsError on Windows if destination appears in the meantime).
    Cross volume (OSError other than FileExistsError/PermissionError/FileNotFoundError):
    copy to temp file inside dst.parent, verify size and SHA-256, rename temp to
    final, and only then delete source.
    """
    src_path = Path(os.path.abspath(str(src)))
    dst_path = Path(os.path.abspath(str(dst)))
    src_lp = to_long_path(src_path)
    dst_lp = to_long_path(dst_path)

    if os.path.lexists(dst_lp):
        raise FileExistsError(f"Destination already exists: {dst_path}")

    try:
        os.rename(src_lp, dst_lp)
        return MoveResult(cross_volume=False, verified_sha256=None)
    except (FileExistsError, PermissionError, FileNotFoundError):
        raise
    except OSError:
        return _cross_volume_move(src_path, dst_path, src_lp, dst_lp)
