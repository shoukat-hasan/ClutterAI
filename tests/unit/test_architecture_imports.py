"""Architectural import-boundary and safety invariant AST tests (Architecture.md sections 1 & 3)."""

from __future__ import annotations

import ast
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = PROJECT_ROOT / "app"

UI_FORBIDDEN_PREFIXES = (
    "os",
    "shutil",
    "app.safety",
    "app.core",
    "app.extractors",
    "app.ocr",
    "app.ai",
    "app.db",
)

# Only app/safety/fs_ops.py may perform move/rename/delete operations on user files.
# App-data writers (settings JSON, rotating logs, SQLite DB) are allow-listed here for
# non-destructive app-data persistence only; none of them use os.replace/remove/unlink.
APP_DATA_WRITER_ALLOWLIST: frozenset[str] = frozenset(
    {
        "app/config.py",
        "app/main.py",
        "app/db/engine.py",
    }
)
FS_MUTATION_EXEMPT: frozenset[str] = frozenset({"app/safety/fs_ops.py"})

_FORBIDDEN_OS_CALLS = frozenset(
    {"replace", "rename", "remove", "unlink", "rmdir", "mkdir", "makedirs"}
)
_FORBIDDEN_SHUTIL_CALLS = frozenset(
    {"move", "rmtree", "copy", "copy2", "copyfile", "copytree", "copystat", "copymode"}
)
_FORBIDDEN_PATH_METHODS = frozenset({"unlink", "rename", "rmdir"})


def _iter_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def test_ui_does_not_import_forbidden_layers() -> None:
    ui_dir = APP_DIR / "ui"
    violations: list[str] = []
    for py_file in ui_dir.rglob("*.py"):
        for mod in _iter_imports(py_file):
            if any(mod == prefix or mod.startswith(f"{prefix}.") for prefix in UI_FORBIDDEN_PREFIXES):
                violations.append(f"{py_file.relative_to(PROJECT_ROOT)} imports {mod}")
    assert not violations, f"UI import boundary violated: {violations}"


def test_core_and_extractors_do_not_import_pyside6() -> None:
    violations: list[str] = []
    for folder in (APP_DIR / "core", APP_DIR / "extractors", APP_DIR / "ai"):
        for py_file in folder.rglob("*.py"):
            for mod in _iter_imports(py_file):
                if mod == "PySide6" or mod.startswith("PySide6."):
                    violations.append(f"{py_file.relative_to(PROJECT_ROOT)} imports {mod}")
    assert not violations, f"Core/extractors/ai must not import PySide6: {violations}"


def test_no_destructive_file_ops_outside_fs_ops() -> None:
    """Enforce Invariant I2 & I5: no move/rename/delete calls outside app/safety/fs_ops.py."""
    violations: list[str] = []
    for py_file in APP_DIR.rglob("*.py"):
        rel = py_file.relative_to(PROJECT_ROOT).as_posix()
        if rel in FS_MUTATION_EXEMPT or rel in APP_DATA_WRITER_ALLOWLIST:
            continue

        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        direct_forbidden_names: set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "os":
                    for alias in node.names:
                        if alias.name in _FORBIDDEN_OS_CALLS:
                            direct_forbidden_names.add(alias.asname or alias.name)
                elif node.module == "shutil":
                    for alias in node.names:
                        if alias.name in _FORBIDDEN_SHUTIL_CALLS:
                            direct_forbidden_names.add(alias.asname or alias.name)
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute):
                    if (
                        isinstance(func.value, ast.Name)
                        and func.value.id == "os"
                        and func.attr in _FORBIDDEN_OS_CALLS
                    ):
                        violations.append(f"{rel}:{node.lineno} calls os.{func.attr}")
                    elif (
                        isinstance(func.value, ast.Name)
                        and func.value.id == "shutil"
                        and func.attr in _FORBIDDEN_SHUTIL_CALLS
                    ):
                        violations.append(f"{rel}:{node.lineno} calls shutil.{func.attr}")
                    elif func.attr in _FORBIDDEN_PATH_METHODS:
                        violations.append(f"{rel}:{node.lineno} calls .{func.attr}()")
                elif isinstance(func, ast.Name) and func.id in direct_forbidden_names:
                    violations.append(f"{rel}:{node.lineno} calls imported {func.id}()")

    assert not violations, f"Forbidden filesystem mutation call(s): {violations}"
