"""Application bootstrap: logging, DB schema/migrations, AppContext, fonts, theme, MainWindow."""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path
from types import TracebackType

from loguru import logger
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import get_db_path, get_logs_dir
from app.context import build_app_context
from app.db.models import Base
from app.safety.recovery import CrashRecovery
from app.ui.fonts import load_bundled_fonts
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme

_WINDOW_READY = False


def _configure_logging() -> None:
    logs_dir = get_logs_dir()
    logger.remove()
    logger.add(
        logs_dir / "clutterai.log",
        rotation="1 day",
        retention="7 days",
        level="INFO",
        encoding="utf-8",
    )


def _install_excepthook() -> None:
    """Install a defensive global exception hook that logs first and never raises."""

    def _handle_exception(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        try:
            if issubclass(exc_type, KeyboardInterrupt):
                sys.__excepthook__(exc_type, exc_value, exc_tb)
                return
            logger.opt(exception=(exc_type, exc_value, exc_tb)).error(
                "Unhandled application error"
            )
            app = QApplication.instance()
            if app is not None and _WINDOW_READY:
                QMessageBox.critical(
                    None,
                    "ClutterAI",
                    f"Something went wrong: {exc_value}",
                )
        except Exception:
            pass

    sys.excepthook = _handle_exception


_REVISION_RE = re.compile(r'^\s*revision\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_DOWN_REVISION_RE = re.compile(
    r'^\s*down_revision\s*=\s*(?:["\']([^"\']+)["\']|None)', re.MULTILINE
)


def _find_head_revision(versions_dir: Path) -> str | None:
    """Resolve the single Alembic head revision from migration files without importing Alembic."""
    revisions: set[str] = set()
    parents: set[str] = set()
    for py_file in versions_dir.glob("*.py"):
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


def _is_db_at_head(db_path: Path, head_revision: str) -> bool:
    """Fast stdlib sqlite3 check to skip importing/running Alembic when already up to date."""
    if not db_path.exists():
        return False
    try:
        with sqlite3.connect(str(db_path), timeout=2.0) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
            return row is not None and row[0] == head_revision
    except sqlite3.Error:
        return False


def _ensure_database_ready(db_path: Path, engine) -> None:
    """Skip Alembic when already at head; otherwise run upgrade head (with metadata fallback)."""
    project_root = Path(__file__).resolve().parent.parent
    alembic_ini = project_root / "alembic.ini"
    versions_dir = Path(__file__).resolve().parent / "db" / "migrations" / "versions"

    head_revision = _find_head_revision(versions_dir)
    if head_revision is not None and _is_db_at_head(db_path, head_revision):
        return

    if alembic_ini.exists():
        try:
            from alembic import command
            from alembic.config import Config

            cfg = Config(str(alembic_ini))
            cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
            command.upgrade(cfg, "head")
            return
        except Exception as exc:
            logger.warning("Alembic startup upgrade skipped ({}); falling back to metadata", exc)
    Base.metadata.create_all(engine)


def main() -> int:
    """Entry point for the ClutterAI desktop application."""
    global _WINDOW_READY
    _WINDOW_READY = False
    _configure_logging()
    _install_excepthook()

    app = QApplication(sys.argv)
    app.setApplicationName("ClutterAI")

    db_path = get_db_path()
    context = build_app_context(db_path=db_path)
    _ensure_database_ready(db_path, context.engine)

    # Read-only disk crash reconciliation BEFORE constructing/showing MainWindow.
    try:
        recovery_reports = CrashRecovery(context.session_factory).reconcile_all()
        if recovery_reports:
            context.history_service.set_recovery_reports(recovery_reports)
    except Exception as exc:
        logger.warning("Startup crash recovery encountered an error: {}", exc)

    fonts = load_bundled_fonts()
    apply_theme(app, context.settings.theme, fonts=fonts)

    window = MainWindow(context)
    _WINDOW_READY = True
    window.show()

    logger.info("ClutterAI window launched")
    try:
        exit_code = app.exec()
    finally:
        _WINDOW_READY = False
    context.job_runner.wait_for_done(2000)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
