"""Headless automated self-test for source and PyInstaller frozen ClutterAI builds."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import pkgutil
import socket
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from app import __version__
from app.config import OUTPUT_DIR_NAME
from app.db.bootstrap import find_head_revision, is_db_at_head, upgrade_database_to_head
from app.paths import ENV_DATA_DIR, is_frozen, resource_path


@dataclass(frozen=True)
class CheckResult:
    """Outcome of a single self-test check."""

    name: str
    required: bool
    passed: bool
    elapsed_ms: float
    detail: dict[str, Any]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _snapshot_tree(root: Path) -> dict[str, str]:
    """Map lowercased relative POSIX path -> SHA-256 for every file under root."""
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            out[rel] = _sha256(p)
    return out


def _run_check(name: str, required: bool, fn: Callable[[], dict[str, Any]]) -> CheckResult:
    t0 = time.perf_counter()
    try:
        detail = fn()
        passed = True
    except Exception as exc:
        detail = {"error": f"{type(exc).__name__}: {exc}"}
        passed = False
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return CheckResult(
        name=name,
        required=required,
        passed=passed,
        elapsed_ms=elapsed_ms,
        detail=detail,
    )


def _create_safety_sample_files(folder: Path) -> list[Path]:
    """Generate 6 realistic small files (4 txt, 1 docx, 1 text PDF) inside folder."""
    import docx
    import pypdfium2 as pdfium  # noqa: F401 - ensure available

    folder.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    txt_samples = {
        "ke_electricity_bill.txt": (
            "K-Electric Electricity Bill\n"
            "Consumer Number: 0400099887766\n"
            "Units Consumed: 280\n"
            "Meter Reading: 15220\n"
            "Due Date: 2026-12-28\n"
            "Total Payable: PKR 11,400\n"
        ),
        "ssgc_gas_bill.txt": (
            "SSGC Sui Southern Gas Company Bill\n"
            "Gas Charges: 3200\n"
            "MMBTU: 2.1\n"
            "Meter Rent: 40\n"
            "Due Date: 2026-12-29\n"
        ),
        "hbl_statement.txt": (
            "HBL Bank Statement of Account\n"
            "Opening Balance: 50000\n"
            "Closing Balance: 84250\n"
            "IBAN: PK36HABB0000001234567890\n"
        ),
        "medical_lab_report.txt": (
            "Chughtai Lab Pathology Report\n"
            "Complete Blood Count CBC\n"
            "Hemoglobin: 14.2 g/dL\n"
            "Patient Name: Test Patient\n"
            "Doctor Referred: Dr. Test\n"
        ),
    }
    for name, content in txt_samples.items():
        p = folder / name
        p.write_text(content, encoding="utf-8")
        created.append(p)

    # 5. Generated DOCX
    docx_path = folder / "ali_resume.docx"
    doc = docx.Document()
    doc.add_heading("Ali Khan — Curriculum Vitae", level=1)
    doc.add_paragraph("Professional Summary: Software Engineer with 5 years experience.")
    doc.add_paragraph("Work Experience: Built desktop and backend systems.")
    doc.add_paragraph("Technical Skills: Python, SQL, PySide6.")
    doc.add_paragraph("References available on request.")
    doc.save(str(docx_path))
    created.append(docx_path)

    # 6. Copy the tiny bundled text PDF into the temp folder
    sample_pdf = resource_path("resources/assets/selftest_sample.pdf")
    if not sample_pdf.exists():
        raise FileNotFoundError(f"Missing bundled PDF: {sample_pdf}")
    pdf_path = folder / "selftest_invoice.pdf"
    pdf_path.write_bytes(sample_pdf.read_bytes())
    created.append(pdf_path)

    return created


def _wait_for_job(signals, timeout_s: float = 60.0) -> Any:
    """Block using a local QEventLoop until a JobRunner signal fires."""
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    outcome: dict[str, Any] = {}

    def _on_finished(payload: Any) -> None:
        outcome["status"] = "finished"
        outcome["payload"] = payload
        loop.quit()

    def _on_failed(msg: str) -> None:
        outcome["status"] = "failed"
        outcome["error"] = msg
        loop.quit()

    def _on_cancelled() -> None:
        outcome["status"] = "cancelled"
        loop.quit()

    signals.finished.connect(_on_finished)
    signals.failed.connect(_on_failed)
    signals.cancelled.connect(_on_cancelled)

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(int(timeout_s * 1000))
    loop.exec()
    timer.stop()

    if "status" not in outcome:
        raise TimeoutError(f"Job timed out after {timeout_s}s")
    if outcome["status"] == "failed":
        raise RuntimeError(f"Job failed: {outcome['error']}")
    if outcome["status"] == "cancelled":
        raise RuntimeError("Job was cancelled unexpectedly")
    return outcome["payload"]


def _import_all_app_modules() -> dict[str, Any]:
    """Import every module inside the `app` package (excluding __main__)."""
    import app as app_pkg

    imported: list[str] = []
    if is_frozen():
        # In PyInstaller builds pkgutil.iter_modules over the base package may skip
        # pure-PYZ entries unless we iterate the TOC; verify core entrypoints directly.
        modules = [
            "app.config",
            "app.paths",
            "app.context",
            "app.db.bootstrap",
            "app.db.engine",
            "app.db.models",
            "app.db.repositories",
            "app.domain.categories",
            "app.domain.enums",
            "app.domain.models",
            "app.core.scanner",
            "app.core.metadata",
            "app.core.filename",
            "app.core.rule_data",
            "app.core.rule_engine",
            "app.core.sensitive_detector",
            "app.core.classifier",
            "app.core.organizer",
            "app.ai.schemas",
            "app.ai.prompts",
            "app.ai.response_validator",
            "app.ai.cloud_gate",
            "app.ai.groq_client",
            "app.extractors.base",
            "app.extractors.registry",
            "app.extractors.pdf_extractor",
            "app.extractors.docx_extractor",
            "app.extractors.xlsx_extractor",
            "app.extractors.pptx_extractor",
            "app.extractors.image_extractor",
            "app.extractors.text_extractor",
            "app.ocr.ocr_engine",
            "app.safety.fs_ops",
            "app.safety.path_validator",
            "app.safety.conflict_resolver",
            "app.safety.operation_executor",
            "app.safety.undo_manager",
            "app.safety.recovery",
            "app.jobs.cancel",
            "app.jobs.job_runner",
            "app.services.scan_service",
            "app.services.extraction_service",
            "app.services.classification_service",
            "app.services.plan_service",
            "app.services.execution_service",
            "app.services.undo_service",
            "app.services.history_service",
            "app.services.settings_service",
            "app.ui.theme",
            "app.ui.fonts",
            "app.ui.motion",
            "app.ui.main_window",
            "app.ui.stage_bar",
            "app.ui.mode_strip",
            "app.ui.dashboard",
            "app.ui.folder_selector",
            "app.ui.scan_results",
            "app.ui.classification_review",
            "app.ui.organization_preview",
            "app.ui.execution_progress",
            "app.ui.activity_history",
            "app.ui.settings",
            "app.ui.widgets.seal",
            "app.ui.widgets.icons",
            "app.ui.widgets.scan_dial",
            "app.ui.widgets.index_tab",
            "app.ui.widgets.confidence_mark",
            "app.ui.widgets.document_row_delegate",
            "app.ui.widgets.lock_badge",
        ]
    else:
        modules = [
            mod.name
            for mod in pkgutil.walk_packages(app_pkg.__path__, prefix=f"{app_pkg.__name__}.")
            if not mod.name.endswith(".__main__")
        ]

    for mod_name in sorted(set(modules)):
        importlib.import_module(mod_name)
        imported.append(mod_name)

    return {"module_count": len(imported), "frozen": is_frozen()}


def _check_pdf_stack() -> dict[str, Any]:
    """Extract text with pypdf and render page 1 with pypdfium2 on the bundled sample PDF."""
    import pypdf
    import pypdfium2 as pdfium

    pdf_path = resource_path("resources/assets/selftest_sample.pdf")
    if not pdf_path.exists():
        raise FileNotFoundError(f"Bundled self-test PDF missing: {pdf_path}")

    reader = pypdf.PdfReader(str(pdf_path))
    text = (reader.pages[0].extract_text() or "").strip()
    if "Consumer Number" not in text or "ClutterAI Self-Test" not in text:
        raise ValueError(f"Unexpected extracted PDF text: {text!r}")

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[0]
        bitmap = page.render(scale=1.0)
        pil_image = bitmap.to_pil()
        w, h = pil_image.size
        if w <= 0 or h <= 0:
            raise ValueError(f"Invalid rendered PDF dimensions: {w}x{h}")
        page.close()
    finally:
        doc.close()

    return {
        "pdf_path": str(pdf_path),
        "text_chars": len(text),
        "rendered_size": [w, h],
    }


def _check_keyring() -> dict[str, Any]:
    """Report keyring backend usability (never fails the self-test if no backend)."""
    import keyring

    backend = keyring.get_keyring()
    return {
        "backend": f"{type(backend).__module__}.{type(backend).__name__}",
        "usable": backend.priority > 0,
        "priority": backend.priority,
    }


def _check_tesseract() -> dict[str, Any]:
    """Report Tesseract availability (never fails the self-test)."""
    from app.ocr.ocr_engine import OcrEngine

    status = OcrEngine().status()
    return {
        "found": status.found,
        "version": status.version,
        "languages": list(status.languages),
        "path": status.path,
    }


def run_selftest() -> dict[str, Any]:
    """Execute all Sprint 7 self-test checks inside an isolated temp data directory."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    network_attempts: list[str] = []
    orig_connect = socket.socket.connect
    orig_create_conn = socket.create_connection

    def _blocked_connect(self, address):  # type: ignore[no-untyped-def]
        network_attempts.append(f"connect:{address!r}")
        raise OSError("Network access is forbidden during ClutterAI self-test")

    def _blocked_create_conn(address, *args, **kwargs):  # type: ignore[no-untyped-def]
        network_attempts.append(f"create_connection:{address!r}")
        raise OSError("Network access is forbidden during ClutterAI self-test")

    socket.socket.connect = _blocked_connect  # type: ignore[method-assign]
    socket.create_connection = _blocked_create_conn  # type: ignore[assignment]

    prev_data_dir = os.environ.get(ENV_DATA_DIR)
    checks: list[CheckResult] = []
    app_created = False
    qt_app = None
    context = None

    try:
        with tempfile.TemporaryDirectory(prefix="clutterai_selftest_") as tmp_str:
            tmp_root = Path(tmp_str)
            data_root = tmp_root / "appdata"
            data_root.mkdir(parents=True, exist_ok=True)
            os.environ[ENV_DATA_DIR] = str(data_root)

            from PySide6.QtWidgets import QApplication

            qt_app = QApplication.instance()
            if qt_app is None:
                qt_app = QApplication(["ClutterAI-selftest"])
                app_created = True

            # 1. Migrations to head (programmatic Alembic Config, no alembic.ini needed)
            test_db = data_root / "clutterai.db"

            def _c1_migrations() -> dict[str, Any]:
                head = upgrade_database_to_head(test_db)
                expected = find_head_revision()
                if not expected or not is_db_at_head(test_db, expected):
                    raise RuntimeError(f"Database not at expected head {expected!r}")
                return {"head": head or expected, "db_exists": test_db.exists()}

            checks.append(_run_check("migrations_to_head", True, _c1_migrations))

            # 2. Bundled fonts load and resolve display/ui/mono family names
            def _c2_fonts() -> dict[str, Any]:
                from app.ui.fonts import load_bundled_fonts

                fonts = load_bundled_fonts()
                if not fonts.loaded_families:
                    raise RuntimeError("No bundled fonts loaded from resources/fonts")
                return {
                    "display": fonts.display,
                    "ui": fonts.body,
                    "mono": fonts.mono,
                    "loaded_count": len(fonts.loaded_families),
                }

            checks.append(_run_check("bundled_fonts", True, _c2_fonts))

            # 3. Import every app module
            checks.append(_run_check("import_all_app_modules", True, _import_all_app_modules))

            # 4. Extract text with pypdf and render with pypdfium2
            checks.append(_run_check("pdf_extract_and_render", True, _check_pdf_stack))

            # 5. Keyring backend (report only)
            checks.append(_run_check("keyring_backend", False, _check_keyring))

            # 6. Tesseract status (report only)
            checks.append(_run_check("tesseract_status", False, _check_tesseract))

            # Build isolated AppContext pointing at temp data dir
            from app.context import build_app_context
            from app.safety.recovery import CrashRecovery

            context = build_app_context(
                db_path=test_db,
                settings_path=data_root / "settings.json",
            )

            # 8. CrashRecovery on empty DB returns 0 (checked before running safety path)
            def _c8_recovery() -> dict[str, Any]:
                reports = CrashRecovery(context.session_factory).reconcile_all()
                if len(reports) != 0:
                    raise RuntimeError(f"Expected 0 recovery reports on empty DB, got {len(reports)}")
                return {"reports_count": len(reports)}

            checks.append(_run_check("crash_recovery_empty_db", True, _c8_recovery))

            # 7. SAFETY PATH: scan -> analyze -> plan -> execute -> verify SHA-256 -> undo all -> verify tree & hashes
            def _c7_safety_path() -> dict[str, Any]:
                sample_dir = tmp_root / "sample_folder"
                created_files = _create_safety_sample_files(sample_dir)
                before_tree = _snapshot_tree(sample_dir)
                before_hashes = set(before_tree.values())

                # Scan
                scan_res = context.scan_service.run_scan_sync(sample_dir)
                if scan_res.total_files != len(created_files):
                    raise RuntimeError(
                        f"Expected {len(created_files)} scanned files, got {scan_res.total_files}"
                    )

                # Extract & classify (analyze)
                analysis_res = context.classification_service.run_analysis_sync(scan_res.session_id)
                if analysis_res.total_files != len(created_files):
                    raise RuntimeError(
                        f"Expected {len(created_files)} analyzed files, got {analysis_res.total_files}"
                    )

                # Build plan
                plan = context.plan_service.build_plan(scan_res.session_id)
                if plan.stats.will_move <= 0:
                    raise RuntimeError(f"Plan has 0 movable files (status={plan.status}, stats={plan.stats})")

                # Approve & execute via ExecutionService
                exec_signals, _ = context.execution_service.approve_and_execute(plan.id)
                exec_result = _wait_for_job(exec_signals)
                op_dto = context.execution_service.get_operation(exec_result.operation_id)
                if op_dto is None or op_dto.moved_count != plan.stats.will_move:
                    raise RuntimeError(
                        f"Execution mismatch: expected {plan.stats.will_move} moved, got {op_dto}"
                    )

                # Verify every moved file's SHA-256 exists at its new destination
                after_move_tree = _snapshot_tree(sample_dir)
                if set(after_move_tree.values()) != before_hashes:
                    raise RuntimeError("Content hashes changed or file lost after execute")
                organized_dir = sample_dir / OUTPUT_DIR_NAME
                if not organized_dir.exists():
                    raise RuntimeError(f"{OUTPUT_DIR_NAME} was not created during execution")

                # Verify destination paths recorded in journal hold matching SHA-256
                for item in op_dto.items:
                    if item.status == "done":
                        dst = Path(item.destination_path)
                        if not dst.exists():
                            raise RuntimeError(f"Destination missing after move: {dst}")
                        if item.sha256_before and _sha256(dst) != item.sha256_before:
                            raise RuntimeError(f"SHA-256 mismatch at destination: {dst}")

                # Undo all via UndoService
                undo_signals, _ = context.undo_service.undo_operation(op_dto.id)
                undo_result = _wait_for_job(undo_signals)
                if undo_result.restored_count != op_dto.moved_count:
                    raise RuntimeError(
                        f"Undo mismatch: restored {undo_result.restored_count}, expected {op_dto.moved_count}"
                    )

                # Verify exact original tree and SHA-256 hashes restored
                after_undo_tree = _snapshot_tree(sample_dir)
                if after_undo_tree != before_tree:
                    raise RuntimeError(
                        f"Tree mismatch after undo: before={sorted(before_tree)}, after={sorted(after_undo_tree)}"
                    )
                if organized_dir.exists():
                    raise RuntimeError(f"{OUTPUT_DIR_NAME} still exists after full undo")

                return {
                    "files_tested": len(created_files),
                    "moved_count": op_dto.moved_count,
                    "restored_count": undo_result.restored_count,
                    "organized_dir_removed": not organized_dir.exists(),
                    "tree_matches_original": after_undo_tree == before_tree,
                }

            checks.append(_run_check("safety_path_roundtrip", True, _c7_safety_path))

            context.job_runner.wait_for_done(2000)
            context.engine.dispose()
            context = None
    finally:
        if context is not None:
            try:
                context.job_runner.wait_for_done(1000)
                context.engine.dispose()
            except Exception:
                pass
        socket.socket.connect = orig_connect  # type: ignore[method-assign]
        socket.create_connection = orig_create_conn  # type: ignore[assignment]
        if prev_data_dir is None:
            os.environ.pop(ENV_DATA_DIR, None)
        else:
            os.environ[ENV_DATA_DIR] = prev_data_dir
        if app_created and qt_app is not None:
            # Do not destroy QApplication if pytest-qt expects to manage it later.
            pass

    # 9. Confirm no network connection attempt happened during self-test
    def _c9_no_network() -> dict[str, Any]:
        if network_attempts:
            raise RuntimeError(f"Unexpected network attempts: {network_attempts}")
        return {"network_attempts": 0, "cloud_enabled": False}

    checks.append(_run_check("no_network_connections", True, _c9_no_network))

    required_failed = [c.name for c in checks if c.required and not c.passed]
    return {
        "app_version": __version__,
        "frozen": is_frozen(),
        "python": sys.version.split()[0],
        "overall_passed": len(required_failed) == 0,
        "required_failed": required_failed,
        "checks": [asdict(c) for c in checks],
    }


def write_selftest_report(report: dict[str, Any], out_path: Path) -> None:
    """Write the self-test JSON report to out_path as one UTF-8 JSON object."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def run_selftest_cli(out_path: str | Path) -> int:
    """Run self-test, write JSON to out_path, and return 0 iff all required checks pass."""
    report = run_selftest()
    write_selftest_report(report, Path(out_path))
    return 0 if report["overall_passed"] else 1
