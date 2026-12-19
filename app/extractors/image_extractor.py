"""Image document extractor delegating to OcrEngine after EXIF normalization & downscaling."""

from __future__ import annotations

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import MIN_OCR_CHARS, get_max_file_size_bytes
from app.domain.models import ExtractionResult
from app.extractors.text_utils import normalize_text, preflight_file
from app.ocr.ocr_engine import OcrEngine

_MAX_IMAGE_SIDE = 3000


class ImageExtractor:
    """Extracts text from scanned document images via Pillow preprocessing and OCR."""

    def __init__(self, ocr_engine: OcrEngine | None = None) -> None:
        self._ocr_engine = ocr_engine or OcrEngine()

    def extract(self, file_path: str) -> ExtractionResult:
        path, err = preflight_file(file_path, get_max_file_size_bytes(".png"))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        if not self._ocr_engine.is_available():
            return ExtractionResult(
                text="",
                success=False,
                used_ocr=False,
                error_code="ocr_unavailable",
                warning="Scanned documents need Tesseract. Install it, then rescan.",
            )

        processed = None
        try:
            with Image.open(path) as img:
                transposed = ImageOps.exif_transpose(img)
                processed = transposed.convert("L")
                if transposed is not img:
                    transposed.close()
                if max(processed.size) > _MAX_IMAGE_SIDE:
                    processed.thumbnail((_MAX_IMAGE_SIDE, _MAX_IMAGE_SIDE))
                ocr_out = self._ocr_engine.ocr_image_result(processed)
        except OSError as exc:
            if isinstance(exc, UnidentifiedImageError):
                return ExtractionResult(
                    text="",
                    success=False,
                    error_code="corrupt",
                    warning="Couldn't read image file.",
                )
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not read image: {exc}",
            )
        except Exception:
            return ExtractionResult(
                text="",
                success=False,
                error_code="corrupt",
                warning="Couldn't read image file.",
            )
        finally:
            if processed is not None:
                processed.close()

        if not ocr_out.success:
            return ExtractionResult(
                text="",
                success=False,
                used_ocr=ocr_out.error_code != "ocr_unavailable",
                error_code=ocr_out.error_code or "io_error",
                warning=ocr_out.warning,
            )

        normalized = normalize_text(ocr_out.text)
        if len(normalized) < MIN_OCR_CHARS:
            return ExtractionResult(
                text="",
                success=False,
                used_ocr=True,
                error_code="no_text",
                warning="No readable text (probably a photo)",
            )
        return ExtractionResult(text=normalized, success=True, used_ocr=True)
