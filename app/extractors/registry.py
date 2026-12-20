"""Extension -> extractor mapping registry restricted to SUPPORTED_EXTENSIONS.

Extractor modules (pypdf, pypdfium2, python-docx, openpyxl, python-pptx, Pillow)
are imported lazily on first use so application startup stays fast.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from app.config import SUPPORTED_EXTENSIONS
from app.extractors.base import BaseExtractor

if TYPE_CHECKING:
    from app.ocr.ocr_engine import OcrEngine

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"})


class ExtractorRegistry:
    """Resolves supported lowercase file extensions to read-only BaseExtractor instances."""

    def __init__(self, ocr_engine: OcrEngine | None = None) -> None:
        self._ocr_engine = ocr_engine
        self._lock = threading.Lock()
        self._extractors: dict[str, BaseExtractor] = {}

    def _get_ocr_engine(self) -> OcrEngine:
        if self._ocr_engine is None:
            from app.ocr.ocr_engine import OcrEngine

            self._ocr_engine = OcrEngine()
        return self._ocr_engine

    def _build_extractor(self, extension: str) -> BaseExtractor | None:
        if extension == ".pdf":
            from app.extractors.pdf_extractor import PdfExtractor

            return PdfExtractor(ocr_engine=self._get_ocr_engine())
        if extension == ".docx":
            from app.extractors.docx_extractor import DocxExtractor

            return DocxExtractor()
        if extension == ".xlsx":
            from app.extractors.xlsx_extractor import XlsxExtractor

            return XlsxExtractor()
        if extension == ".pptx":
            from app.extractors.pptx_extractor import PptxExtractor

            return PptxExtractor()
        if extension in {".txt", ".csv"}:
            from app.extractors.text_extractor import TextExtractor

            return TextExtractor()
        if extension in _IMAGE_EXTENSIONS:
            from app.extractors.image_extractor import ImageExtractor

            return ImageExtractor(ocr_engine=self._get_ocr_engine())
        return None

    def get_extractor(self, extension: str) -> BaseExtractor | None:
        """Return an extractor for `extension` if it is in SUPPORTED_EXTENSIONS, else None."""
        normalized = extension.lower()
        if normalized not in SUPPORTED_EXTENSIONS:
            return None
        cached = self._extractors.get(normalized)
        if cached is not None:
            return cached
        with self._lock:
            cached = self._extractors.get(normalized)
            if cached is not None:
                return cached
            built = self._build_extractor(normalized)
            if built is not None:
                self._extractors[normalized] = built
                # Share single instances for extension families
                if normalized in {".txt", ".csv"}:
                    for ext in (".txt", ".csv"):
                        if ext in SUPPORTED_EXTENSIONS:
                            self._extractors[ext] = built
                elif normalized in _IMAGE_EXTENSIONS:
                    for ext in _IMAGE_EXTENSIONS:
                        if ext in SUPPORTED_EXTENSIONS:
                            self._extractors[ext] = built
            return built
