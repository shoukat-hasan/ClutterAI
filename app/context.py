"""Manual dependency injection container wiring DB, jobs, and services."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import AppSettings, get_db_path, get_settings_path
from app.db.engine import build_engine, build_session_factory
from app.jobs.job_runner import JobRunner
from app.services.classification_service import ClassificationService
from app.services.execution_service import ExecutionService
from app.services.extraction_service import ExtractionService
from app.services.history_service import HistoryService
from app.services.plan_service import PlanService
from app.services.scan_service import ScanService
from app.services.settings_service import SettingsService
from app.services.undo_service import UndoService


@dataclass
class AppContext:
    """Holds application-wide wired engine, session factory, and services."""

    settings_service: SettingsService
    engine: Engine
    session_factory: sessionmaker[Session]
    job_runner: JobRunner
    scan_service: ScanService
    extraction_service: ExtractionService
    classification_service: ClassificationService
    plan_service: PlanService
    execution_service: ExecutionService
    undo_service: UndoService
    history_service: HistoryService

    @property
    def settings(self) -> AppSettings:
        return self.settings_service.get_settings()


def build_app_context(
    *,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> AppContext:
    """Construct and wire all application dependencies."""
    engine = build_engine(db_path or get_db_path())
    session_factory = build_session_factory(engine)
    settings_service = SettingsService(
        settings_path or get_settings_path(),
        session_factory=session_factory,
    )
    job_runner = JobRunner()
    scan_service = ScanService(session_factory=session_factory, job_runner=job_runner)
    extraction_service = ExtractionService(
        session_factory=session_factory,
        job_runner=job_runner,
        settings_service=settings_service,
    )
    classification_service = ClassificationService(
        session_factory=session_factory,
        job_runner=job_runner,
        extraction_service=extraction_service,
        settings_service=settings_service,
    )
    plan_service = PlanService(
        session_factory=session_factory,
        classification_service=classification_service,
    )
    execution_service = ExecutionService(
        session_factory=session_factory,
        job_runner=job_runner,
        plan_service=plan_service,
    )
    undo_service = UndoService(
        session_factory=session_factory,
        job_runner=job_runner,
    )
    history_service = HistoryService(session_factory=session_factory)
    return AppContext(
        settings_service=settings_service,
        engine=engine,
        session_factory=session_factory,
        job_runner=job_runner,
        scan_service=scan_service,
        extraction_service=extraction_service,
        classification_service=classification_service,
        plan_service=plan_service,
        execution_service=execution_service,
        undo_service=undo_service,
        history_service=history_service,
    )
