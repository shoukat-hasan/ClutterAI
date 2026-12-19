"""Word (.docx) document text extractor."""

from __future__ import annotations

from docx import Document

from app.config import get_max_file_size_bytes
from app.domain.models import ExtractionResult
from app.extractors.text_utils import normalize_text, preflight_file


class DocxExtractor:
    """Extracts paragraph and table cell text from .docx files."""

    def extract(self, file_path: str) -> ExtractionResult:
        path, err = preflight_file(file_path, get_max_file_size_bytes(".docx"))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        try:
            with open(path, "rb") as fh:
                doc = Document(fh)
                chunks: list[str] = []
                for para in doc.paragraphs:
                    text = para.text.strip()
                    if text:
                        chunks.append(text)
                for table in doc.tables:
                    for row in table.rows:
                        cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                        if cells:
                            chunks.append(" | ".join(cells))
        except OSError as exc:
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not open Word document: {exc}",
            )
        except Exception:
            return ExtractionResult(
                text="",
                success=False,
                error_code="corrupt",
                warning="Couldn't read Word document.",
            )

        normalized = normalize_text("\n".join(chunks))
        if not normalized:
            return ExtractionResult(
                text="",
                success=False,
                error_code="no_text",
                warning="No readable text found in document.",
            )
        return ExtractionResult(text=normalized, success=True)
