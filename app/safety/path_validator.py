"""Path boundary, symlink/junction, protected-root, and traversal validator (read-only)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.config import (
    EXCLUDED_DIR_NAMES,
    OUTPUT_DIR_NAME,
    WHOLE_DRIVE_OR_SYSTEM_MESSAGE,
    get_app_data_dir,
)
from app.core.filename import WINDOWS_RESERVED_NAMES
from app.core.scanner import dir_contains_project_marker
from app.safety.fs_ops import to_long_path

_MAX_COMPONENT_LENGTH = 255


class SafetyViolation(Exception):
    """Raised whenever a source or destination path violates a safety invariant."""


def _is_symlink_or_junction(path: Path) -> bool:
    p_str = to_long_path(path)
    try:
        if os.path.islink(p_str):
            return True
    except OSError:
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        try:
            if isjunction(p_str):
                return True
        except OSError:
            return True
    return False


def _is_drive_root(path: Path) -> bool:
    """Return True if `path` is a filesystem root such as C:\\ or /."""
    abs_p = Path(os.path.abspath(str(path)))
    return abs_p == abs_p.parent


def _norm_case(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _is_same_or_under_norm(p_norm: str, r_norm: str) -> bool:
    if p_norm == r_norm:
        return True
    prefix = r_norm if r_norm.endswith(os.sep) else r_norm + os.sep
    return p_norm.startswith(prefix)


def _has_traversal(path: Path) -> bool:
    return ".." in path.parts


def _validate_component_rules(path: Path, root: Path) -> None:
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = path
    for part in rel.parts:
        if part in {"", "\\", "/"} or part.endswith(":\\") or part.endswith(":"):
            continue
        if len(part) > _MAX_COMPONENT_LENGTH:
            raise SafetyViolation(f"Path component exceeds {_MAX_COMPONENT_LENGTH} chars: {part}")
        stem = Path(part).stem.upper()
        if stem in WINDOWS_RESERVED_NAMES or part.upper() in WINDOWS_RESERVED_NAMES:
            raise SafetyViolation(f"Windows reserved name is not allowed: {part}")


class PathValidator:
    """Enforces source and destination path invariants inside authorized_root."""

    def __init__(self, authorized_root: Path) -> None:
        self.authorized_root = Path(os.path.abspath(str(authorized_root)))
        self.output_root = self.authorized_root / OUTPUT_DIR_NAME
        self._auth_norm = _norm_case(self.authorized_root)
        self._output_norm = _norm_case(self.output_root)

        self._temp_norm = _norm_case(tempfile.gettempdir())
        self._authorized_in_temp = _is_same_or_under_norm(self._auth_norm, self._temp_norm)

        self._home_norm = _norm_case(Path.home())
        self._appdata_norm = _norm_case(Path.home() / "AppData")
        self._clutter_data_norm = _norm_case(get_app_data_dir())
        system_drive = os.environ.get("SystemDrive", "C:")
        self._pf_prefix = os.path.normcase(os.path.join(system_drive + os.sep, "Program Files"))

        roots: list[str] = [
            _norm_case(os.environ.get("SystemRoot", r"C:\Windows")),
            _norm_case(os.environ.get("ProgramData", r"C:\ProgramData")),
            self._appdata_norm,
            self._clutter_data_norm,
        ]
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            val = os.environ.get(env_key)
            if val:
                roots.append(_norm_case(val))
        self._protected_norms = tuple(dict.fromkeys(roots))
        self._verified_dirs: set[str] = set()
        self._resolved_parents: dict[str, Path] = {}
        self._project_dir_cache: dict[str, bool] = {}
        self._checked_excluded_parents: set[str] = set()
        self._checked_protected_parents: set[str] = set()

        self._check_not_protected(self.authorized_root, allow_authorized_temp=True)

    def _check_not_protected(self, path: Path, *, allow_authorized_temp: bool = False) -> None:
        parent_norm = _norm_case(path.parent)
        if allow_authorized_temp and parent_norm in self._checked_protected_parents:
            return
        if _is_drive_root(path):
            raise SafetyViolation(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)

        p_norm = _norm_case(path)
        if p_norm == self._home_norm:
            raise SafetyViolation(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)

        if p_norm == self._pf_prefix or p_norm.startswith(self._pf_prefix):
            raise SafetyViolation(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)

        if _is_same_or_under_norm(p_norm, self._clutter_data_norm):
            raise SafetyViolation(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)

        for root_norm in self._protected_norms:
            if allow_authorized_temp and self._authorized_in_temp and _is_same_or_under_norm(
                p_norm, self._auth_norm
            ):
                if _is_same_or_under_norm(root_norm, self._appdata_norm) and _is_same_or_under_norm(
                    p_norm, self._temp_norm
                ):
                    continue
            if _is_same_or_under_norm(p_norm, root_norm):
                raise SafetyViolation(WHOLE_DRIVE_OR_SYSTEM_MESSAGE)

        if allow_authorized_temp and _is_same_or_under_norm(p_norm, self._auth_norm):
            self._checked_protected_parents.add(p_norm)

    def _check_not_excluded_or_project(self, path: Path) -> None:
        """Reject paths inside excluded dir names or folders with software-project markers."""
        parent_dir = path.parent
        parent_norm = _norm_case(parent_dir)
        if parent_norm in self._checked_excluded_parents:
            return

        # Check excluded directory names relative to authorized_root (or full path outside temp).
        try:
            rel_parent = parent_dir.relative_to(self.authorized_root)
            parts_to_check = rel_parent.parts
        except ValueError:
            parts_to_check = parent_dir.parts

        for part in parts_to_check:
            if part.lower() in EXCLUDED_DIR_NAMES:
                raise SafetyViolation(f"Excluded directory is not allowed: {part}")

        # Walk ancestor directories from file parent up to authorized_root (inclusive).
        current = parent_dir
        while True:
            cur_norm = _norm_case(current)
            has_marker = self._project_dir_cache.get(cur_norm)
            if has_marker is None:
                cur_lp = Path(to_long_path(current))
                has_marker = dir_contains_project_marker(cur_lp) if os.path.isdir(cur_lp) else False
                self._project_dir_cache[cur_norm] = has_marker
            if has_marker:
                raise SafetyViolation(
                    f"Source sits inside a software project folder: {current}"
                )
            if cur_norm == self._auth_norm:
                break
            parent = current.parent
            if parent == current:
                break
            current = parent
        self._checked_excluded_parents.add(parent_norm)

    def _check_no_links_in_chain(self, path: Path, *, is_dir: bool = False) -> None:
        current = path
        checked: list[str] = []
        while True:
            cur_norm = _norm_case(current)
            if cur_norm in self._verified_dirs:
                break
            if _is_symlink_or_junction(current):
                raise SafetyViolation(f"Symlinks and junctions are not allowed: {current}")
            if is_dir or current is not path:
                checked.append(cur_norm)
            if cur_norm == self._auth_norm:
                break
            parent = current.parent
            if parent == current:
                break
            current = parent
        self._verified_dirs.update(checked)

    def validate_source_location(self, p: Path) -> None:
        """Validate source path boundaries, links, protected dirs, and project markers."""
        if _has_traversal(p):
            raise SafetyViolation(f"Path traversal ('..') is not allowed: {p}")

        abs_p = Path(os.path.abspath(str(p)))
        self._check_no_links_in_chain(abs_p, is_dir=False)
        self._check_not_protected(abs_p, allow_authorized_temp=True)

        parent_norm = _norm_case(abs_p.parent)
        resolved_parent = self._resolved_parents.get(parent_norm)
        if resolved_parent is None:
            resolved_parent = abs_p.parent.resolve(strict=False)
            self._resolved_parents[parent_norm] = resolved_parent
        resolved = resolved_parent / abs_p.name
        if not _is_same_or_under_norm(_norm_case(resolved), self._auth_norm):
            raise SafetyViolation(f"Source is outside authorized root: {p}")

        self._check_not_excluded_or_project(abs_p)

    def validate_source(self, p: Path) -> None:
        """Ensure p exists, is a regular file, not symlink/junction, and not in protected/project dirs."""
        self.validate_source_location(p)
        abs_p = Path(os.path.abspath(str(p)))
        src_lp = to_long_path(abs_p)
        if not os.path.exists(src_lp) or not os.path.isfile(src_lp):
            raise SafetyViolation(f"Source file does not exist or is not a regular file: {p}")

    def validate_destination(self, p: Path) -> None:
        """Ensure p resolves inside <root>/ClutterAI_Organized with no traversal/reserved names."""
        if _has_traversal(p):
            raise SafetyViolation(f"Path traversal ('..') is not allowed: {p}")

        abs_p = Path(os.path.abspath(str(p)))
        _validate_component_rules(abs_p, self.authorized_root)
        # Skip redundant link check on non-existent target leaf when parent is verified
        if os.path.lexists(to_long_path(abs_p)):
            self._check_no_links_in_chain(abs_p, is_dir=False)
        else:
            self._check_no_links_in_chain(abs_p.parent, is_dir=True)
        self._check_not_protected(abs_p, allow_authorized_temp=True)

        parent_norm = _norm_case(abs_p.parent)
        resolved_parent = self._resolved_parents.get(parent_norm)
        if resolved_parent is None:
            resolved_parent = abs_p.parent.resolve(strict=False)
            self._resolved_parents[parent_norm] = resolved_parent
        resolved = resolved_parent / abs_p.name
        res_norm = _norm_case(resolved)
        if res_norm == self._output_norm:
            raise SafetyViolation("Destination must be a file inside ClutterAI_Organized.")
        if not _is_same_or_under_norm(res_norm, self._output_norm):
            raise SafetyViolation(f"Destination must stay inside {OUTPUT_DIR_NAME}: {p}")
