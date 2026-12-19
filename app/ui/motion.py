"""Windows animation-effects detection via SPI_GETCLIENTAREAANIMATION."""

from __future__ import annotations

import ctypes
import sys

_SPI_GETCLIENTAREAANIMATION = 0x1042


def animations_enabled() -> bool:
    """Return False when Windows client-area animations are disabled."""
    if sys.platform != "win32":
        return True
    try:
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            _SPI_GETCLIENTAREAANIMATION,
            0,
            ctypes.byref(enabled),
            0,
        )
        return bool(enabled.value) if ok else True
    except Exception:
        return True


def duration_ms(default_ms: int) -> int:
    """Return `default_ms` when animations are enabled, or 0 when disabled."""
    return default_ms if animations_enabled() else 0
