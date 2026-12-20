"""Application bootstrap: logging, DB schema/migrations, AppContext, fonts, theme, MainWindow."""

from __future__ import annotations

import argparse
import multiprocessing
import sys
from pathlib import Path
from types import TracebackType

from loguru import logger
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import get_db_path, get_logs_dir
from app.context import build_app_context
from app.db.bootstrap import ensure_database_ready
from app.paths import safe_print
from app.safety.recovery import CrashRecovery
from app.ui.fonts import load_bundled_fonts
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme

_WINDOW_READY = False


def _configure_logging() -> None:
    """Configure rotating file loguru sink, safe even when stdout/stderr are None."""
    logs_dir = get_logs_dir()
    logger.remove()
    logger.add(
        logs_dir / "clutterai.log",
        rotation="1 day",
        retention="7 days",
        level="INFO",
        encoding="utf-8",
    )
    if sys.stderr is not None and not getattr(sys, "frozen", False):
        logger.add(sys.stderr, level="WARNING")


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


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--selftest-out", type=str, default=None)
    args, _unknown = parser.parse_known_args(argv)
    return args


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ClutterAI desktop application and headless --selftest mode."""
    global _WINDOW_READY
    multiprocessing.freeze_support()

    args = _parse_args(sys.argv[1:] if argv is None else argv)
    if args.selftest:
        out_path = args.selftest_out
        if not out_path:
            safe_print("ERROR: --selftest requires --selftest-out <file.json>")
            return 2
        from app.selftest import run_selftest_cli

        return run_selftest_cli(out_path)

    _WINDOW_READY = False
    _configure_logging()
    _install_excepthook()

    app = QApplication(sys.argv)
    app.setApplicationName("ClutterAI")

    db_path = get_db_path()
    context = build_app_context(db_path=db_path)
    ensure_database_ready(db_path, context.engine)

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
