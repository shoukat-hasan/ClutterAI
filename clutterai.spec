# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec for ClutterAI v1.0 (windowed, no console, local-first)."""

from __future__ import annotations

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()

datas: list[tuple[str, str]] = [
    (str(PROJECT_ROOT / "resources" / "fonts"), "resources/fonts"),
    (str(PROJECT_ROOT / "resources" / "icons"), "resources/icons"),
    (str(PROJECT_ROOT / "resources" / "assets"), "resources/assets"),
    (str(PROJECT_ROOT / "app" / "db" / "migrations" / "env.py"), "app/db/migrations"),
    (str(PROJECT_ROOT / "app" / "db" / "migrations" / "script.py.mako"), "app/db/migrations"),
    (str(PROJECT_ROOT / "app" / "db" / "migrations" / "versions"), "app/db/migrations/versions"),
    (str(PROJECT_ROOT / "THIRD_PARTY_LICENSES.md"), "."),
]

# Collect pypdfium2 data files & native PDFium DLL(s)
binaries: list[tuple[str, str]] = []
binaries += collect_dynamic_libs("pypdfium2")
binaries += collect_dynamic_libs("pypdfium2_raw")
datas += collect_data_files("pypdfium2")
datas += collect_data_files("pypdfium2_raw")

# Ensure python-docx / python-pptx XML templates are bundled
datas += collect_data_files("docx")
datas += collect_data_files("pptx")

hiddenimports: list[str] = [
    # Stdlib modules used dynamically by Alembic migrations (env.py)
    "logging.config",
    "configparser",
    "sqlite3",
    # Keyring Windows Credential Manager backend
    "keyring.backends.Windows",
    "win32timezone",
    # SQLAlchemy sqlite dialect & alembic runtime
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.pysqlite",
    "sqlalchemy.sql.default_comparator",
    "alembic",
    "alembic.runtime.migration",
    "alembic.operations",
    "alembic.script",
    "alembic.config",
    # Logging & config
    "loguru",
    "pydantic",
    "pydantic_settings",
    "httpx",
    # Optional Groq AI backend (off by default, opt-in)
    "app.ai.schemas",
    "app.ai.prompts",
    "app.ai.response_validator",
    "app.ai.cloud_gate",
    "app.ai.groq_client",
    # Lazy-loaded extractors & OCR
    "app.extractors.pdf_extractor",
    "app.extractors.docx_extractor",
    "app.extractors.xlsx_extractor",
    "app.extractors.pptx_extractor",
    "app.extractors.image_extractor",
    "app.extractors.text_extractor",
    "app.ocr.ocr_engine",
    "app.selftest",
    "pypdf",
    "pypdfium2",
    "pypdfium2_raw",
    "docx",
    "openpyxl",
    "pptx",
    "PIL",
    "PIL.Image",
    "pytesseract",
]
hiddenimports += collect_submodules("keyring.backends")

# Exclude dev/test tools and unused heavy Qt modules to keep bundle lean
excludes: list[str] = [
    "tests",
    "pytest",
    "pytestqt",
    "hypothesis",
    "reportlab",
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
    "scipy",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtDBus",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtUiTools",
]

icon_path = PROJECT_ROOT / "resources" / "icons" / "ClutterAI.ico"
version_file = PROJECT_ROOT / "installer" / "version_info.txt"

a = Analysis(
    [str(PROJECT_ROOT / "app" / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ClutterAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_path) if icon_path.exists() else None,
    version=str(version_file) if version_file.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ClutterAI",
)
