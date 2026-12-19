"""Integration tests for migration 0004, PlanService, cloud-only handling, and 5k scale."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.config import OUTPUT_DIR_NAME
from app.db import repositories
from app.db.engine import build_engine, build_session_factory
from app.domain.enums import ItemAction, PlanStatus
from app.domain.models import Classification, ScannedFile
from app.jobs.job_runner import JobRunner
from app.services.classification_service import ClassificationService
from app.services.extraction_service import ExtractionService
from app.services.plan_service import ALLOWED_PLAN_TRANSITIONS, PlanService, PlanStateError
from app.services.scan_service import ScanService
from app.services.settings_service import SettingsService


def _setup_all_services(tmp_path: Path):
    db_path = tmp_path / "plan_test.db"
    settings_path = tmp_path / "settings.json"
    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")

    engine = build_engine(db_path)
    session_factory = build_session_factory(engine)
    job_runner = JobRunner()
    settings_service = SettingsService(settings_path)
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
    )
    plan_service = PlanService(
        session_factory=session_factory,
        classification_service=classification_service,
    )
    return engine, session_factory, scan_service, extraction_service, classification_service, plan_service


def _hash_tree(root: Path) -> dict[Path, str]:
    hashes: dict[Path, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            hashes[p] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def test_migration_0004_and_plan_state_machine(tmp_path: Path) -> None:
    engine, session_factory, scan_service, _ex, cls_service, plan_service = _setup_all_services(
        tmp_path
    )
    tables = set(inspect(engine).get_table_names())
    assert {"organization_plans", "plan_items"}.issubset(tables)
    file_cols = {c["name"] for c in inspect(engine).get_columns("files")}
    assert "is_cloud_only" in file_cols

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ke_electricity.txt").write_text(
        "K-Electric consumer number 112233 units consumed 320 meter reading 5000 due date 12",
        encoding="utf-8",
    )
    scan_payload = scan_service.run_scan_sync(docs)
    cls_service.run_analysis_sync(scan_payload.session_id)

    # Test EVERY legal and illegal transition across PlanStatus
    all_statuses = list(PlanStatus)
    for start_status in all_statuses:
        for target_status in all_statuses:
            with session_factory() as db:
                p = repositories.create_organization_plan(db, scan_payload.session_id, total_items=1)
                p.status = start_status.value
                db.commit()
                pid = p.id

            allowed = ALLOWED_PLAN_TRANSITIONS[start_status]
            if target_status in allowed:
                plan_service.transition(pid, target_status)
                assert plan_service.get_plan(pid).status == target_status.value
            else:
                with pytest.raises(PlanStateError):
                    plan_service.transition(pid, target_status)


def test_plan_service_lifecycle_needs_review_and_zero_file_mutation(tmp_path: Path) -> None:
    _eng, session_factory, scan_service, _ex, cls_service, plan_service = _setup_all_services(
        tmp_path
    )
    docs = tmp_path / "workspace"
    (docs / "a").mkdir(parents=True)
    (docs / "b").mkdir(parents=True)

    # Two duplicates targeting same Finance/Bills/invoice.txt + two Needs Review variants
    (docs / "a" / "invoice.txt").write_text(
        "K-Electric consumer number 40012 units consumed 350 meter reading 18200 due date 15",
        encoding="utf-8",
    )
    (docs / "b" / "invoice.txt").write_text(
        "K-Electric consumer number 40099 units consumed 410 meter reading 19100 due date 18",
        encoding="utf-8",
    )
    f_nr1 = docs / "misc_1.txt"
    f_nr2 = docs / "misc_2.txt"
    f_nr1.write_text("Random unknown phrase alpha.", encoding="utf-8")
    f_nr2.write_text("Random unknown phrase beta.", encoding="utf-8")

    before_hashes = _hash_tree(docs)

    scan_payload = scan_service.run_scan_sync(docs)
    cls_service.run_analysis_sync(scan_payload.session_id)

    # Force one item to Needs_Review/Uncertain and one to Other/Needs_Review (Addendum check)
    items = cls_service.list_items(scan_payload.session_id)
    by_name = {i.filename: i for i in items}
    cls_service.set_category(by_name["misc_1.txt"].file_id, "Needs_Review", "Uncertain")
    cls_service.set_category(by_name["misc_2.txt"].file_id, "Other", "Needs_Review")

    plan1 = plan_service.build_plan(scan_payload.session_id)
    assert plan1.status == PlanStatus.AWAITING_APPROVAL.value
    assert plan1.stats.total == 4
    assert plan1.stats.will_move == 2
    assert plan1.stats.needs_review == 2
    assert plan1.stats.renamed_for_conflict == 1
    assert plan1.stats.overwritten == 0

    nr_dests = {
        Path(it.destination_path).parent
        for it in plan1.items
        if it.filename in {"misc_1.txt", "misc_2.txt"}
    }
    assert nr_dests == {docs / OUTPUT_DIR_NAME / "Needs_Review"}

    # Rebuilding cancels old active plan
    plan2 = plan_service.build_plan(scan_payload.session_id)
    assert plan_service.get_plan(plan1.id).status == PlanStatus.CANCELLED.value
    assert plan2.status == PlanStatus.AWAITING_APPROVAL.value

    # Reassign misc_1.txt to Work/Reports -> recomputes destination & updates manual classification
    nr_item = next(it for it in plan2.items if it.filename == "misc_1.txt")
    reassigned = plan_service.reassign_item(nr_item.id, "Work", "Reports")
    updated_nr = next(it for it in reassigned.items if it.id == nr_item.id)
    assert updated_nr.destination_path == str(
        docs / OUTPUT_DIR_NAME / "Work" / "Reports" / "misc_1.txt"
    )
    assert reassigned.stats.will_move == 3
    assert reassigned.stats.needs_review == 1
    assert reassigned.stats.overwritten == 0

    # Exclude & re-include
    excluded = plan_service.exclude_item(updated_nr.id)
    assert excluded.stats.skipped == 1
    assert excluded.stats.will_move == 2
    included = plan_service.include_item(updated_nr.id)
    assert included.stats.skipped == 0
    assert included.stats.will_move == 3

    # Cancel plan
    cancelled = plan_service.cancel_plan(plan2.id)
    assert cancelled.status == PlanStatus.CANCELLED.value
    assert cancelled.message == "Plan cancelled. No files were moved."

    # Prove NO user file was touched
    after_hashes = _hash_tree(docs)
    assert before_hashes == after_hashes


def test_cloud_only_file_never_opened_and_routed_to_needs_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _eng, session_factory, _scan, ex_service, cls_service, plan_service = _setup_all_services(
        tmp_path
    )
    docs = tmp_path / "onedrive_docs"
    docs.mkdir()
    cloud_file = docs / "hbl_bank_statement.pdf"
    cloud_file.write_bytes(b"%PDF-placeholder")

    # Insert cloud-only scan record directly as produced by scanner
    from datetime import datetime, timezone

    with session_factory() as db:
        sess = repositories.create_scan_session(db, str(docs))
        repositories.add_scanned_files(
            db,
            sess.id,
            [
                ScannedFile(
                    path=str(cloud_file),
                    filename="hbl_bank_statement.pdf",
                    extension=".pdf",
                    size_bytes=16,
                    modified_at=datetime.now(timezone.utc),
                    mime_type="application/pdf",
                    is_cloud_only=True,
                )
            ],
        )
        repositories.finish_scan_session(
            db, sess.id, status="completed", total_files=1, processed_files=1
        )
        db.commit()
        session_id = sess.id

    def _forbid_extract(*_args, **_kwargs):
        raise AssertionError("Extractor must never open a cloud-only file!")

    monkeypatch.setattr(ex_service._registry, "get_extractor", _forbid_extract)

    summary = cls_service.run_analysis_sync(session_id)
    assert summary.by_status["skipped"] == 1
    assert summary.by_error_code["cloud_only"] == 1

    review_items = cls_service.list_items(session_id)
    assert len(review_items) == 1
    assert review_items[0].confidence_band == "needs_review"
    assert review_items[0].reason == "Stored in OneDrive and not downloaded. ClutterAI did not open it."

    preview = ex_service.get_preview(review_items[0].file_id)
    assert preview.text_excerpt == ""
    assert preview.warning == "Stored in OneDrive and not downloaded. ClutterAI did not open it."

    plan = plan_service.build_plan(session_id)
    assert plan.items[0].action == ItemAction.NEEDS_REVIEW.value
    assert plan.items[0].destination_path == str(
        docs / OUTPUT_DIR_NAME / "Needs_Review" / "hbl_bank_statement.pdf"
    )


def test_5000_item_plan_builds_quickly(tmp_path: Path) -> None:
    _eng, session_factory, _scan, _ex, _cls, plan_service = _setup_all_services(tmp_path)
    docs = tmp_path / "bulk_5k"
    docs.mkdir()

    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    scanned = [
        ScannedFile(
            path=str(docs / f"folder_{i % 25}" / f"doc_{i}.txt"),
            filename=f"doc_{i}.txt",
            extension=".txt",
            size_bytes=128,
            modified_at=now,
            mime_type="text/plain",
        )
        for i in range(5000)
    ]
    with session_factory() as db:
        sess = repositories.create_scan_session(db, str(docs))
        repositories.add_scanned_files(db, sess.id, scanned)
        repositories.finish_scan_session(
            db, sess.id, status="completed", total_files=5000, processed_files=5000
        )
        db.flush()
        from app.db.models import ClassificationRecord

        file_rows = repositories.list_files_for_session(db, sess.id)
        db.add_all(
            [
                ClassificationRecord(
                    file_id=fr.id,
                    category="Finance" if idx % 10 != 0 else "Other",
                    subcategory="Bills" if idx % 10 != 0 else "Needs_Review",
                    document_type="Bill",
                    suggested_filename=fr.filename,
                    confidence=0.95 if idx % 10 != 0 else 0.4,
                    source="rule",
                    reason="Matched rules",
                    sensitive=False,
                    is_current=True,
                    is_reviewed=False,
                    created_at=now,
                )
                for idx, fr in enumerate(file_rows)
            ]
        )
        db.commit()
        session_id = sess.id

    t0 = time.perf_counter()
    plan = plan_service.build_plan(session_id)
    elapsed = time.perf_counter() - t0
    assert plan.stats.total == 5000
    assert plan.stats.will_move == 4500
    assert plan.stats.needs_review == 500
    assert plan.stats.overwritten == 0
    assert elapsed < 15.0, f"5,000-item plan took too long: {elapsed:.2f}s"
