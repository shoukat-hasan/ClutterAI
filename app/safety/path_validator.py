"""Path boundary, symlink/junction, protected-root, and traversal validator (read-only)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.config import OUTPUT_DIR_NAME, get_app_data_dir
from app.core.filename import WINDOWS_RESERVED_NAMES

_MAX_COMPONENT_LENGTH = 255


class SafetyViolation(Exception):
    """Raised whenever a source or destination path violates a safety invariant."""


def _is_symlink_or_junction(path: Path) -> bool:
    p_str = str(path)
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


def _norm_case(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _is_same_or_under_norm(p_norm: str, r_norm: str) -> bool:
    try:
        return os.path.commonpath([p_norm, r_norm]) == r_norm
    except ValueError:
        return False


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

        self._check_not_protected(self.authorized_root, allow_authorized_temp=True)

    def _check_not_protected(self, path: Path, *, allow_authorized_temp: bool = False) -> None:
        p_norm = _norm_case(path)
        if p_norm == self._home_norm:
            raise SafetyViolation(f"User profile root is protected: {path}")

        if p_norm == self._pf_prefix or p_norm.startswith(self._pf_prefix):
            raise SafetyViolation(f"Program Files directory is protected: {path}")

        if _is_same_or_under_norm(p_norm, self._clutter_data_norm):
            raise SafetyViolation(f"ClutterAI data directory is protected: {path}")

        for root_norm in self._protected_norms:
            if allow_authorized_temp and self._authorized_in_temp and _is_same_or_under_norm(
                p_norm, self._auth_norm
            ):
                if _is_same_or_under_norm(root_norm, self._appdata_norm) and _is_same_or_under_norm(
                    p_norm, self._temp_norm
                ):
                    continue
            if _is_same_or_under_norm(p_norm, root_norm):
                raise SafetyViolation(f"Protected directory is not allowed: {path}")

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

    def validate_source(self, p: Path) -> None:
        """Ensure p exists, is a regular file, not symlink/junction, and not in protected roots."""
        if _has_traversal(p):
            raise SafetyViolation(f"Path traversal ('..') is not allowed: {p}")

        abs_p = Path(os.path.abspath(str(p)))
        self._check_no_links_in_chain(abs_p, is_dir=False)
        self._check_not_protected(abs_p, allow_authorized_temp=True)

        resolved = abs_p.resolve(strict=False)
        if not _is_same_or_under_norm(_norm_case(resolved), self._auth_norm):
            raise SafetyViolation(f"Source is outside authorized root: {p}")
        if not resolved.exists() or not resolved.is_file():
            raise SafetyViolation(f"Source file does not exist or is not a regular file: {p}")

    def validate_destination(self, p: Path) -> None:
        """Ensure p resolves inside <root>/ClutterAI_Organized with no traversal/reserved names."""
        if _has_traversal(p):
            raise SafetyViolation(f"Path traversal ('..') is not allowed: {p}")

        abs_p = Path(os.path.abspath(str(p)))
        _validate_component_rules(abs_p, self.authorized_root)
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
