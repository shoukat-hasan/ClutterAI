"""Database schema upgrade bootstrap using Alembic (no alembic.ini required at runtime)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from loguru import logger
from sqlalchemy import Engine

from app.paths import resource_path

_REVISION_RE = re.compile(r'^\s*revision\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_DOWN_REVISION_RE = re.compile(
    r'^\s*down_revision\s*=\s*(?:["\']([^"\']+)["\']|None)', re.MULTILINE
)


def migrations_dir() -> Path:
    """Return the Alembic migrations directory in source or PyInstaller frozen mode."""
    return resource_path("app/db/migrations")


def find_head_revision(versions_dir: Path | None = None) -> str | None:
    """Resolve the single Alembic head revision from migration files without importing Alembic."""
    target = versions_dir if versions_dir is not None else (migrations_dir() / "versions")
    if not target.exists():
        return None
    revisions: set[str] = set()
    parents: set[str] = set()
    for py_file in target.glob("*.py"):
        try:
            text = py_file.read_text(encoding="utf-8")
        except OSError:
            return None
        rev_match = _REVISION_RE.search(text)
        if not rev_match:
            continue
        revisions.add(rev_match.group(1))
        down_match = _DOWN_REVISION_RE.search(text)
        if down_match and down_match.group(1):
            parents.add(down_match.group(1))
    heads = revisions - parents
    if len(heads) == 1:
        return next(iter(heads))
    return None


def is_db_at_head(db_path: Path, head_revision: str) -> bool:
    """Fast stdlib sqlite3 check to skip running Alembic when already at head."""
    if not db_path.exists():
        return False
    try:
        with sqlite3.connect(str(db_path), timeout=2.0) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
            return row is not None and row[0] == head_revision
    except sqlite3.Error:
        return False


def build_alembic_config(db_path: Path) -> Config:
    """Construct an Alembic Config programmatically without needing alembic.ini."""
    cfg = Config()
    script_loc = str(migrations_dir())
    # ConfigParser treats '%' as interpolation; escape it for arbitrary Windows paths.
    safe_url = f"sqlite:///{db_path}".replace("%", "%%")
    cfg.set_main_option("script_location", script_loc)
    cfg.set_main_option("sqlalchemy.url", safe_url)
    return cfg


def upgrade_database_to_head(db_path: Path) -> str | None:
    """Run Alembic upgrade head programmatically and return the resulting head revision."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    cfg = build_alembic_config(db_path)
    command.upgrade(cfg, "head")
    head = find_head_revision()
    return head


def ensure_database_ready(db_path: Path, engine: Engine) -> None:
    """Skip Alembic when already at head; otherwise run upgrade head with metadata fallback."""
    head_revision = find_head_revision()
    if head_revision is not None and is_db_at_head(db_path, head_revision):
        return
    try:
        upgrade_database_to_head(db_path)
        return
    except Exception as exc:
        logger.warning("Alembic startup upgrade skipped ({}); falling back to metadata", exc)
    from app.db.models import Base

    Base.metadata.create_all(engine)
