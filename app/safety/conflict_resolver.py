"""Case-insensitive conflict resolver producing deterministic non-overwriting suffixes."""

from __future__ import annotations

import os
from pathlib import Path


class ConflictResolver:
    """Resolves destination collisions with `name (2).ext`, `name (3).ext`, etc."""

    def __init__(self) -> None:
        self._dir_cache: dict[str, set[str]] = {}

    @staticmethod
    def _norm_key(path: Path | str) -> str:
        return os.path.normcase(os.path.abspath(str(path)))

    def _exists_on_disk(self, candidate: Path) -> bool:
        parent = candidate.parent
        parent_key = self._norm_key(parent)
        entries = self._dir_cache.get(parent_key)
        if entries is None:
            entries = set()
            if parent.is_dir():
                try:
                    with os.scandir(parent) as it:
                        for entry in it:
                            entries.add(os.path.normcase(entry.name))
                except OSError:
                    pass
            self._dir_cache[parent_key] = entries
        return os.path.normcase(candidate.name) in entries

    def resolve(self, dest_path: Path, taken: set[str]) -> Path:
        """Return a free destination Path and record its normalized key in `taken`."""
        candidate = dest_path
        key = self._norm_key(candidate)

        if key not in taken and not self._exists_on_disk(candidate):
            taken.add(key)
            return candidate

        parent = dest_path.parent
        ext = dest_path.suffix
        stem = dest_path.stem

        counter = 2
        while True:
            suffixed = parent / f"{stem} ({counter}){ext}"
            suffixed_key = self._norm_key(suffixed)
            if suffixed_key not in taken and not self._exists_on_disk(suffixed):
                taken.add(suffixed_key)
                return suffixed
            counter += 1
