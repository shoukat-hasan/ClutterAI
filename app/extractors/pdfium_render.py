"""Thread-safe pypdfium2 rendering helper guarded by a single module-level lock."""

from __future__ import annotations

import io
import threading
from pathlib import Path

from PIL import Image
import pypdfium2 as pdfium

_PDFIUM_LOCK = threading.Lock()


def render_pdf_pages(
    file_path: str | Path,
    page_indices: list[int],
    *,
    scale: float,
) -> list[Image.Image]:
    """Open a PDF with pypdfium2 under a global lock and return rendered PIL Images."""
    images: list[Image.Image] = []
    with _PDFIUM_LOCK:
        pdf_doc = None
        try:
            pdf_doc = pdfium.PdfDocument(str(file_path))
            total_pages = len(pdf_doc)
            for idx in page_indices:
                if idx < 0 or idx >= total_pages:
                    continue
                page = None
                bitmap = None
                try:
                    page = pdf_doc[idx]
                    bitmap = page.render(scale=scale)
                    pil_img = bitmap.to_pil()
                    # Copy pixel buffer so closing bitmap/pdfium resources is completely safe
                    images.append(pil_img.copy())
                    pil_img.close()
                finally:
                    if bitmap is not None:
                        bitmap.close()
                    if page is not None:
                        page.close()
        finally:
            if pdf_doc is not None:
                pdf_doc.close()
    return images


def render_pdf_thumbnail_png(file_path: str | Path, max_side: int = 420) -> bytes | None:
    """Render the first PDF page as an in-memory PNG thumbnail under the global lock."""
    try:
        rendered = render_pdf_pages(file_path, [0], scale=1.0)
    except Exception:
        return None
    if not rendered:
        return None
    img = rendered[0]
    try:
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None
    finally:
        img.close()
