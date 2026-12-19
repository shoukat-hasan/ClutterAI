"""Extension -> extractor mapping registry restricted to SUPPORTED_EXTENSIONS."""

from __future__ import annotations

from app.config import SUPPORTED_EXTENSIONS
from app.extractors.base import BaseExtractor
from app.extractors.docx_extractor import DocxExtractor
from app.extractors.image_extractor import ImageExtractor
from app.extractors.pdf_extractor import PdfExtractor
from app.extractors.pptx_extractor import PptxExtractor
from app.extractors.text_extractor import TextExtractor
from app.extractors.xlsx_extractor import XlsxExtractor
from app.ocr.ocr_engine import OcrEngine


class ExtractorRegistry:
    """Resolves supported lowercase file extensions to read-only BaseExtractor instances."""

    def __init__(self, ocr_engine: OcrEngine | None = None) -> None:
        engine = ocr_engine or OcrEngine()
        pdf_ext = PdfExtractor(ocr_engine=engine)
        docx_ext = DocxExtractor()
        xlsx_ext = XlsxExtractor()
        pptx_ext = PptxExtractor()
        text_ext = TextExtractor()
        image_ext = ImageExtractor(ocr_engine=engine)

        mapping: dict[str, BaseExtractor] = {
            ".pdf": pdf_ext,
            ".docx": docx_ext,
            ".xlsx": xlsx_ext,
            ".pptx": pptx_ext,
            ".txt": text_ext,
            ".csv": text_ext,
            ".png": image_ext,
            ".jpg": image_ext,
            ".jpeg": image_ext,
            ".tiff": image_ext,
            ".bmp": image_ext,
            ".webp": image_ext,
        }
        self._extractors: dict[str, BaseExtractor] = {
            ext: ext_impl for ext, ext_impl in mapping.items() if ext in SUPPORTED_EXTENSIONS
        }

    def get_extractor(self, extension: str) -> BaseExtractor | None:
        """Return an extractor for `extension` if it is in SUPPORTED_EXTENSIONS, else None."""
        normalized = extension.lower()
        if normalized not in SUPPORTED_EXTENSIONS:
            return None
        return self._extractors.get(normalized)
