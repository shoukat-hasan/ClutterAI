"""PowerPoint (.pptx) presentation text extractor."""

from __future__ import annotations

from pptx import Presentation

from app.config import get_max_file_size_bytes
from app.domain.models import ExtractionResult
from app.extractors.text_utils import normalize_text, preflight_file

_MAX_SLIDES = 30


class PptxExtractor:
    """Extracts text frames and tables from the first 30 slides of a .pptx presentation."""

    def extract(self, file_path: str) -> ExtractionResult:
        path, err = preflight_file(file_path, get_max_file_size_bytes(".pptx"))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        try:
            with open(path, "rb") as fh:
                prs = Presentation(fh)
                slides = list(prs.slides)
                page_count = len(slides)
                chunks: list[str] = []
                for slide in slides[:_MAX_SLIDES]:
                    for shape in slide.shapes:
                        if shape.has_text_frame:
                            text = shape.text_frame.text.strip()
                            if text:
                                chunks.append(text)
                        if shape.has_table:
                            for row in shape.table.rows:
                                cells = [
                                    cell.text.strip()
                                    for cell in row.cells
                                    if cell.text.strip()
                                ]
                                if cells:
                                    chunks.append(" | ".join(cells))
        except OSError as exc:
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not open PowerPoint presentation: {exc}",
            )
        except Exception:
            return ExtractionResult(
                text="",
                success=False,
                error_code="corrupt",
                warning="Couldn't read PowerPoint presentation.",
            )

        normalized = normalize_text("\n".join(chunks))
        if not normalized:
            return ExtractionResult(
                text="",
                success=False,
                page_count=page_count,
                error_code="no_text",
                warning="No readable text found in presentation.",
            )
        return ExtractionResult(text=normalized, success=True, page_count=page_count)
