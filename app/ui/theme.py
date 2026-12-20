"""Design tokens from Design.md section 3, contrast helpers, keyboard focus style, and QSS."""

from __future__ import annotations

import sys
from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle, QStyleOption

from app.ui.fonts import FontRegistry, load_bundled_fonts

ThemeName = Literal["daylight", "night_desk"]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _srgb_channel_luminance(value: int) -> float:
    c = value / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance for a #RRGGBB hex color."""
    r, g, b = _hex_to_rgb(hex_color)
    return (
        0.2126 * _srgb_channel_luminance(r)
        + 0.7152 * _srgb_channel_luminance(g)
        + 0.0722 * _srgb_channel_luminance(b)
    )


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two #RRGGBB colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def blend_hex(fg_hex: str, bg_hex: str, fg_weight: float) -> str:
    """Blend `fg_hex` into `bg_hex` with `fg_weight` in [0, 1]."""
    fr, fg, fb = _hex_to_rgb(fg_hex)
    br, bg, bb = _hex_to_rgb(bg_hex)
    r = round(fr * fg_weight + br * (1.0 - fg_weight))
    g = round(fg * fg_weight + bg * (1.0 - fg_weight))
    b = round(fb * fg_weight + bb * (1.0 - fg_weight))
    return _rgb_to_hex((r, g, b))


def _compute_disabled_stage_ink(ink_soft: str, bg: str) -> str:
    """Blend ink-soft toward bg starting around 55%, ensuring at least 3:1 contrast."""
    weight = 0.55
    candidate = blend_hex(ink_soft, bg, weight)
    while contrast_ratio(candidate, bg) < 3.05 and weight < 1.0:
        weight = min(1.0, weight + 0.02)
        candidate = blend_hex(ink_soft, bg, weight)
    return candidate


DAYLIGHT_TOKENS: dict[str, str] = {
    "bg": "#EAEAE4",
    "surface": "#F4F4EF",
    "surface-raised": "#FFFFFF",
    "ink": "#161B1A",
    "ink-soft": "#525C58",
    "line": "#D1D5CE",
    "primary": "#0F6B5E",
    "on-primary": "#FFFFFF",
    "primary-soft": "#D4E7E2",
    "marker": "#E6F23C",
    "ok": "#197B55",
    "danger": "#B8324A",
}
DAYLIGHT_TOKENS["disabled-ink"] = _compute_disabled_stage_ink(
    DAYLIGHT_TOKENS["ink-soft"], DAYLIGHT_TOKENS["bg"]
)

NIGHT_DESK_TOKENS: dict[str, str] = {
    "bg": "#0E1312",
    "surface": "#161D1B",
    "surface-raised": "#1F2826",
    "ink": "#ECF2EE",
    "ink-soft": "#98A8A2",
    "line": "#2A3633",
    "primary": "#3EC4AC",
    "on-primary": "#0E1312",
    "primary-soft": "#1A3B35",
    "marker": "#E6F23C",
    "ok": "#49D193",
    "danger": "#F06A82",
}
NIGHT_DESK_TOKENS["disabled-ink"] = _compute_disabled_stage_ink(
    NIGHT_DESK_TOKENS["ink-soft"], NIGHT_DESK_TOKENS["bg"]
)

CATEGORY_TAB_COLORS: dict[str, str] = {
    "Finance": "#0B7C78",
    "Education": "#D98A1F",
    "Personal": "#C2477F",
    "Work": "#4F7A28",
    "Legal": "#8A3FC0",
    "Health": "#B83E35",
    "Travel": "#2E8FD0",
    "Business": "#3E5C76",
    "Other": "#8A89A6",
    "Needs_Review": "#E6F23C",
}

_TAB_DARK_TEXT = "#161B1A"
_TAB_LIGHT_TEXT = "#FFFFFF"


def compute_tab_label_color(bg_hex: str) -> str:
    """Choose dark (#161B1A) or light (#FFFFFF) label color maximizing WCAG contrast (>= 4.5)."""
    dark_ratio = contrast_ratio(_TAB_DARK_TEXT, bg_hex)
    light_ratio = contrast_ratio(_TAB_LIGHT_TEXT, bg_hex)
    return _TAB_DARK_TEXT if dark_ratio >= light_ratio else _TAB_LIGHT_TEXT


CATEGORY_TAB_LABEL_COLORS: dict[str, str] = {
    category: compute_tab_label_color(bg_hex)
    for category, bg_hex in CATEGORY_TAB_COLORS.items()
}


def get_category_tab_colors(category: str, subcategory: str = "") -> tuple[str, str]:
    """Return (background_hex, label_hex) for a category or Needs Review tab."""
    key = "Needs_Review" if (category == "Other" and subcategory == "Needs_Review") else category
    bg = CATEGORY_TAB_COLORS.get(key, CATEGORY_TAB_COLORS["Other"])
    fg = CATEGORY_TAB_LABEL_COLORS.get(key, CATEGORY_TAB_LABEL_COLORS["Other"])
    return bg, fg


for _t in (DAYLIGHT_TOKENS, NIGHT_DESK_TOKENS):
    for _cat, _hex in CATEGORY_TAB_COLORS.items():
        _t[f"tab-{_cat.lower()}"] = _hex


class _ClutterFocusStyle(QProxyStyle):
    """Suppresses native dotted focus rects and draws the 2px primary ring on keyboard focus."""

    def __init__(self, primary_hex: str) -> None:
        super().__init__("Fusion")
        self._primary_color = QColor(primary_hex)

    def set_primary_color(self, primary_hex: str) -> None:
        self._primary_color = QColor(primary_hex)

    def drawPrimitive(
        self,
        element: QStyle.PrimitiveElement,
        option: QStyleOption,
        painter: QPainter,
        widget=None,
    ) -> None:
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            if option.state & QStyle.StateFlag.State_KeyboardFocusChange:
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                pen = QPen(self._primary_color, 2)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                rect = option.rect.adjusted(-2, -2, 2, 2)
                painter.drawRoundedRect(rect, 4, 4)
                painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)


def detect_windows_theme() -> ThemeName:
    """Read HKCU AppsUseLightTheme on Windows; fall back to daylight if unavailable."""
    if sys.platform != "win32":
        return "daylight"
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "daylight" if int(value) == 1 else "night_desk"
    except OSError:
        return "daylight"


def resolve_theme_name(theme_setting: str) -> ThemeName:
    """Resolve `system`, `daylight`, or `night_desk` into a concrete theme name."""
    normalized = (theme_setting or "system").strip().lower()
    if normalized == "daylight":
        return "daylight"
    if normalized in {"night_desk", "night", "dark"}:
        return "night_desk"
    return detect_windows_theme()


def get_tokens(theme_name: ThemeName) -> dict[str, str]:
    """Return the token dictionary for the given resolved theme."""
    return NIGHT_DESK_TOKENS if theme_name == "night_desk" else DAYLIGHT_TOKENS


_ACTIVE_THEME_NAME: ThemeName = "daylight"


def get_active_tokens() -> dict[str, str]:
    """Return tokens for the most recently applied theme (defaults to Daylight)."""
    return get_tokens(_ACTIVE_THEME_NAME)


def build_qss(tokens: dict[str, str], fonts: FontRegistry) -> str:
    """Generate the application QSS stylesheet strictly from Design.md section 3 tokens."""
    t = tokens
    return f"""
    QWidget {{
        background-color: transparent;
        color: {t["ink"]};
        font-family: "{fonts.body}";
        font-size: 14px;
    }}
    QMainWindow, QWidget#MainShell {{
        background-color: {t["bg"]};
        color: {t["ink"]};
    }}
    QDialog, QMessageBox {{
        background-color: {t["bg"]};
        color: {t["ink"]};
    }}
    QDialog QLabel, QMessageBox QLabel {{
        color: {t["ink"]};
    }}
    QDialog QScrollArea, QDialog QWidget#DialogBody {{
        background-color: transparent;
    }}
    QCheckBox {{
        color: {t["ink"]};
        spacing: 8px;
        font-size: 14px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 4px;
        border: 1.5px solid {t["line"]};
        background-color: {t["surface-raised"]};
    }}
    QCheckBox::indicator:hover {{
        border-color: {t["primary"]};
    }}
    QCheckBox::indicator:checked {{
        background-color: {t["primary"]};
        border-color: {t["primary"]};
    }}
    QCheckBox::indicator:disabled {{
        background-color: {t["bg"]};
        border-color: {t["line"]};
    }}
    QWidget#TitleBar {{
        background-color: {t["surface"]};
        border-bottom: 1px solid {t["line"]};
    }}
    QLabel#Wordmark {{
        font-family: "{fonts.display}";
        font-size: 16px;
        font-weight: 600;
        color: {t["ink"]};
        padding-right: 12px;
    }}
    QLabel#ScreenTitle {{
        font-family: "{fonts.display}";
        font-size: 31px;
        font-weight: 600;
        color: {t["ink"]};
    }}
    QLabel#HeroCount {{
        font-family: "{fonts.display}";
        font-size: 39px;
        font-weight: 600;
        color: {t["ink"]};
    }}
    QLabel#MonoPath {{
        font-family: "{fonts.mono}";
        font-size: 12px;
        color: {t["ink-soft"]};
    }}
    QLabel#SoftText {{
        color: {t["ink-soft"]};
        font-size: 14px;
    }}
    QPushButton#WindowControl {{
        background-color: transparent;
        border: none;
        border-radius: 4px;
        color: {t["ink-soft"]};
        min-width: 32px;
        min-height: 28px;
        font-size: 14px;
    }}
    QPushButton#WindowControl:hover {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
    }}
    QPushButton#WindowCloseControl {{
        background-color: transparent;
        border: none;
        border-radius: 4px;
        color: {t["ink-soft"]};
        min-width: 32px;
        min-height: 28px;
        font-size: 14px;
    }}
    QPushButton#WindowCloseControl:hover {{
        background-color: {t["danger"]};
        color: #FFFFFF;
    }}
    QPushButton#StageButton {{
        background-color: transparent;
        border: none;
        border-bottom: 2px solid transparent;
        padding: 8px 12px;
        color: {t["ink-soft"]};
        font-weight: 500;
    }}
    QPushButton#StageButton:hover:enabled {{
        color: {t["ink"]};
    }}
    QPushButton#StageButton:disabled {{
        color: {t["disabled-ink"]};
    }}
    QPushButton#StageButton[active="true"] {{
        color: {t["ink"]};
        font-weight: 600;
        border-bottom: 2px solid {t["ink"]};
    }}
    QPushButton#PrimaryButton {{
        background-color: {t["primary"]};
        color: {t["on-primary"]};
        border: none;
        border-radius: 8px;
        padding: 9px 18px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {t["ink"]};
        color: {t["surface-raised"]};
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {t["line"]};
        color: {t["ink-soft"]};
    }}
    QPushButton#SecondaryButton {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 500;
    }}
    QPushButton#SecondaryButton:hover {{
        background-color: {t["primary-soft"]};
        border-color: {t["primary"]};
    }}
    QPushButton#TertiaryButton {{
        background-color: transparent;
        color: {t["primary"]};
        border: none;
        padding: 4px 0px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#TertiaryButton:hover {{
        text-decoration: underline;
    }}
    QPushButton#RecentFolderRow {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 10px;
        padding: 9px 12px;
        font-weight: 500;
        text-align: left;
    }}
    QPushButton#RecentFolderRow:hover {{
        background-color: {t["primary-soft"]};
        border-color: {t["primary"]};
    }}
    QPushButton#AdvancedToggle {{
        background-color: transparent;
        color: {t["ink-soft"]};
        border: none;
        padding: 6px 2px;
        font-weight: 600;
        font-size: 13px;
        text-align: left;
    }}
    QPushButton#AdvancedToggle:hover {{
        color: {t["ink"]};
    }}
    QFrame#SurfacePanel {{
        background-color: {t["surface"]};
        border: 1px solid {t["line"]};
        border-top: 1px solid {t["surface-raised"]};
        border-radius: 14px;
    }}
    QFrame#ElevatedCard {{
        background-color: {t["surface-raised"]};
        border: 1px solid {t["line"]};
        border-radius: 12px;
    }}
    QFrame#TrustPill, QLabel#FactPill {{
        background-color: {t["surface"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 14px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 500;
    }}
    QLabel#FactPillOk {{
        background-color: {t["surface-raised"]};
        color: {t["ok"]};
        border: 1px solid {t["ok"]};
        border-radius: 14px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#StatusPill {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
        border-radius: 11px;
        padding: 3px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#StatusPillOk {{
        background-color: {t["surface"]};
        color: {t["ok"]};
        border: 1px solid {t["ok"]};
        border-radius: 11px;
        padding: 2px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#StatusPillMuted {{
        background-color: {t["bg"]};
        color: {t["ink-soft"]};
        border: 1px solid {t["line"]};
        border-radius: 11px;
        padding: 2px 10px;
        font-size: 12px;
        font-weight: 500;
    }}
    QLabel#SectionEyebrow {{
        color: {t["ink-soft"]};
        font-size: 12px;
        font-weight: 600;
    }}
    QFrame#ThemeCard {{
        background-color: {t["surface-raised"]};
        border: 1.5px solid {t["line"]};
        border-radius: 12px;
    }}
    QFrame#ThemeCard[selected="true"] {{
        background-color: {t["primary-soft"]};
        border: 2px solid {t["primary"]};
    }}
    QLabel#PathPill {{
        background-color: {t["surface"]};
        color: {t["ink-soft"]};
        border: 1px solid {t["line"]};
        border-radius: 14px;
        padding: 5px 14px;
        font-family: "{fonts.mono}";
        font-size: 12px;
    }}
    QLabel#ExtChip {{
        background-color: {t["surface"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 13px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QFrame#DropZone {{
        background-color: {t["surface"]};
        border: 1.5px dashed {t["line"]};
        border-radius: 16px;
    }}
    QFrame#DropZone:hover {{
        border-color: {t["primary"]};
    }}
    QFrame#DropZone[dragActive="true"] {{
        background-color: {t["primary-soft"]};
        border: 1.5px solid {t["primary"]};
    }}
    QWidget#ModeStrip {{
        background-color: {t["primary-soft"]};
        border-top: 1px solid {t["line"]};
    }}
    QWidget#ModeStrip[mode="writing"] {{
        background-color: {t["marker"]};
    }}
    QWidget#ModeStrip[mode="writing"] QLabel {{
        color: #161B1A;
    }}
    QWidget#ModeStrip[mode="done"] {{
        background-color: {t["surface"]};
    }}
    QLabel#ModeDoneText {{
        color: {t["ok"]};
        font-weight: 600;
    }}
    QTableView, QTableWidget {{
        background-color: {t["surface"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 10px;
        gridline-color: {t["line"]};
        selection-background-color: {t["primary-soft"]};
        selection-color: {t["ink"]};
        outline: none;
    }}
    QTableWidget::item {{
        color: {t["ink"]};
        padding: 6px 10px;
        border-bottom: 1px solid {t["line"]};
    }}
    QTableCornerButton::section {{
        background-color: {t["surface"]};
        border: none;
    }}
    QTreeView {{
        background-color: {t["surface"]};
        color: {t["ink"]};
        border: none;
        selection-background-color: {t["primary-soft"]};
        selection-color: {t["ink"]};
        outline: none;
    }}
    QTreeView::item {{
        color: {t["ink"]};
        border-radius: 4px;
    }}
    QTreeView::item:selected,
    QTreeView::item:selected:!active {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
    }}
    QTreeView::item:hover:!selected {{
        background-color: {t["bg"]};
    }}
    QHeaderView::section {{
        background-color: {t["surface"]};
        color: {t["ink-soft"]};
        border: none;
        border-bottom: 1px solid {t["line"]};
        padding: 8px 10px;
        font-weight: 600;
        font-size: 12px;
    }}
    QListWidget#FilterRail {{
        background-color: {t["surface"]};
        border: 1px solid {t["line"]};
        border-radius: 10px;
        padding: 6px;
        outline: none;
    }}
    QListWidget#FilterRail::item {{
        padding: 6px 10px;
        border-radius: 4px;
    }}
    QListWidget#FilterRail::item:selected {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
        font-weight: 600;
    }}
    QProgressBar#TitleProgress {{
        background-color: transparent;
        border: none;
        max-height: 2px;
        min-height: 2px;
    }}
    QProgressBar#TitleProgress::chunk {{
        background-color: {t["primary"]};
    }}
    QComboBox, QLineEdit {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        border-radius: 4px;
        padding: 6px 10px;
    }}
    QComboBoxPrivateContainer {{
        background-color: {t["surface-raised"]};
        border: 1px solid {t["line"]};
    }}
    QComboBox QAbstractItemView {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        outline: none;
        selection-background-color: {t["primary-soft"]};
        selection-color: {t["ink"]};
    }}
    QComboBox QAbstractItemView::item {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        padding: 6px 10px;
        min-height: 24px;
    }}
    QComboBox QAbstractItemView::item:hover,
    QComboBox QAbstractItemView::item:selected {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
    }}
    QMenu {{
        background-color: {t["surface-raised"]};
        color: {t["ink"]};
        border: 1px solid {t["line"]};
        padding: 4px;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {t["ink"]};
        padding: 6px 14px;
        border-radius: 4px;
    }}
    QMenu::item:selected {{
        background-color: {t["primary-soft"]};
        color: {t["ink"]};
    }}
    """


def apply_theme(
    app: QApplication,
    theme_setting: str = "system",
    fonts: FontRegistry | None = None,
) -> ThemeName:
    """Resolve theme, apply custom focus style + QSS + base font to QApplication."""
    global _ACTIVE_THEME_NAME
    resolved = resolve_theme_name(theme_setting)
    _ACTIVE_THEME_NAME = resolved
    tokens = get_tokens(resolved)
    resolved_fonts = fonts if fonts is not None else load_bundled_fonts()

    current_style = app.style()
    if isinstance(current_style, _ClutterFocusStyle):
        current_style.set_primary_color(tokens["primary"])
    else:
        app.setStyle(_ClutterFocusStyle(tokens["primary"]))

    app.setFont(QFont(resolved_fonts.body, 10))
    app.setStyleSheet(build_qss(tokens, resolved_fonts))
    return resolved
