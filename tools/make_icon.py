"""Generate multi-size Windows icon ClutterAI.ico using Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ICON_SIZES: tuple[tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)

# Ultramarine rounded square with white folder-tab / dog-ear mark per Sprint 7 spec.
BG_HEX = "#3A33F2"
FG_HEX = "#FFFFFF"
ACCENT_HEX = "#E6F23C"


def _draw_icon(size: int = 256) -> Image.Image:
    """Render a crisp supersampled ClutterAI app icon at `size x size`."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    margin = int(s * 0.06)
    radius = int(s * 0.22)
    draw.rounded_rectangle(
        (margin, margin, s - margin, s - margin),
        radius=radius,
        fill=BG_HEX,
    )

    # White folder-with-tab silhouette
    left = int(s * 0.21)
    right = int(s * 0.79)
    top_tab = int(s * 0.26)
    tab_right = int(s * 0.45)
    body_top = int(s * 0.34)
    bottom = int(s * 0.74)
    fold_r = int(s * 0.045)

    # Tab
    draw.rounded_rectangle(
        (left, top_tab, tab_right + int(s * 0.04), body_top + int(s * 0.06)),
        radius=int(s * 0.04),
        fill=FG_HEX,
    )
    # Main body
    draw.rounded_rectangle(
        (left, body_top, right, bottom),
        radius=fold_r,
        fill=FG_HEX,
    )

    # Subtle ultramarine dog-ear / document line inside folder
    line_h = max(2, int(s * 0.042))
    line_y = int(s * 0.56)
    draw.rounded_rectangle(
        (int(s * 0.31), line_y, int(s * 0.69), line_y + line_h),
        radius=line_h // 2,
        fill=BG_HEX,
    )

    # Small citron marker dot (signature highlighter accent)
    dot_r = int(s * 0.045)
    cx = int(s * 0.66)
    cy = int(s * 0.45)
    draw.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=ACCENT_HEX)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_icon(output_path: Path) -> Path:
    """Generate ClutterAI.ico containing standard Windows multi-resolution images."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    master = _draw_icon(256)
    master.save(str(output_path), format="ICO", sizes=list(ICON_SIZES))
    return output_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "resources" / "icons" / "ClutterAI.ico"
    out = generate_icon(target)
    print(f"Generated {out} ({out.stat().st_size} bytes)")
