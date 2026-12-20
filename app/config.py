"""Application configuration, paths, thresholds, supported extensions, and ignored patterns."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from app import __version__
from app.paths import (
    data_dir as _data_dir,
    db_path as _db_path,
    logs_dir as _logs_dir,
    resource_path as _resource_path,
    settings_path as _settings_path,
)

APP_NAME = "ClutterAI"
APP_VERSION = __version__
OUTPUT_DIR_NAME = "ClutterAI_Organized"
ORGANIZED_DIR_NAME = OUTPUT_DIR_NAME

MAX_HASH_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB cap for pre-move SHA-256

# Directory names the scanner and PathValidator never descend into (lowercase comparison)
SYSTEM_EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        "$recycle.bin",
        "system volume information",
        "appdata",
    }
)

PROJECT_EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "site-packages",
        ".tox",
        ".idea",
        ".vscode",
        ".next",
        ".gradle",
    }
)

EXCLUDED_DIR_NAMES: frozenset[str] = SYSTEM_EXCLUDED_DIR_NAMES | PROJECT_EXCLUDED_DIR_NAMES

# Files indicating a software project root (lowercase exact names)
PROJECT_MARKER_FILES: frozenset[str] = frozenset(
    {
        "package.json",
        "pyproject.toml",
        "requirements.txt",
        "setup.py",
        "pom.xml",
        "build.gradle",
        "pubspec.yaml",
        "cargo.toml",
        "go.mod",
        "composer.json",
    }
)

# Glob patterns indicating a software project root (lowercase)
PROJECT_MARKER_GLOBS: tuple[str, ...] = ("*.sln", "*.csproj")

WHOLE_DRIVE_OR_SYSTEM_MESSAGE = (
    "Choose a specific folder, like Downloads or Documents, not a whole drive or a system folder."
)

# Confidence bands (Architecture.md section 8)
CONFIDENCE_HIGH_THRESHOLD = 0.90
CONFIDENCE_REVIEW_THRESHOLD = 0.70

# AI excerpt & concurrency limits (Architecture.md sections 7 & 8)
DEFAULT_EXCERPT_CHARS = 2000
MAX_EXTRACTION_WORKERS = 4
MAX_OCR_CONCURRENT = 2
MAX_GROQ_CONCURRENT = 2
GROQ_TIMEOUT_SECONDS = 20.0
GROQ_MAX_RETRIES = 3
# llama-3.3-70b-versatile was deprecated/shutdown on Groq (Aug 16, 2026).
# Active production replacement per https://console.groq.com/docs/models:
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"

# Default sensitive subcategories kept strictly local when cloud checking is enabled.
DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES: tuple[str, ...] = (
    "Bank Statements",
    "Identity Documents",
    "Tax Documents",
    "Medical Reports",
    "Prescriptions",
    "Lab Reports",
)

# Extraction & OCR limits (Sprint 2A)
MAX_TEXT_CHARS = 20000
MAX_PDF_TEXT_PAGES = 10
MAX_OCR_PAGES_PER_PDF = 3
OCR_RENDER_SCALE = 3.0
OCR_TIMEOUT_S = 30
MIN_TEXT_CHARS_PER_PAGE = 25
MIN_OCR_CHARS = 20

MAX_PDF_SIZE_MB = 200
MAX_OFFICE_SIZE_MB = 50
MAX_IMAGE_SIZE_MB = 30
MAX_TEXT_SIZE_MB = 20

TEXT_READ_BYTES = 100 * 1024  # 100 KB cap for text/csv extraction

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pdf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".txt",
        ".csv",
        ".png",
        ".jpg",
        ".jpeg",
        ".tiff",
        ".bmp",
        ".webp",
    }
)

IGNORED_PATTERNS: tuple[str, ...] = (
    "~$*",
    "*.tmp",
    "Thumbs.db",
    "desktop.ini",
)

DEFAULT_LOCAL_ONLY_CATEGORIES: tuple[str, ...] = (
    "Finance",
    "Legal",
    "Health",
)

# Subcategories / document categories forced local-only for privacy (Architecture.md section 8)
DEFAULT_LOCAL_ONLY: frozenset[str] = frozenset(
    {
        "bank_statements",
        "bank statements",
        "identity",
        "identity documents",
        "tax",
        "tax documents",
        "medical reports",
        "prescriptions",
        "lab_reports",
        "lab reports",
    }
)


def get_max_file_size_bytes(extension: str) -> int:
    """Return maximum allowed file size in bytes for a supported extension."""
    ext = extension.lower()
    if ext == ".pdf":
        return MAX_PDF_SIZE_MB * 1024 * 1024
    if ext in {".docx", ".xlsx", ".pptx"}:
        return MAX_OFFICE_SIZE_MB * 1024 * 1024
    if ext in {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}:
        return MAX_IMAGE_SIZE_MB * 1024 * 1024
    return MAX_TEXT_SIZE_MB * 1024 * 1024


def get_app_data_dir() -> Path:
    """Return %LOCALAPPDATA%/ClutterAI on Windows unless CLUTTERAI_DATA_DIR is set."""
    return _data_dir()


def get_db_path() -> Path:
    """Return path to the SQLite database file inside the app data directory."""
    return _db_path()


def get_logs_dir() -> Path:
    """Return path to the rotating logs directory."""
    return _logs_dir()


def get_settings_path() -> Path:
    """Return path to settings.json inside the app data directory."""
    return _settings_path()


def get_resources_dir() -> Path:
    """Return path to the bundled resources directory (source or PyInstaller _MEIPASS)."""
    return _resource_path("resources")


class AppSettings(BaseModel):
    """User-configurable settings stored in %LOCALAPPDATA%/ClutterAI/settings.json."""

    theme: str = "system"  # "system", "daylight", "night_desk"
    compact_rows: bool = False
    cloud_enabled: bool = False
    cloud_consent_at: str | None = None
    groq_model: str = DEFAULT_GROQ_MODEL
    cloud_local_only_categories: list[str] = Field(
        default_factory=lambda: list(DEFAULT_CLOUD_LOCAL_ONLY_CATEGORIES)
    )
    local_only_categories: list[str] = Field(
        default_factory=lambda: list(DEFAULT_LOCAL_ONLY_CATEGORIES)
    )
    tesseract_path: str | None = None
    confidence_high_threshold: float = CONFIDENCE_HIGH_THRESHOLD
    confidence_review_threshold: float = CONFIDENCE_REVIEW_THRESHOLD
    excerpt_chars: int = DEFAULT_EXCERPT_CHARS


def load_settings(path: Path | None = None) -> AppSettings:
    """Load and validate AppSettings from JSON, returning defaults if missing or invalid."""
    target = path or get_settings_path()
    if not target.exists():
        return AppSettings()
    try:
        return AppSettings.model_validate_json(target.read_text(encoding="utf-8"))
    except Exception:
        return AppSettings()


def save_settings(settings: AppSettings, path: Path | None = None) -> None:
    """Persist AppSettings as formatted JSON."""
    target = path or get_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
