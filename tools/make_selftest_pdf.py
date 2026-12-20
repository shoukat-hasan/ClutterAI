"""Generate the tiny bundled PDF used by ClutterAI --selftest (run once with dev deps)."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def generate_selftest_pdf(output_path: Path) -> Path:
    """Write a minimal single-page PDF with known invoice text for self-test verification."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output_path), pagesize=letter)
    c.setTitle("ClutterAI Self-Test Sample")
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 720, "ClutterAI Self-Test Sample Invoice")
    c.setFont("Helvetica", 11)
    c.drawString(72, 692, "K-Electric Electricity Bill")
    c.drawString(72, 672, "Consumer Number: 0400012345678")
    c.drawString(72, 652, "Units Consumed: 320")
    c.drawString(72, 632, "Due Date: 2026-12-30")
    c.drawString(72, 612, "Total Payable: PKR 14,250")
    c.showPage()
    c.save()
    return output_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "resources" / "assets" / "selftest_sample.pdf"
    path = generate_selftest_pdf(target)
    print(f"Generated {path} ({path.stat().st_size} bytes)")
