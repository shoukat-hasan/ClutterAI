"""Read-only filesystem scanner using os.scandir with filtering and cancellation."""

from __future__ import annotations

import fnmatch
import os
import stat
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from app.config import IGNORED_PATTERNS, OUTPUT_DIR_NAME, SUPPORTED_EXTENSIONS
from app.core.metadata import extract_file_metadata
from app.domain.models import ScannedFile
from app.jobs.cancel import CancelToken

_HIDDEN_OR_SYSTEM_MASK = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0) | getattr(
    stat, "FILE_ATTRIBUTE_SYSTEM", 0
)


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
    skipped_reasons: Counter[str] = field(default_factory=Counter)

    def record_skip(self, reason: str) -> None:
        self.skipped_count += 1
        self.skipped_reasons[reason] += 1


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
                scandir_iter = os.scandir(current_dir)
            except (PermissionError, OSError):
                scan_stats.record_skip("inaccessible")
                continue

            with scandir_iter as entries:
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
                            if entry.name.lower() == OUTPUT_DIR_NAME.lower():
                                scan_stats.record_skip("ignored")
                                continue
                            dir_stat = entry.stat(follow_symlinks=False)
                            if self._is_hidden_or_system(dir_stat):
                                scan_stats.record_skip("system")
                                continue
                            stack.append(Path(entry.path))
                            continue

                        if not entry.is_file(follow_symlinks=False):
                            continue

                        ext = Path(entry.name).suffix.lower()
                        if ext not in self.supported_extensions:
                            scan_stats.record_skip("unsupported")
                            continue

                        file_stat = entry.stat(follow_symlinks=False)
                        if self._is_hidden_or_system(file_stat):
                            scan_stats.record_skip("system")
                            continue

                        scanned = extract_file_metadata(Path(entry.path), stat_result=file_stat)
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
