"""Integration and property tests for UndoManager, CrashRecovery, resume, and Sprint 4 addendum."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from hypothesis import given, settings as hyp_settings, strategies as st

from app.config import OUTPUT_DIR_NAME
from app.context import build_app_context
from app.db import repositories
from app.db.models import Base, OperationItemRecord, OperationRecord
from app.domain.enums import OpStatus, PlanStatus
from app.domain.models import Classification
from app.jobs.cancel import CancelToken
from app.safety import fs_ops
from app.safety.operation_executor import OperationExecutor
from app.safety.recovery import BOTH_COPIES_ERROR, MISSING_FILE_ERROR, CrashRecovery
from app.safety.undo_manager import EDITED_NOTE, MISSING_DEST_ERROR, UndoManager
from app.services.classification_service import ClassificationError
from app.services.execution_service import ExecutionError
from app.services.scan_service import ScanError
from app.services.undo_service import UndoError


def _setup_executed(
    tmp_path: Path,
    spec: list[tuple[str, bytes, str, str]],
    *,
    db_name: str = "s5.db",
):
    docs = tmp_path / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    ctx = build_app_context(
        db_path=tmp_path / db_name,
        settings_path=tmp_path / "settings.json",
    )
    Base.metadata.create_all(ctx.engine)

    expected_hashes: dict[str, str] = {}
    file_paths: list[Path] = []
    for rel_path, content, _cat, _sub in spec:
        fp = docs / rel_path
        fs_ops.ensure_dir(fp.parent)
        with open(fs_ops.to_long_path(fp), "wb") as handle:
            handle.write(content)
        expected_hashes[os.path.abspath(str(fp))] = fs_ops.sha256_file(fp)
        file_paths.append(Path(os.path.abspath(str(fp))))

    scan_payload = ctx.scan_service.run_scan_sync(docs)
    with ctx.session_factory() as db:
        rows = repositories.list_files_for_session(db, scan_payload.session_id)
        by_path = {os.path.abspath(r.original_path): r for r in rows}
        for (rel_path, _content, cat, sub), fp in zip(spec, file_paths):
            fr = by_path[os.path.abspath(str(fp))]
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
                    reason="Test",
                    sensitive=False,
                ),
            )
        db.commit()

    plan = ctx.plan_service.build_plan(scan_payload.session_id)
    ctx.plan_service.transition(plan.id, PlanStatus.APPROVED)
    return ctx, docs, plan, expected_hashes


def _snapshot_tree(root: Path) -> dict[str, str]:
    snap: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            snap[rel + "/"] = "<DIR>"
        elif p.is_file():
            snap[rel] = fs_ops.sha256_file(p)
    return snap


def test_execute_then_undo_restores_exact_tree_and_removes_created_dirs(tmp_path: Path) -> None:
    spec = [
        ("inbox/bill.txt", b"bill-content", "Finance", "Bills"),
        ("nested/report.txt", b"report-content", "Work", "Reports"),
        ("ticket.txt", b"ticket-content", "Travel", "Tickets"),
    ]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    before = _snapshot_tree(docs)

    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert exec_res.status == "completed"
    assert (docs / OUTPUT_DIR_NAME).exists()

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == 3
    assert undo_res.failed_count == 0
    assert undo_res.undo_state == "undone"
    assert undo_res.removed_dirs > 0
    assert not (docs / OUTPUT_DIR_NAME).exists()
    assert _snapshot_tree(docs) == before


def test_undo_conflict_restored_beside_and_occupant_untouched(tmp_path: Path) -> None:
    spec = [("doc.txt", b"original-moved-bytes", "Finance", "Bills")]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    # Occupy original path with new user file
    (docs / "doc.txt").write_bytes(b"NEW-OCCUPANT")

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == 1
    assert undo_res.conflict_count == 1
    assert (docs / "doc.txt").read_bytes() == b"NEW-OCCUPANT"
    assert (docs / "doc (restored).txt").read_bytes() == b"original-moved-bytes"


def test_undo_recreates_deleted_original_folder(tmp_path: Path) -> None:
    spec = [("deep/sub/file.txt", b"survive", "Work", "Reports")]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    # Remove now-empty original folders
    os.rmdir(docs / "deep" / "sub")
    os.rmdir(docs / "deep")
    assert not (docs / "deep").exists()

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == 1
    assert (docs / "deep" / "sub" / "file.txt").read_bytes() == b"survive"


def test_undo_edited_file_restored_with_note_and_deleted_fails(tmp_path: Path) -> None:
    spec = [
        ("edited.txt", b"before-edit", "Finance", "Bills"),
        ("gone.txt", b"will-disappear", "Finance", "Bills"),
        ("clean.txt", b"clean-bytes", "Finance", "Bills"),
    ]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    out_dir = docs / OUTPUT_DIR_NAME / "Finance" / "Bills"
    (out_dir / "edited.txt").write_bytes(b"AFTER-USER-EDIT")
    os.remove(out_dir / "gone.txt")

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == 2
    assert undo_res.edited_count == 1
    assert undo_res.failed_count == 1
    assert (docs / "edited.txt").read_bytes() == b"AFTER-USER-EDIT"
    assert (docs / "clean.txt").read_bytes() == b"clean-bytes"

    detail = ctx.history_service.get_operation(exec_res.operation_id)
    assert detail is not None
    by_name = {Path(i.source_path).name: i for i in detail.items}
    assert by_name["edited.txt"].reversal_status == "done"
    assert EDITED_NOTE in (by_name["edited.txt"].note or "")
    assert by_name["gone.txt"].reversal_status == "failed"
    assert MISSING_DEST_ERROR in (by_name["gone.txt"].note or "")


def test_undo_keeps_created_folder_if_user_added_file(tmp_path: Path) -> None:
    spec = [("a.txt", b"a", "Finance", "Bills")]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    bills_dir = docs / OUTPUT_DIR_NAME / "Finance" / "Bills"
    user_file = bills_dir / "user_added.txt"
    user_file.write_bytes(b"mine")

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == 1
    assert (docs / "a.txt").read_bytes() == b"a"
    assert user_file.read_bytes() == b"mine"
    assert bills_dir.is_dir()


def test_double_undo_selected_items_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [(f"f_{i}.txt", f"payload-{i}".encode(), "Finance", "Bills") for i in range(4)]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    detail = ctx.history_service.get_operation(exec_res.operation_id)
    assert detail is not None
    first_id = detail.items[0].id

    # Undo one selected item only
    res_one = UndoManager(ctx.session_factory).undo(exec_res.operation_id, item_ids={first_id})
    assert res_one.restored_count == 1
    assert res_one.undo_state == "partially_undone"

    # Re-running undo on the same item does nothing (no double undo)
    res_dup = UndoManager(ctx.session_factory).undo(exec_res.operation_id, item_ids={first_id})
    assert res_dup.restored_count == 0
    assert res_dup.failed_count == 0

    # Cancel remaining undo after 1 file
    token = CancelToken()
    real_move = fs_ops.move_file
    calls = {"n": 0}

    def _cancel_after_one(src, dst):
        out = real_move(src, dst)
        calls["n"] += 1
        if calls["n"] == 1:
            token.cancel()
        return out

    monkeypatch.setattr(fs_ops, "move_file", _cancel_after_one)
    res_cancel = UndoManager(ctx.session_factory).undo(exec_res.operation_id, cancel_token=token)
    assert res_cancel.cancelled is True
    assert res_cancel.restored_count == 1
    assert res_cancel.remaining_eligible == 2
    assert res_cancel.undo_state == "partially_undone"


def test_addendum_created_dirs_persisted_immediately_on_crash_and_cleaned_by_undo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [
        ("f1.txt", b"one", "Finance", "Bills"),
        ("f2.txt", b"two", "Work", "Reports"),
    ]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)

    real_move = fs_ops.move_file
    calls = {"n": 0}

    def _crash_on_second(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise SystemExit(1)
        return real_move(src, dst)

    monkeypatch.setattr(fs_ops, "move_file", _crash_on_second)
    with pytest.raises(SystemExit):
        OperationExecutor(ctx.session_factory).execute(plan.id)

    # created_dirs_json MUST already contain both Finance/Bills and Work/Reports dirs
    with ctx.session_factory() as db:
        op_row = db.query(OperationRecord).first()
        assert op_row is not None
        assert op_row.status == "executing"
        created = json.loads(op_row.created_dirs_json)
        assert any("Bills" in d for d in created)
        assert any("Reports" in d for d in created)
        op_id = op_row.id

    # Recover crashed operation, then undo — all empty created folders removed and nothing else!
    monkeypatch.setattr(fs_ops, "move_file", real_move)
    reports = CrashRecovery(ctx.session_factory).reconcile_all()
    assert len(reports) == 1
    assert reports[0].moved_count == 1
    assert reports[0].not_touched_count == 1

    undo_res = UndoManager(ctx.session_factory).undo(op_id)
    assert undo_res.restored_count == 1
    assert not (docs / OUTPUT_DIR_NAME).exists()
    assert (docs / "f1.txt").read_bytes() == b"one"
    assert (docs / "f2.txt").read_bytes() == b"two"


def test_recovery_matrix_all_four_states_for_pending_and_in_progress(tmp_path: Path) -> None:
    spec = [
        ("p_src.txt", b"ps", "Finance", "Bills"),
        ("p_dst.txt", b"pd", "Finance", "Bills"),
        ("p_both.txt", b"pb", "Finance", "Bills"),
        ("p_none.txt", b"pn", "Finance", "Bills"),
        ("i_src.txt", b"is", "Finance", "Bills"),
        ("i_dst.txt", b"id", "Finance", "Bills"),
        ("i_both.txt", b"ib", "Finance", "Bills"),
        ("i_none.txt", b"in", "Finance", "Bills"),
    ]
    ctx, docs, plan, hashes = _setup_executed(tmp_path, spec)
    out_dir = docs / OUTPUT_DIR_NAME / "Finance" / "Bills"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Set up the 4 physical disk states
    for prefix in ("p", "i"):
        # src only: leave untouched
        # dst only: move to dst manually
        os.rename(docs / f"{prefix}_dst.txt", out_dir / f"{prefix}_dst.txt")
        # both: copy to dst
        (out_dir / f"{prefix}_both.txt").write_bytes(
            (docs / f"{prefix}_both.txt").read_bytes()
        )
        # neither: remove src
        os.remove(docs / f"{prefix}_none.txt")

    with ctx.session_factory() as db:
        plan_row = repositories.get_organization_plan(db, plan.id)
        plan_row.status = PlanStatus.EXECUTING.value
        op_row = repositories.create_operation(db, plan.id, "1.0.0")
        move_pairs = repositories.list_move_plan_items_joined(db, plan.id)
        for pi, fr in move_pairs:
            name = Path(fr.original_path).name
            status = "pending" if name.startswith("p_") else "in_progress"
            db.add(
                OperationItemRecord(
                    operation_id=op_row.id,
                    plan_item_id=pi.id,
                    source_path=fr.original_path,
                    destination_path=pi.destination_path,
                    sha256_before=hashes[os.path.abspath(fr.original_path)],
                    size_bytes=fr.size_bytes,
                    status=status,
                )
            )
        db.commit()
        op_id = op_row.id

    reports = CrashRecovery(ctx.session_factory).reconcile_all()
    assert len(reports) == 1
    assert reports[0].moved_count == 2
    assert reports[0].not_touched_count == 2
    assert reports[0].failed_count == 4

    with ctx.session_factory() as db:
        items = repositories.list_operation_items(db, op_id)
        by_name = {Path(i.source_path).name: i for i in items}
        for prefix in ("p", "i"):
            assert by_name[f"{prefix}_src.txt"].status == "pending"
            assert by_name[f"{prefix}_dst.txt"].status == "done"
            assert by_name[f"{prefix}_both.txt"].status == "failed"
            assert by_name[f"{prefix}_both.txt"].error_message == BOTH_COPIES_ERROR
            assert by_name[f"{prefix}_none.txt"].status == "failed"
            assert by_name[f"{prefix}_none.txt"].error_message == MISSING_FILE_ERROR
            # Ensure neither copy in "both" was deleted!
            assert (docs / f"{prefix}_both.txt").exists()
            assert (out_dir / f"{prefix}_both.txt").exists()


def test_resume_after_crash_and_recovery_of_interrupted_undo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = [(f"r_{i}.txt", f"res-{i}".encode(), "Finance", "Bills") for i in range(5)]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)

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

    monkeypatch.setattr(fs_ops, "move_file", real_move)
    reports = CrashRecovery(ctx.session_factory).reconcile_all()
    assert len(reports) == 1
    op_id = reports[0].operation_id

    resumed = OperationExecutor(ctx.session_factory).resume(op_id)
    assert resumed.status == "completed"
    assert resumed.moved_count == 5

    # Now crash mid-undo and verify CrashRecovery reconciles reversal_status='in_progress'
    u_calls = {"n": 0}

    def _undo_crash(src, dst):
        u_calls["n"] += 1
        if u_calls["n"] == 2:
            raise SystemExit(1)
        return real_move(src, dst)

    monkeypatch.setattr(fs_ops, "move_file", _undo_crash)
    with pytest.raises(SystemExit):
        UndoManager(ctx.session_factory).undo(op_id)

    monkeypatch.setattr(fs_ops, "move_file", real_move)
    undo_reports = CrashRecovery(ctx.session_factory).reconcile_all()
    assert len(undo_reports) == 1
    assert undo_reports[0].kind == "undo"
    assert undo_reports[0].moved_count == 1
    assert undo_reports[0].not_touched_count == 4

    final_undo = UndoManager(ctx.session_factory).undo(op_id)
    assert final_undo.restored_count == 4
    assert final_undo.undo_state == "undone"
    assert not (docs / OUTPUT_DIR_NAME).exists()


def test_shared_write_guard_blocks_concurrent_undo_and_scan(tmp_path: Path) -> None:
    spec = [("g.txt", b"guard", "Finance", "Bills")]
    ctx, docs, plan, _ = _setup_executed(tmp_path, spec)
    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)

    ctx.job_runner.set_stage_guard("undo", True)
    try:
        with pytest.raises(ExecutionError):
            ctx.execution_service.resume(exec_res.operation_id)
        with pytest.raises(ScanError):
            ctx.scan_service.start_scan(docs)
        with pytest.raises(ClassificationError):
            ctx.classification_service.analyze_session(plan.scan_session_id)
        with pytest.raises(UndoError):
            ctx.undo_service.undo_operation(exec_res.operation_id)
    finally:
        ctx.job_runner.set_stage_guard("undo", False)


@hyp_settings(max_examples=10, deadline=None)
@given(
    files=st.lists(
        st.tuples(
            st.sampled_from(["a", "b", "sub/a", "sub/c"]),
            st.binary(min_size=1, max_size=64),
            st.sampled_from([("Finance", "Bills"), ("Work", "Reports"), ("Travel", "Tickets")]),
        ),
        min_size=1,
        max_size=10,
    )
)
def test_property_execute_then_undo_restores_exact_original_tree(
    tmp_path_factory: pytest.TempPathFactory, files
) -> None:
    case_dir = tmp_path_factory.mktemp("hyp_undo")
    spec = []
    for idx, (base, data, (cat, sub)) in enumerate(files):
        spec.append((f"{base}_{idx}.txt", data, cat, sub))

    ctx, docs, plan, _ = _setup_executed(case_dir, spec)
    before = _snapshot_tree(docs)

    exec_res = OperationExecutor(ctx.session_factory).execute(plan.id)
    assert exec_res.moved_count == len(spec)

    undo_res = UndoManager(ctx.session_factory).undo(exec_res.operation_id)
    assert undo_res.restored_count == len(spec)
    assert undo_res.failed_count == 0
    assert _snapshot_tree(docs) == before
