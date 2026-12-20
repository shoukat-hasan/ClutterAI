"""Read-only filesystem scanner using os.scandir with filtering and cancellation."""

from __future__ import annotations

import fnmatch
import os
import stat
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from app.config import (
    EXCLUDED_DIR_NAMES,
    IGNORED_PATTERNS,
    OUTPUT_DIR_NAME,
    PROJECT_MARKER_FILES,
    PROJECT_MARKER_GLOBS,
    SUPPORTED_EXTENSIONS,
    SYSTEM_EXCLUDED_DIR_NAMES,
)
from app.core.metadata import extract_file_metadata
from app.domain.models import ScannedFile
from app.jobs.cancel import CancelToken

_HIDDEN_OR_SYSTEM_MASK = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0) | getattr(
    stat, "FILE_ATTRIBUTE_SYSTEM", 0
)


def is_project_marker_name(name: str) -> bool:
    """Return True if a filename matches a software-project marker."""
    lowered = name.lower()
    if lowered in PROJECT_MARKER_FILES:
        return True
    return any(fnmatch.fnmatch(lowered, pat) for pat in PROJECT_MARKER_GLOBS)


def dir_contains_project_marker(directory: Path) -> bool:
    """Return True if `directory` contains a software-project marker file or `.git` folder."""
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                lowered = entry.name.lower()
                if lowered == ".git":
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            return True
                    except OSError:
                        continue
                elif is_project_marker_name(lowered):
                    try:
                        if entry.is_file(follow_symlinks=False):
                            return True
                    except OSError:
                        continue
    except (PermissionError, OSError):
        return False
    return False


def _scandir_path(path: Path) -> str:
    raw = str(path)
    if sys.platform == "win32" and len(raw) > 240 and not raw.startswith("\\\\?\\"):
        abs_path = os.path.abspath(raw)
        return "\\\\?\\UNC\\" + abs_path[2:] if abs_path.startswith("\\\\") else "\\\\?\\" + abs_path
    return raw


def _strip_long_prefix(path_str: str) -> str:
    if path_str.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path_str[8:]
    if path_str.startswith("\\\\?\\"):
        return path_str[4:]
    return path_str


def _is_symlink_or_junction(path: str) -> bool:
    """Detect symlinks and Windows junctions without rejecting OneDrive reparse points."""
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        try:
            return bool(isjunction(path))
        except OSError:
            return False
    return False


@dataclass
class ScanStats:
    """Tracks discovered and skipped entry counts during a folder scan."""

    discovered_count: int = 0
    skipped_count: int = 0
    skipped_projects: int = 0
    total_entries_seen: int = 0
    unsupported_files: int = 0
    unsupported_extensions: Counter[str] = field(default_factory=Counter)
    skipped_reasons: Counter[str] = field(default_factory=Counter)

    def record_skip(self, reason: str) -> None:
        self.skipped_count += 1
        self.skipped_reasons[reason] += 1

    def record_project_skip(self) -> None:
        self.skipped_projects += 1
        self.record_skip("project")

    def record_unsupported(self, extension: str) -> None:
        self.unsupported_files += 1
        self.unsupported_extensions[extension.lower()] += 1
        self.record_skip("unsupported")

    def top_unsupported_extensions(self, limit: int = 3) -> tuple[tuple[str, int], ...]:
        """Return the top `limit` unsupported extensions ordered by (-count, ext)."""
        ordered = sorted(
            self.unsupported_extensions.items(),
            key=lambda pair: (-pair[1], pair[0]),
        )
        return tuple(ordered[:limit])


class FolderScanner:
    """Recursively scans a directory using os.scandir without modifying any files."""

    def __init__(
        self,
        supported_extensions: frozenset[str] = SUPPORTED_EXTENSIONS,
        ignored_patterns: tuple[str, ...] = IGNORED_PATTERNS,
    ) -> None:
        self.supported_extensions = frozenset(ext.lower() for ext in supported_extensions)
        self.ignored_patterns = ignored_patterns

    def _is_ignored_name(self, name: str) -> bool:
        lowered = name.lower()
        return any(fnmatch.fnmatch(lowered, pat.lower()) for pat in self.ignored_patterns)

    @staticmethod
    def _is_hidden_or_system(stat_result: os.stat_result) -> bool:
        attrs = getattr(stat_result, "st_file_attributes", 0)
        return bool(attrs & _HIDDEN_OR_SYSTEM_MASK)

    def iter_scan(
        self,
        root: Path,
        cancel_token: CancelToken | None = None,
        stats: ScanStats | None = None,
    ) -> Iterator[ScannedFile]:
        """Yield ScannedFile items progressively while respecting filters and cancellation."""
        scan_stats = stats if stats is not None else ScanStats()
        stack: list[Path] = [root.resolve()]

        while stack:
            if cancel_token is not None and cancel_token.cancelled:
                return

            current_dir = stack.pop()
            try:
                with os.scandir(_scandir_path(current_dir)) as scandir_iter:
                    entries = list(scandir_iter)
            except (PermissionError, OSError):
                scan_stats.record_skip("inaccessible")
                continue

            scan_stats.total_entries_seen += len(entries)

            # Software-project protection: skip the whole subtree if any marker exists.
            is_project_dir = False
            for entry in entries:
                if cancel_token is not None and cancel_token.cancelled:
                    return
                lowered = entry.name.lower()
                try:
                    if lowered == ".git" and entry.is_dir(follow_symlinks=False):
                        is_project_dir = True
                        break
                    if is_project_marker_name(lowered) and entry.is_file(follow_symlinks=False):
                        is_project_dir = True
                        break
                except (PermissionError, OSError):
                    continue

            if is_project_dir:
                scan_stats.record_project_skip()
                continue

            for entry in entries:
                if cancel_token is not None and cancel_token.cancelled:
                    return

                if self._is_ignored_name(entry.name):
                    scan_stats.record_skip("ignored")
                    continue

                try:
                    if _is_symlink_or_junction(entry.path):
                        scan_stats.record_skip("symlink")
                        continue

                    is_dir = entry.is_dir(follow_symlinks=False)
                    if is_dir:
                        lowered_name = entry.name.lower()
                        if lowered_name == OUTPUT_DIR_NAME.lower():
                            scan_stats.record_skip("ignored")
                            continue
                        if lowered_name in SYSTEM_EXCLUDED_DIR_NAMES:
                            scan_stats.record_skip("system")
                            continue
                        if lowered_name in EXCLUDED_DIR_NAMES:
                            scan_stats.record_skip("ignored")
                            continue
                        dir_stat = entry.stat(follow_symlinks=False)
                        if self._is_hidden_or_system(dir_stat):
                            scan_stats.record_skip("system")
                            continue
                        stack.append(Path(_strip_long_prefix(entry.path)))
                        continue

                    if not entry.is_file(follow_symlinks=False):
                        continue

                    ext = Path(entry.name).suffix.lower()
                    if ext not in self.supported_extensions:
                        scan_stats.record_unsupported(ext)
                        continue

                    file_stat = entry.stat(follow_symlinks=False)
                    if self._is_hidden_or_system(file_stat):
                        scan_stats.record_skip("system")
                        continue

                    scanned = extract_file_metadata(
                        Path(_strip_long_prefix(entry.path)), stat_result=file_stat
                    )
                except (PermissionError, OSError):
                    scan_stats.record_skip("inaccessible")
                    continue

                scan_stats.discovered_count += 1
                yield scanned

    def scan(
        self,
        root: Path,
        cancel_token: CancelToken | None = None,
        stats: ScanStats | None = None,
    ) -> list[ScannedFile]:
        """Run a full recursive scan and return all discovered ScannedFile entries."""
        return list(self.iter_scan(root, cancel_token=cancel_token, stats=stats))
