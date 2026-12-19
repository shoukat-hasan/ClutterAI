"""Unit tests for PlanOrganizer, PathValidator, and ConflictResolver (Sprint 3)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import OUTPUT_DIR_NAME, WHOLE_DRIVE_OR_SYSTEM_MESSAGE, get_app_data_dir
from app.core.organizer import OrganizerInput, PlanOrganizer, build_destination, folder_name
from app.core.scanner import FolderScanner, ScanStats
from app.domain.categories import CATEGORY_TREE, is_needs_review_category
from app.domain.enums import ItemAction
from app.safety.conflict_resolver import ConflictResolver
from app.safety.path_validator import PathValidator, SafetyViolation
from app.services.scan_service import ScanError, ScanService
from app.jobs.job_runner import JobRunner
from app.db.engine import build_engine, build_session_factory
from app.db.models import Base


def test_folder_name_and_all_category_destinations(tmp_path: Path) -> None:
    assert folder_name("Bank Statements") == "Bank_Statements"
    assert folder_name("Tax: Docs?") == "Tax_Docs"

    for category, subcategories in CATEGORY_TREE.items():
        for sub in subcategories:
            dest = build_destination(tmp_path, category, sub, "Sample Doc.PDF")
            if is_needs_review_category(category, sub):
                assert dest == tmp_path / OUTPUT_DIR_NAME / "Needs_Review" / "Sample Doc.pdf"
            else:
                expected = tmp_path / OUTPUT_DIR_NAME / folder_name(category) / folder_name(sub) / "Sample Doc.pdf"
                assert dest == expected

    # Both Needs Review forms route to the exact same folder without a subfolder
    nr_top = build_destination(tmp_path, "Needs_Review", "Uncertain", "x.pdf")
    nr_other = build_destination(tmp_path, "Other", "Needs_Review", "x.pdf")
    assert nr_top == nr_other == tmp_path / OUTPUT_DIR_NAME / "Needs_Review" / "x.pdf"

    # Other > General routes to Other/General/
    assert (
        build_destination(tmp_path, "Other", "General", "misc.txt")
        == tmp_path / OUTPUT_DIR_NAME / "Other" / "General" / "misc.txt"
    )


def test_organizer_skips_already_organized_files(tmp_path: Path) -> None:
    organized_file = tmp_path / OUTPUT_DIR_NAME / "Finance" / "Bills" / "bill.pdf"
    organized_file.parent.mkdir(parents=True)
    organized_file.write_bytes(b"pdf")

    normal_file = tmp_path / "inbox" / "bill.pdf"
    normal_file.parent.mkdir()
    normal_file.write_bytes(b"pdf2")

    other_file = tmp_path / "inbox" / "other.pdf"
    other_file.write_bytes(b"pdf3")

    items = [
        OrganizerInput(1, str(organized_file), "Finance", "Bills", "bill.pdf"),
        OrganizerInput(2, str(normal_file), "Finance", "Bills", "bill.pdf"),
        OrganizerInput(3, str(other_file), "Finance", "Bills", "other.pdf"),
    ]
    plan_items = PlanOrganizer().build_plan(tmp_path, items)
    by_id = {p.file_id: p for p in plan_items}
    assert by_id[1].action == ItemAction.SKIP.value
    assert by_id[2].action == ItemAction.MOVE.value
    assert by_id[2].destination_path == str(
        tmp_path / OUTPUT_DIR_NAME / "Finance" / "Bills" / "bill (2).pdf"
    )
    assert by_id[3].action == ItemAction.MOVE.value
    assert by_id[3].destination_path == str(
        tmp_path / OUTPUT_DIR_NAME / "Finance" / "Bills" / "other.pdf"
    )


def test_path_validator_rules(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    src = root / "doc.pdf"
    src.write_bytes(b"hello")

    validator = PathValidator(root)
    validator.validate_source(src)
    validator.validate_destination(root / OUTPUT_DIR_NAME / "Finance" / "Bills" / "doc.pdf")

    # Traversal
    with pytest.raises(SafetyViolation):
        validator.validate_destination(root / OUTPUT_DIR_NAME / ".." / "escape.pdf")

    # Outside authorized root
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"x")
    with pytest.raises(SafetyViolation):
        validator.validate_source(outside)
    with pytest.raises(SafetyViolation):
        validator.validate_destination(tmp_path / "Finance" / "doc.pdf")

    # Protected directories
    with pytest.raises(SafetyViolation):
        validator.validate_source(Path(r"C:\Windows\System32\notepad.exe"))
    with pytest.raises(SafetyViolation):
        validator.validate_source(Path(r"C:\Program Files\something.txt"))
    with pytest.raises(SafetyViolation):
        validator.validate_source(Path(r"C:\ProgramData\something.txt"))
    with pytest.raises(SafetyViolation):
        PathValidator(Path.home())
    with pytest.raises(SafetyViolation):
        PathValidator(Path.home() / "AppData")
    with pytest.raises(SafetyViolation):
        PathValidator(get_app_data_dir())

    # Reserved Windows names & component length > 255
    with pytest.raises(SafetyViolation):
        validator.validate_destination(root / OUTPUT_DIR_NAME / "Finance" / "CON.pdf")
    with pytest.raises(SafetyViolation):
        validator.validate_destination(
            root / OUTPUT_DIR_NAME / "Finance" / ("a" * 260 + ".pdf")
        )


def test_path_validator_rejects_symlink(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    src = root / "doc.pdf"
    src.write_bytes(b"hello")
    validator = PathValidator(root)

    link_path = root / "link.pdf"
    try:
        os.symlink(src, link_path)
    except OSError:
        pytest.skip("OS does not permit unprivileged symlink creation")
    with pytest.raises(SafetyViolation):
        validator.validate_source(link_path)


def test_fake_project_yields_zero_planned_files_and_validator_rejects(tmp_path: Path) -> None:
    root = tmp_path / "Downloads"
    root.mkdir()
    proj = root / "my_web_app"
    (proj / "node_modules").mkdir(parents=True)
    (proj / "docs").mkdir(parents=True)
    (proj / "package.json").write_text('{"name": "app"}', encoding="utf-8")
    (proj / "node_modules" / "license.txt").write_text("MIT", encoding="utf-8")
    (proj / "docs" / "readme.md").write_text("# Docs", encoding="utf-8")
    (proj / "docs" / "notes.txt").write_text("notes", encoding="utf-8")

    stats = ScanStats()
    scanned = FolderScanner().scan(root, stats=stats)
    assert scanned == []
    assert stats.skipped_projects == 1

    # Defence in depth: PathValidator rejects excluded dir names & project subtrees
    validator = PathValidator(root)
    with pytest.raises(SafetyViolation):
        validator.validate_source(proj / "node_modules" / "license.txt")
    with pytest.raises(SafetyViolation):
        validator.validate_source(proj / "docs" / "readme.md")
    with pytest.raises(SafetyViolation):
        validator.validate_source(proj / "docs" / "notes.txt")

    # Excluded dir without marker file
    venv_file = root / ".venv" / "readme.txt"
    venv_file.parent.mkdir(parents=True)
    venv_file.write_text("venv", encoding="utf-8")
    with pytest.raises(SafetyViolation):
        validator.validate_source(venv_file)

    # Normal Downloads-like subfolder is accepted
    ok_file = root / "receipts" / "bill.txt"
    ok_file.parent.mkdir()
    ok_file.write_text("bill", encoding="utf-8")
    validator.validate_source(ok_file)


def test_drive_root_and_profile_root_refused(tmp_path: Path) -> None:
    engine = build_engine(tmp_path / "guard.db")
    Base.metadata.create_all(engine)
    svc = ScanService(build_session_factory(engine), JobRunner())

    if sys.platform == "win32":
        drive_root = Path(os.environ.get("SystemDrive", "C:") + "\\")
        with pytest.raises(SafetyViolation):
            PathValidator(drive_root)
        with pytest.raises(ScanError, match=WHOLE_DRIVE_OR_SYSTEM_MESSAGE):
            svc.start_scan(drive_root)

    with pytest.raises(SafetyViolation):
        PathValidator(Path.home())
    with pytest.raises(ScanError, match=WHOLE_DRIVE_OR_SYSTEM_MESSAGE):
        svc.start_scan(Path.home())

    downloads_like = tmp_path / "Downloads"
    downloads_like.mkdir()
    PathValidator(downloads_like)  # must not raise


@pytest.mark.skipif(sys.platform != "win32", reason="Windows directory junctions only")
def test_path_validator_rejects_junction_source_and_destination(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    target = tmp_path / "outside_target"
    target.mkdir()
    (target / "secret.txt").write_text("secret", encoding="utf-8")

    src_junction = root / "j_src"
    res = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(src_junction), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"mklink /J failed: {res.stdout} {res.stderr}"

    org_dir = root / OUTPUT_DIR_NAME
    org_dir.mkdir()
    dst_junction = org_dir / "j_dst"
    res2 = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(dst_junction), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res2.returncode == 0, f"mklink /J failed: {res2.stdout} {res2.stderr}"

    validator = PathValidator(root)
    with pytest.raises(SafetyViolation):
        validator.validate_source(src_junction / "secret.txt")
    with pytest.raises(SafetyViolation):
        validator.validate_destination(dst_junction / "moved.txt")

    # Remove junctions cleanly without touching target contents
    subprocess.run(["cmd", "/c", "rmdir", str(src_junction)], check=False)
    subprocess.run(["cmd", "/c", "rmdir", str(dst_junction)], check=False)


def test_conflict_resolver_deterministic_case_insensitive_and_disk(tmp_path: Path) -> None:
    out_dir = tmp_path / OUTPUT_DIR_NAME / "Finance" / "Bills"
    out_dir.mkdir(parents=True)
    # Existing file on disk (different casing)
    (out_dir / "Invoice.pdf").write_bytes(b"existing")

    resolver = ConflictResolver()
    taken: set[str] = set()

    r1 = resolver.resolve(out_dir / "invoice.pdf", taken)
    r2 = resolver.resolve(out_dir / "INVOICE.pdf", taken)
    r3 = resolver.resolve(out_dir / "invoice.pdf", taken)

    assert r1.name == "invoice (2).pdf"
    assert r2.name == "INVOICE (3).pdf"
    assert r3.name == "invoice (4).pdf"

    # Deterministic ordering across Organizer runs regardless of input list order
    f_a = tmp_path / "a_folder" / "doc.pdf"
    f_b = tmp_path / "b_folder" / "doc.pdf"
    f_a.parent.mkdir()
    f_b.parent.mkdir()
    f_a.write_bytes(b"a")
    f_b.write_bytes(b"b")

    inputs_1 = [
        OrganizerInput(1, str(f_b), "Finance", "Bills", "doc.pdf"),
        OrganizerInput(2, str(f_a), "Finance", "Bills", "doc.pdf"),
    ]
    inputs_2 = list(reversed(inputs_1))

    p1 = {it.file_id: it.destination_path for it in PlanOrganizer().build_plan(tmp_path, inputs_1)}
    p2 = {it.file_id: it.destination_path for it in PlanOrganizer().build_plan(tmp_path, inputs_2)}
    assert p1 == p2
    assert p1[2].endswith("doc.pdf")
    assert p1[1].endswith("doc (2).pdf")
