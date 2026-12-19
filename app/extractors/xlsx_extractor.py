"""Excel (.xlsx) workbook text extractor."""

from __future__ import annotations

import openpyxl

from app.config import get_max_file_size_bytes
from app.domain.models import ExtractionResult
from app.extractors.text_utils import normalize_text, preflight_file

_MAX_SHEETS = 3
_MAX_ROWS = 50
_MAX_COLS = 20


class XlsxExtractor:
    """Extracts sheet names and bounded cell values from .xlsx files using read_only mode."""

    def extract(self, file_path: str) -> ExtractionResult:
        path, err = preflight_file(file_path, get_max_file_size_bytes(".xlsx"))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        wb = None
        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            chunks: list[str] = []
            for sheet_name in wb.sheetnames[:_MAX_SHEETS]:
                chunks.append(f"[Sheet: {sheet_name}]")
                ws = wb[sheet_name]
                for row in ws.iter_rows(
                    max_row=_MAX_ROWS, max_col=_MAX_COLS, values_only=True
                ):
                    values = [str(cell).strip() for cell in row if cell is not None and str(cell).strip()]
                    if values:
                        chunks.append(" | ".join(values))
        except OSError as exc:
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not open Excel workbook: {exc}",
            )
        except Exception:
            return ExtractionResult(
                text="",
                success=False,
                error_code="corrupt",
                warning="Couldn't read Excel workbook.",
            )
        finally:
            if wb is not None:
                wb.close()

        normalized = normalize_text("\n".join(chunks))
        if not normalized:
            return ExtractionResult(
                text="",
                success=False,
                error_code="no_text",
                warning="No readable text found in workbook.",
            )
        return ExtractionResult(text=normalized, success=True)
