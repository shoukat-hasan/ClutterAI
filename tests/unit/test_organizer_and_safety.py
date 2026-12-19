"""Unit tests for PlanOrganizer, PathValidator, and ConflictResolver (Sprint 3)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config import OUTPUT_DIR_NAME, get_app_data_dir
from app.core.organizer import OrganizerInput, PlanOrganizer, build_destination, folder_name
from app.domain.categories import CATEGORY_TREE, is_needs_review_category
from app.domain.enums import ItemAction
from app.safety.conflict_resolver import ConflictResolver
from app.safety.path_validator import PathValidator, SafetyViolation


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
