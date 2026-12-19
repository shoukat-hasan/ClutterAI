"""PDF text extractor using pypdf for text and locked pypdfium2 + OcrEngine for scanned pages."""

from __future__ import annotations

import pypdf

from app.config import (
    MAX_OCR_PAGES_PER_PDF,
    MAX_PDF_TEXT_PAGES,
    MIN_OCR_CHARS,
    MIN_TEXT_CHARS_PER_PAGE,
    OCR_RENDER_SCALE,
    get_max_file_size_bytes,
)
from app.domain.models import ExtractionResult
from app.extractors.pdfium_render import render_pdf_pages
from app.extractors.text_utils import normalize_text, preflight_file
from app.ocr.ocr_engine import OcrEngine


class PdfExtractor:
    """Extracts text from PDFs with pypdf and selectively renders sparse pages for OCR."""

    def __init__(self, ocr_engine: OcrEngine | None = None) -> None:
        self._ocr_engine = ocr_engine or OcrEngine()

    def _ocr_pages(self, file_path: str, page_indices: list[int]) -> tuple[list[str], str | None]:
        texts: list[str] = []
        try:
            rendered_images = render_pdf_pages(
                file_path,
                page_indices[:MAX_OCR_PAGES_PER_PDF],
                scale=OCR_RENDER_SCALE,
            )
        except Exception:
            return texts, "corrupt"

        for pil_img in rendered_images:
            try:
                ocr_out = self._ocr_engine.ocr_image_result(pil_img)
                if not ocr_out.success:
                    return texts, ocr_out.error_code
                if ocr_out.text:
                    texts.append(ocr_out.text)
            finally:
                pil_img.close()
        return texts, None

    def extract(self, file_path: str) -> ExtractionResult:
        """Extract text from a PDF without ever raising or leaving file handles open."""
        path, err = preflight_file(file_path, get_max_file_size_bytes(".pdf"))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        page_count: int | None = None
        page_texts: list[str] = []
        ocr_candidates: list[int] = []

        try:
            with open(path, "rb") as fh:
                reader = pypdf.PdfReader(fh, strict=False)
                if reader.is_encrypted:
                    try:
                        decrypted = reader.decrypt("")
                    except Exception:
                        decrypted = 0
                    if not decrypted:
                        return ExtractionResult(
                            text="",
                            success=False,
                            error_code="password_protected",
                            warning="Can't read this PDF. It's password protected.",
                        )

                page_count = len(reader.pages)
                for idx, page in enumerate(reader.pages[:MAX_PDF_TEXT_PAGES]):
                    raw_page = (page.extract_text() or "").strip()
                    if len(raw_page) < MIN_TEXT_CHARS_PER_PAGE:
                        ocr_candidates.append(idx)
                    if raw_page:
                        page_texts.append(raw_page)
        except OSError as exc:
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not open PDF: {exc}",
            )
        except Exception:
            return ExtractionResult(
                text="",
                success=False,
                error_code="corrupt",
                warning="Couldn't read PDF. The file may be corrupted.",
            )

        combined = normalize_text("\n\n".join(page_texts))
        if len(combined) >= MIN_TEXT_CHARS_PER_PAGE:
            return ExtractionResult(
                text=combined,
                success=True,
                page_count=page_count,
                used_ocr=False,
            )

        if not ocr_candidates:
            return ExtractionResult(
                text="",
                success=False,
                page_count=page_count,
                used_ocr=False,
                error_code="no_text",
                warning="No readable text found in PDF.",
            )

        ocr_texts, ocr_err = self._ocr_pages(str(path), ocr_candidates)
        if ocr_err == "ocr_unavailable" and not combined:
            return ExtractionResult(
                text="",
                success=False,
                page_count=page_count,
                used_ocr=False,
                error_code="ocr_unavailable",
                warning="Scanned documents need Tesseract. Install it, then rescan.",
            )

        merged = normalize_text("\n\n".join([*page_texts, *ocr_texts]))
        if len(merged) < MIN_OCR_CHARS and not combined:
            return ExtractionResult(
                text="",
                success=False,
                page_count=page_count,
                used_ocr=bool(ocr_texts or ocr_err is None),
                error_code=ocr_err or "no_text",
                warning="No readable text found in PDF.",
            )

        return ExtractionResult(
            text=merged,
            success=True,
            page_count=page_count,
            used_ocr=bool(ocr_texts),
        )
