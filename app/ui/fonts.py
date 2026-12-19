"""Bundled font loader using QFontDatabase with system sans fallback."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from loguru import logger
from PySide6.QtGui import QFontDatabase

from app.config import get_resources_dir

_FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}


@dataclass(frozen=True)
class FontRegistry:
    """Resolved font family names for display headings, UI body, and monospace text."""

    display: str
    body: str
    mono: str
    loaded_families: tuple[str, ...] = ()


def _pick_family(loaded: list[str], preferred_prefixes: tuple[str, ...], fallback: str) -> str:
    for prefix in preferred_prefixes:
        for family in loaded:
            if family.lower() == prefix.lower():
                return family
        for family in loaded:
            if family.lower().startswith(prefix.lower()):
                return family
    return fallback


def load_bundled_fonts(fonts_dir: Path | None = None) -> FontRegistry:
    """Load bundled OFL fonts from resources/fonts/ and fall back to system fonts if missing."""
    target_dir = fonts_dir if fonts_dir is not None else (get_resources_dir() / "fonts")
    loaded: list[str] = []

    if target_dir.exists() and target_dir.is_dir():
        for font_path in sorted(target_dir.rglob("*")):
            if font_path.is_file() and font_path.suffix.lower() in _FONT_EXTENSIONS:
                font_id = QFontDatabase.addApplicationFont(str(font_path))
                if font_id != -1:
                    loaded.extend(QFontDatabase.applicationFontFamilies(font_id))

    system_sans = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family() or "Segoe UI"
    system_mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family() or "Consolas"

    display_family = _pick_family(loaded, ("Bricolage Grotesque",), system_sans)
    body_family = _pick_family(loaded, ("Hanken Grotesk",), system_sans)
    mono_family = _pick_family(loaded, ("JetBrains Mono",), system_mono)

    logger.info(
        "Resolved UI fonts: display='{}', ui='{}', mono='{}'",
        display_family,
        body_family,
        mono_family,
    )

    return FontRegistry(
        display=display_family,
        body=body_family,
        mono=mono_family,
        loaded_families=tuple(dict.fromkeys(loaded)),
    )
