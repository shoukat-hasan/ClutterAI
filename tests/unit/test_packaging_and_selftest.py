"""Unit tests for Sprint 7 runtime paths, console-less safety, and self-test JSON shape."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app import __version__, paths
from app.main import _configure_logging
from app.selftest import run_selftest, write_selftest_report


def test_resource_path_normal_and_simulated_frozen(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert not paths.is_frozen()
    normal = paths.resource_path("resources/assets/selftest_sample.pdf")
    assert normal.exists()
    assert normal.name == "selftest_sample.pdf"

    fake_bundle = tmp_path / "meipass"
    fake_bundle.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_bundle), raising=False)
    assert paths.is_frozen()
    frozen_res = paths.resource_path("resources/assets/selftest_sample.pdf")
    assert frozen_res == fake_bundle / "resources" / "assets" / "selftest_sample.pdf"


def test_data_dir_respects_env_override(monkeypatch, tmp_path: Path) -> None:
    custom = tmp_path / "custom_data"
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(custom))
    assert paths.data_dir() == custom
    assert paths.db_path() == custom / "clutterai.db"
    assert paths.settings_path() == custom / "settings.json"
    assert paths.logs_dir() == custom / "logs"
    assert custom.exists()


def test_safe_print_and_logging_when_streams_are_none(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv(paths.ENV_DATA_DIR, str(tmp_path / "logdata"))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    paths.safe_print("windowed build test line")
    _configure_logging()
    from loguru import logger

    logger.info("Windowed sink write test")
    logger.remove()
    assert (tmp_path / "logdata" / "logs" / "clutterai.log").exists()


def test_selftest_report_shape_and_all_required_checks_pass(tmp_path: Path) -> None:
    report = run_selftest()
    out_file = tmp_path / "selftest.json"
    write_selftest_report(report, out_file)
    loaded = json.loads(out_file.read_text(encoding="utf-8"))

    assert loaded["app_version"] == __version__
    assert loaded["overall_passed"] is True
    assert loaded["required_failed"] == []

    by_name = {c["name"]: c for c in loaded["checks"]}
    expected_required = {
        "migrations_to_head",
        "bundled_fonts",
        "import_all_app_modules",
        "pdf_extract_and_render",
        "crash_recovery_empty_db",
        "safety_path_roundtrip",
        "no_network_connections",
    }
    assert expected_required.issubset(by_name.keys())
    for name in expected_required:
        chk = by_name[name]
        assert chk["required"] is True
        assert chk["passed"] is True, f"{name} failed: {chk['detail']}"
        assert isinstance(chk["elapsed_ms"], (int, float))

    safety = by_name["safety_path_roundtrip"]["detail"]
    assert safety["tree_matches_original"] is True
    assert safety["organized_dir_removed"] is True
    assert safety["moved_count"] == safety["restored_count"]
    assert safety["files_tested"] == 6

    assert by_name["crash_recovery_empty_db"]["detail"]["reports_count"] == 0
    assert by_name["no_network_connections"]["detail"]["network_attempts"] == 0
