"""Unit tests for FolderScanner and metadata extraction (Milestone 2)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.core.scanner import FolderScanner, ScanStats
from app.jobs.cancel import CancelToken


def test_scanner_nested_folders_and_metadata(tmp_path: Path) -> None:
    nested = tmp_path / "level1" / "level2"
    nested.mkdir(parents=True)

    f1 = tmp_path / "Report.PDF"
    f1.write_bytes(b"%PDF-1.4\nhello")
    f2 = nested / "notes.txt"
    f2.write_text("some notes", encoding="utf-8")

    stats = ScanStats()
    results = FolderScanner().scan(tmp_path, stats=stats)

    by_name = {item.filename: item for item in results}
    assert set(by_name.keys()) == {"Report.PDF", "notes.txt"}
    assert by_name["Report.PDF"].extension == ".pdf"
    assert by_name["Report.PDF"].size_bytes == len(b"%PDF-1.4\nhello")
    assert by_name["Report.PDF"].path == str(f1.resolve())
    assert by_name["notes.txt"].extension == ".txt"
    assert by_name["notes.txt"].mime_type == "text/plain"
    assert stats.discovered_count == 2
    assert stats.skipped_count == 0


def test_scanner_filters_unsupported_and_ignored_temp_files(tmp_path: Path) -> None:
    (tmp_path / "valid.docx").write_bytes(b"docx-content")
    (tmp_path / "archive.zip").write_bytes(b"zip-content")
    (tmp_path / "program.exe").write_bytes(b"exe-content")
    (tmp_path / "~$valid.docx").write_bytes(b"lock")
    (tmp_path / "scratch.tmp").write_bytes(b"tmp")
    (tmp_path / "Thumbs.db").write_bytes(b"db")
    (tmp_path / "desktop.ini").write_text("[.ShellClassInfo]", encoding="utf-8")

    organized = tmp_path / "ClutterAI_Organized"
    organized.mkdir()
    (organized / "already_sorted.pdf").write_bytes(b"skip-me")

    stats = ScanStats()
    results = FolderScanner().scan(tmp_path, stats=stats)

    assert [r.filename for r in results] == ["valid.docx"]
    assert stats.discovered_count == 1
    assert stats.skipped_reasons["unsupported"] == 2
    assert stats.skipped_reasons["ignored"] == 5  # 4 files + ClutterAI_Organized folder


def test_scanner_skips_inaccessible_file_gracefully(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = tmp_path / "ok.txt"
    good.write_text("ok", encoding="utf-8")
    locked = tmp_path / "locked.pdf"
    locked.write_bytes(b"locked")

    real_scandir = os.scandir

    class _LockedEntry:
        def __init__(self, inner: os.DirEntry[str]) -> None:
            self._inner = inner
            self.name = inner.name
            self.path = inner.path

        def is_symlink(self) -> bool:
            return self._inner.is_symlink()

        def is_dir(self, follow_symlinks: bool = False) -> bool:
            return self._inner.is_dir(follow_symlinks=follow_symlinks)

        def is_file(self, follow_symlinks: bool = False) -> bool:
            return self._inner.is_file(follow_symlinks=follow_symlinks)

        def stat(self, follow_symlinks: bool = False) -> os.stat_result:
            if self.name == "locked.pdf":
                raise PermissionError("Access is denied")
            return self._inner.stat(follow_symlinks=follow_symlinks)

    class _ScandirCtx:
        def __init__(self, target: Path) -> None:
            self._ctx = real_scandir(target)

        def __enter__(self):
            entries = self._ctx.__enter__()
            return [_LockedEntry(e) for e in entries]

        def __exit__(self, exc_type, exc, tb):
            return self._ctx.__exit__(exc_type, exc, tb)

    monkeypatch.setattr(os, "scandir", lambda p: _ScandirCtx(p))

    stats = ScanStats()
    results = FolderScanner().scan(tmp_path, stats=stats)

    assert [r.filename for r in results] == ["ok.txt"]
    assert stats.skipped_reasons["inaccessible"] == 1


def test_scanner_handles_1000_files(tmp_path: Path) -> None:
    for folder_idx in range(10):
        sub = tmp_path / f"sub_{folder_idx}"
        sub.mkdir()
        for file_idx in range(100):
            (sub / f"doc_{folder_idx}_{file_idx}.txt").write_text("x", encoding="utf-8")

    stats = ScanStats()
    results = FolderScanner().scan(tmp_path, stats=stats)

    assert len(results) == 1000
    assert stats.discovered_count == 1000


def test_scanner_respects_cancel_token(tmp_path: Path) -> None:
    for idx in range(50):
        (tmp_path / f"file_{idx}.txt").write_text("x", encoding="utf-8")

    token = CancelToken()
    scanner = FolderScanner()
    collected = []
    for item in scanner.iter_scan(tmp_path, cancel_token=token):
        collected.append(item)
        if len(collected) == 5:
            token.cancel()

    assert len(collected) == 5


def test_scanner_detects_cloud_only_and_keeps_generic_reparse_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    normal = tmp_path / "local.txt"
    normal.write_text("local", encoding="utf-8")
    placeholder = tmp_path / "cloud_bill.pdf"
    placeholder.write_bytes(b"%PDF-placeholder")

    # ClutterAI_Organized must still be ignored
    out = tmp_path / "ClutterAI_Organized"
    out.mkdir()
    (out / "ignored.pdf").write_bytes(b"skip")

    real_scandir = os.scandir

    class _FakeStat:
        def __init__(self, inner: os.stat_result, attrs: int) -> None:
            self._inner = inner
            self.st_file_attributes = attrs

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    class _FakeEntry:
        def __init__(self, inner: os.DirEntry[str]) -> None:
            self._inner = inner
            self.name = inner.name
            self.path = inner.path

        def is_symlink(self) -> bool:
            return False

        def is_dir(self, follow_symlinks: bool = False) -> bool:
            return self._inner.is_dir(follow_symlinks=follow_symlinks)

        def is_file(self, follow_symlinks: bool = False) -> bool:
            return self._inner.is_file(follow_symlinks=follow_symlinks)

        def stat(self, follow_symlinks: bool = False) -> _FakeStat:
            st = self._inner.stat(follow_symlinks=follow_symlinks)
            # 0x400 = REPARSE_POINT, 0x400000 = RECALL_ON_DATA_ACCESS
            if self.name == "cloud_bill.pdf":
                return _FakeStat(st, 0x400 | 0x400000)
            return _FakeStat(st, 0x400)  # generic reparse point must NOT be skipped

    class _ScandirCtx:
        def __init__(self, target: Path) -> None:
            self._ctx = real_scandir(target)

        def __enter__(self):
            return [_FakeEntry(e) for e in self._ctx.__enter__()]

        def __exit__(self, exc_type, exc, tb):
            return self._ctx.__exit__(exc_type, exc, tb)

    monkeypatch.setattr(os, "scandir", lambda p: _ScandirCtx(p))

    results = FolderScanner().scan(tmp_path)
    by_name = {r.filename: r for r in results}
    assert set(by_name.keys()) == {"local.txt", "cloud_bill.pdf"}
    assert by_name["local.txt"].is_cloud_only is False
    assert by_name["cloud_bill.pdf"].is_cloud_only is True


def test_scanner_skips_project_markers_and_excluded_dirs(tmp_path: Path) -> None:
    # Three distinct software project folders
    p1 = tmp_path / "proj_node"
    (p1 / "node_modules").mkdir(parents=True)
    (p1 / "package.json").write_text("{}", encoding="utf-8")
    (p1 / "node_modules" / "lib.txt").write_text("skip", encoding="utf-8")
    (p1 / "readme.txt").write_text("skip", encoding="utf-8")

    p2 = tmp_path / "proj_py"
    p2.mkdir()
    (p2 / "pyproject.toml").write_text("[project]", encoding="utf-8")
    (p2 / "notes.txt").write_text("skip", encoding="utf-8")

    p3 = tmp_path / "proj_dotnet"
    p3.mkdir()
    (p3 / "MyApp.sln").write_text("", encoding="utf-8")
    (p3 / "spec.txt").write_text("skip", encoding="utf-8")

    # Excluded directory without marker file
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "inside.txt").write_text("skip", encoding="utf-8")

    # One real user document outside projects
    (tmp_path / "invoice.txt").write_text("keep", encoding="utf-8")

    stats = ScanStats()
    results = FolderScanner().scan(tmp_path, stats=stats)
    assert [r.filename for r in results] == ["invoice.txt"]
    assert stats.skipped_projects == 3
