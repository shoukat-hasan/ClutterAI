"""WCAG contrast ratio tests across Daylight and Night desk theme tokens."""

from __future__ import annotations

import pytest

from app.ui.theme import (
    CATEGORY_TAB_COLORS,
    CATEGORY_TAB_LABEL_COLORS,
    DAYLIGHT_TOKENS,
    NIGHT_DESK_TOKENS,
    contrast_ratio,
)


@pytest.mark.parametrize("category,bg_hex", sorted(CATEGORY_TAB_COLORS.items()))
def test_category_tab_label_contrast_ratios(category: str, bg_hex: str) -> None:
    fg_hex = CATEGORY_TAB_LABEL_COLORS[category]
    ratio = contrast_ratio(fg_hex, bg_hex)
    assert ratio >= 4.5, f"{category} tab contrast {ratio:.2f} < 4.5 ({fg_hex} on {bg_hex})"


@pytest.mark.parametrize(
    "theme_name,tokens",
    [
        ("daylight", DAYLIGHT_TOKENS),
        ("night_desk", NIGHT_DESK_TOKENS),
    ],
)
def test_theme_token_contrast_ratios(theme_name: str, tokens: dict[str, str]) -> None:
    assert contrast_ratio(tokens["ink"], tokens["bg"]) >= 4.5, (
        f"{theme_name}: ink/bg contrast below 4.5"
    )
    assert contrast_ratio(tokens["ink-soft"], tokens["surface"]) >= 4.5, (
        f"{theme_name}: ink-soft/surface contrast below 4.5"
    )
    assert contrast_ratio(tokens["on-primary"], tokens["primary"]) >= 4.5, (
        f"{theme_name}: on-primary/primary contrast below 4.5"
    )
    assert contrast_ratio(tokens["disabled-ink"], tokens["bg"]) >= 3.0, (
        f"{theme_name}: disabled-ink/bg contrast below 3.0"
    )
