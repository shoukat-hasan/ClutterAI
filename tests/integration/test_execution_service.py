"""Thorough integration and property tests for safe execution and journaling (Sprint 4 M5)."""

from __future__ import annotations

import ctypes
import errno
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from hypothesis import given, settings as hyp_settings, strategies as st
from sqlalchemy import inspect

from app.config import OUTPUT_DIR_NAME
from app.context import build_app_context
from app.db import repositories
from app.db.models import Base, FileRecord, OperationItemRecord, OperationRecord, PlanItemRecord
from app.domain.enums import ItemAction, OpStatus, PlanStatus
from app.domain.models import Classification, ScannedFile
from app.jobs.cancel import CancelToken
from app.safety import fs_ops
from app.safety.operation_executor import OperationExecutor, UnapprovedPlanError
from app.safety.path_validator import SafetyViolation
from app.services.classification_service import ClassificationError
from app.services.scan_service import ScanError


def _alembic_config(db_path: Path) -> Config:
    project_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(project_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(project_root / "app" / "db" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def _make_approved_plan(
    tmp_path: Path,
    files_spec: list[tuple[str, bytes, str, str]],
    *,
    db_name: str = "exec.db",
):
    """Create real files under tmp_path/docs, scan, classify, build and approve a plan."""
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)

    ctx = build_app_context(
        db_path=tmp_path / db_name,
        settings_path=tmp_path / "settings.json",
    )
    Base.metadata.create_all(ctx.engine)

    expected_hashes: dict[str, str] = {}
    file_paths: list[Path] = []
    for rel_path, content, _cat, _sub in files_spec:
        fp = docs / rel_path
        fs_ops.ensure_dir(fp.parent)
        with open(fs_ops.to_long_path(fp), "wb") as handle:
            handle.write(content)
        expected_hashes[os.path.abspath(str(fp))] = fs_ops.sha256_file(fp)
        file_paths.append(Path(os.path.abspath(str(fp))))

    scan_payload = ctx.scan_service.run_scan_sync(docs)
    with ctx.session_factory() as db:
        rows = repositories.list_files_for_session(db, scan_payload.session_id)
        by_path = {Path(r.original_path).resolve(): r for r in rows}
        for (rel_path, _content, cat, sub), fp in zip(files_spec, file_paths):
            fr = by_path[fp]
            repositories.insert_classification(
                db,
                fr.id,
                Classification(
                    category=cat,
                    subcategory=sub,
                    document_type="Document",
                    suggested_filename=Path(rel_path).name,
                    confidence=0.95,
                    source="rule",
                    reason="Test fixture",
                    sensitive=False,
                ),
            )
        db.commit()

    plan = ctx.plan_service.build_plan(scan_payload.session_id)
    ctx.plan_service.transition(plan.id, PlanStatus.APPROVED)
    return ctx, docs, plan, expected_hashes


def test_migration_0005_operations_and_skipped_projects(tmp_path: Path) -> None:
    db_path = tmp_path / "mig5.db"
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "head")

    ctx = build_app_context(db_path=db_path, settings_path=tmp_path / "settings.json")
    insp = inspect(ctx.engine)
    tables = set(insp.get_table_names())
    assert "operations" in tables
    assert "operation_items" in tables

    scan_cols = {c["name"] for c in insp.get_columns("scan_sessions")}
    assert "skipped_projects" in scan_cols

    op_cols = {c["name"] for c in insp.get_columns("operations")}
    assert {
        "id",
        "plan_id",
        "status",
        "started_at",
        "finished_at",
        "app_version",
        "created_dirs_json",
    }.issubset(op_cols)

    item_cols = {c["name"] for c in insp.get_columns("operation_items")}
    assert {
        "id",
        "operation_id",
        "plan_item_id",
        "source_path",
        "destination_path",
        "sha256_before",
        "size_bytes",
        "status",
        "error_message",
        "reversal_status",
        "executed_at",
        "reversed_at",
    }.issubset(item_cols)

    indexes = {idx["name"] for idx in insp.get_indexes("operation_items")}
    assert "ix_operation_items_operation_id" in indexes
    assert "ix_operation_items_status" in indexes

    command.downgrade(cfg, "0004_plans_and_cloud_only")
    insp_after = inspect(ctx.engine)
    assert "operations" not in set(insp_after.get_table_names())
    command.upgrade(cfg, "head")


def test_execute_50_file_plan_across_categories(tmp_path: Path) -> None:
    cats = [
        ("Finance", "Bills"),
        ("Work", "Reports"),
        ("Education", "Transcripts"),
        ("Legal", "Contracts"),
        ("Travel", "Tickets"),
    ]
    spec = [
        (f"sub_{i % 5}/doc_{i:02d}.txt", f"content-{i}-payload".encode("utf-8"), *cats[i % 5])
        for i in range(50)
    ]
    ctx, docs, plan, expected_hashes = _make_approved_plan(tmp_path, spec)

    result = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert result.status == "completed"
    assert result.moved_count == 50
    assert result.failed_count == 0
    assert result.not_started_count == 0

    op = ctx.execution_service.get_operation(result.operation_id)
    assert op is not None
    assert op.status == "completed"
    assert len(op.items) == 50
    assert len(op.created_dirs) > 0

    for item in op.items:
        assert item.status == OpStatus.DONE.value
        assert item.executed_at is not None
        assert not Path(item.source_path).exists()
        dst = Path(item.destination_path)
        assert dst.exists()
        assert str(dst).startswith(str(docs / OUTPUT_DIR_NAME))
        expected = expected_hashes[item.source_path]
        assert item.sha256_before == expected
        assert fs_ops.sha256_file(dst) == expected

    updated_plan = ctx.plan_service.get_plan(plan.id)
    assert updated_plan.status == PlanStatus.COMPLETED.value


def test_preexisting_destination_gets_suffix_and_race_fails_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [
        ("a.txt", b"new-a-bytes", "Finance", "Bills"),
        ("b.txt", b"new-b-bytes", "Finance", "Bills"),
    ]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)
    out_dir = docs / OUTPUT_DIR_NAME / "Finance" / "Bills"
    out_dir.mkdir(parents=True, exist_ok=True)
    existing_a = out_dir / "a.txt"
    existing_a.write_bytes(b"ORIGINAL-EXISTING-A")

    real_move = fs_ops.move_file

    def _race_move(src, dst):
        if Path(src).name == "b.txt":
            # Simulate destination appearing right after validation
            Path(dst).write_bytes(b"RACE-WINNER")
        return real_move(src, dst)

    monkeypatch.setattr(fs_ops, "move_file", _race_move)

    result = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert result.status == "partially_completed"
    assert result.moved_count == 1
    assert result.failed_count == 1

    # Existing file untouched; moved a.txt got suffix (2)
    assert existing_a.read_bytes() == b"ORIGINAL-EXISTING-A"
    assert (out_dir / "a (2).txt").read_bytes() == b"new-a-bytes"
    assert not (docs / "a.txt").exists()

    # Race victim source intact; race winner untouched
    assert (docs / "b.txt").read_bytes() == b"new-b-bytes"
    assert (out_dir / "b.txt").read_bytes() == b"RACE-WINNER"


def test_source_modified_and_deleted_fail_individually(tmp_path: Path) -> None:
    spec = [
        ("changed.txt", b"short", "Finance", "Bills"),
        ("deleted.txt", b"gone-soon", "Finance", "Bills"),
        ("good.txt", b"stays-good", "Finance", "Bills"),
    ]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    (docs / "changed.txt").write_bytes(b"modified-much-longer-content")
    os.remove(docs / "deleted.txt")

    result = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert result.status == "partially_completed"
    assert result.moved_count == 1
    assert result.failed_count == 2

    op = ctx.execution_service.get_operation(result.operation_id)
    assert op is not None
    by_name = {Path(it.source_path).name: it for it in op.items}
    assert by_name["changed.txt"].status == OpStatus.FAILED.value
    assert "changed since the scan" in (by_name["changed.txt"].error_message or "")
    assert (docs / "changed.txt").exists()
    assert by_name["deleted.txt"].status == OpStatus.FAILED.value
    assert by_name["good.txt"].status == OpStatus.DONE.value
    assert (docs / OUTPUT_DIR_NAME / "Finance" / "Bills" / "good.txt").read_bytes() == b"stays-good"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows exclusive share lock test")
def test_locked_file_fails_and_others_continue(tmp_path: Path) -> None:
    spec = [
        ("locked.txt", b"locked-bytes", "Finance", "Bills"),
        ("ok.txt", b"ok-bytes", "Finance", "Bills"),
    ]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    GENERIC_READ = 0x80000000
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = ctypes.c_void_p

    # Open with dwShareMode=0 (exclusive lock)
    handle = kernel32.CreateFileW(
        str(docs / "locked.txt"),
        GENERIC_READ,
        0,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    assert handle not in (None, 0, INVALID_HANDLE_VALUE)
    try:
        result = OperationExecutor(ctx.session_factory).execute(plan.id)
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))

    assert result.status == "partially_completed"
    assert result.moved_count == 1
    assert result.failed_count == 1
    assert (docs / "locked.txt").read_bytes() == b"locked-bytes"
    assert (docs / OUTPUT_DIR_NAME / "Finance" / "Bills" / "ok.txt").read_bytes() == b"ok-bytes"


def test_cancel_in_middle_marks_remaining_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [(f"f_{i:02d}.txt", f"data-{i}".encode(), "Finance", "Bills") for i in range(10)]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    token = CancelToken()
    real_move = fs_ops.move_file
    count = {"n": 0}

    def _cancel_after_three(src, dst):
        res = real_move(src, dst)
        count["n"] += 1
        if count["n"] == 3:
            token.cancel()
        return res

    monkeypatch.setattr(fs_ops, "move_file", _cancel_after_three)

    result = OperationExecutor(ctx.session_factory).execute(plan.id, cancel_token=token)
    assert result.cancelled is True
    assert result.status == "partially_completed"
    assert result.moved_count == 3
    assert result.not_started_count == 7
    assert result.failed_count == 0

    op = ctx.execution_service.get_operation(result.operation_id)
    assert op is not None
    done_items = [i for i in op.items if i.status == OpStatus.DONE.value]
    not_started = [i for i in op.items if i.status == OpStatus.NOT_STARTED.value]
    assert len(done_items) == 3
    assert len(not_started) == 7
    for ns in not_started:
        assert Path(ns.source_path).exists()
        assert not Path(ns.destination_path).exists()
    assert ctx.plan_service.get_plan(plan.id).status == PlanStatus.PARTIALLY_COMPLETED.value


def test_unapproved_plan_and_forged_item_rejected_before_any_move(tmp_path: Path) -> None:
    spec = [("ok.txt", b"untouched", "Finance", "Bills")]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    # Reset plan back to awaiting_approval
    with ctx.session_factory() as db:
        p = repositories.get_organization_plan(db, plan.id)
        p.status = PlanStatus.AWAITING_APPROVAL.value
        db.commit()

    with pytest.raises(UnapprovedPlanError):
        OperationExecutor(ctx.session_factory).execute(plan.id)
    assert (docs / "ok.txt").exists()

    # Forged destination outside root on an approved plan
    outside = tmp_path / "escape.txt"
    with ctx.session_factory() as db:
        p = repositories.get_organization_plan(db, plan.id)
        p.status = PlanStatus.APPROVED.value
        pi = db.query(PlanItemRecord).filter_by(plan_id=plan.id).first()
        pi.destination_path = str(outside)
        db.commit()

    with pytest.raises(SafetyViolation):
        OperationExecutor(ctx.session_factory).execute(plan.id)
    assert (docs / "ok.txt").exists()
    assert not outside.exists()


def test_cross_volume_copy_verify_remove_and_failure_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst_dir" / "src.txt"
    dst.parent.mkdir()
    src.write_bytes(b"cross-volume-payload-12345")
    expected_hash = fs_ops.sha256_file(src)

    real_rename = os.rename

    def _exdev_on_cross_move(a, b):
        if Path(a).resolve() == src.resolve():
            raise OSError(errno.EXDEV, "Cross-device link")
        return real_rename(a, b)

    monkeypatch.setattr(os, "rename", _exdev_on_cross_move)
    res = fs_ops.move_file(src, dst)
    assert res.cross_volume is True
    assert not src.exists()
    assert fs_ops.sha256_file(dst) == expected_hash
    assert list(dst.parent.glob(".clutterai_tmp_*")) == []

    # Simulate verification failure during cross-volume copy
    src2 = tmp_path / "src2.txt"
    dst2 = tmp_path / "dst_dir" / "src2.txt"
    src2.write_bytes(b"keep-me-intact")

    def _exdev_on_src2(a, b):
        if Path(a).resolve() == src2.resolve():
            raise OSError(errno.EXDEV, "Cross-device link")
        return real_rename(a, b)

    monkeypatch.setattr(os, "rename", _exdev_on_src2)
    monkeypatch.setattr(
        fs_ops,
        "sha256_file",
        lambda p, chunk=1024 * 1024: "badhash" if ".clutterai_tmp_" in str(p) else "goodhash",
    )
    with pytest.raises(OSError, match="verification failed"):
        fs_ops.move_file(src2, dst2)
    assert src2.read_bytes() == b"keep-me-intact"
    assert not dst2.exists()
    assert list(dst2.parent.glob(".clutterai_tmp_*")) == []


def test_simulated_crash_leaves_journal_consistent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [(f"c_{i}.txt", f"crash-{i}".encode(), "Finance", "Bills") for i in range(5)]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    real_move = fs_ops.move_file
    calls = {"n": 0}

    def _crash_on_third(src, dst):
        calls["n"] += 1
        if calls["n"] == 3:
            raise SystemExit(1)
        return real_move(src, dst)

    monkeypatch.setattr(fs_ops, "move_file", _crash_on_third)
    with pytest.raises(SystemExit):
        OperationExecutor(ctx.session_factory).execute(plan.id)

    with ctx.session_factory() as db:
        ops = db.query(OperationRecord).all()
        assert len(ops) == 1
        items = (
            db.query(OperationItemRecord)
            .filter_by(operation_id=ops[0].id)
            .order_by(OperationItemRecord.id.asc())
            .all()
        )
        statuses = [it.status for it in items]
        assert statuses == ["done", "done", "in_progress", "pending", "pending"]


def test_unicode_names_and_long_path_over_259(tmp_path: Path) -> None:
    # Build nested folder path so absolute path exceeds 259 characters on Windows
    deep_rel = "/".join(["d" * 40 for _ in range(6)])
    spec = [
        ("رسید_بجلی_دسمبر.txt", "urdu-content".encode("utf-8"), "Finance", "Bills"),
        ("invoice 📄 2026 final.txt", b"emoji-space", "Finance", "Bills"),
        (f"{deep_rel}/long_file_name.txt", b"very-long-path-bytes", "Work", "Reports"),
    ]
    ctx, docs, plan, expected_hashes = _make_approved_plan(tmp_path, spec)

    # Confirm the long path actually exceeds 259 chars
    long_src = docs / deep_rel / "long_file_name.txt"
    assert len(os.path.abspath(str(long_src))) > 259

    result = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert result.status == "completed"
    assert result.moved_count == 3

    op = ctx.execution_service.get_operation(result.operation_id)
    assert op is not None
    for item in op.items:
        assert item.status == OpStatus.DONE.value
        assert not os.path.lexists(fs_ops.to_long_path(item.source_path))
        assert os.path.lexists(fs_ops.to_long_path(item.destination_path))
        assert fs_ops.sha256_file(item.destination_path) == expected_hashes[item.source_path]


@hyp_settings(max_examples=12, deadline=None)
@given(
    files=st.lists(
        st.tuples(
            st.sampled_from(["a", "b", "c", "sub/a", "sub/d"]),
            st.binary(min_size=1, max_size=64),
            st.sampled_from([("Finance", "Bills"), ("Work", "Reports"), ("Travel", "Tickets")]),
        ),
        min_size=1,
        max_size=12,
    )
)
def test_property_hashes_count_and_boundaries_preserved(
    tmp_path_factory: pytest.TempPathFactory, files
) -> None:
    case_dir = tmp_path_factory.mktemp("hyp")
    spec = []
    seen_rel: set[str] = set()
    for idx, (base, data, (cat, sub)) in enumerate(files):
        rel = f"{base}_{idx}.txt"
        while rel in seen_rel:
            rel = f"{base}_{idx}_x.txt"
        seen_rel.add(rel)
        spec.append((rel, data, cat, sub))

    ctx, docs, plan, expected_hashes = _make_approved_plan(case_dir, spec)
    expected_hash_multiset = sorted(expected_hashes.values())

    result = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert result.moved_count == len(spec)
    assert result.failed_count == 0

    org_root = docs / OUTPUT_DIR_NAME
    actual_files = [p for p in org_root.rglob("*") if p.is_file()]
    assert len(actual_files) == len(spec)
    actual_hash_multiset = sorted(fs_ops.sha256_file(p) for p in actual_files)
    assert actual_hash_multiset == expected_hash_multiset
    for p in actual_files:
        assert str(p.resolve()).startswith(str(org_root.resolve()))


def test_global_guard_blocks_scan_and_analysis_while_executing(tmp_path: Path) -> None:
    spec = [("x.txt", b"guard", "Finance", "Bills")]
    ctx, docs, plan, _ = _make_approved_plan(tmp_path, spec)

    ctx.job_runner.set_stage_guard("execute", True)
    try:
        assert ctx.execution_service.is_executing is True
        with pytest.raises(ScanError):
            ctx.scan_service.start_scan(docs)
        with pytest.raises(ClassificationError):
            ctx.classification_service.analyze_session(plan.scan_session_id)
    finally:
        ctx.job_runner.set_stage_guard("execute", False)
