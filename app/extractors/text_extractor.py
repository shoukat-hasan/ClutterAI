"""Plain text and CSV (.txt, .csv) extractor."""

from __future__ import annotations

import csv
import io

from app.config import TEXT_READ_BYTES, get_max_file_size_bytes
from app.domain.models import ExtractionResult
from app.extractors.text_utils import normalize_text, preflight_file

_MAX_CSV_DATA_ROWS = 20


def _decode_bytes(raw: bytes) -> str:
    """Decode text bytes trying UTF-16 BOM, UTF-8/BOM, UTF-16 (if NULs), and cp1252."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        pass
    if b"\x00" in raw:
        try:
            return raw.decode("utf-16", errors="strict")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("cp1252", errors="strict")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


class TextExtractor:
    """Extracts bounded text from .txt and .csv files with multi-encoding fallback."""

    def extract(self, file_path: str) -> ExtractionResult:
        ext = ".csv" if file_path.lower().endswith(".csv") else ".txt"
        path, err = preflight_file(file_path, get_max_file_size_bytes(ext))
        if err is not None or path is None:
            return err  # type: ignore[return-value]

        try:
            with open(path, "rb") as fh:
                raw_bytes = fh.read(TEXT_READ_BYTES)
        except OSError as exc:
            return ExtractionResult(
                text="",
                success=False,
                error_code="io_error",
                warning=f"Could not read text file: {exc}",
            )

        decoded = _decode_bytes(raw_bytes)
        if path.suffix.lower() == ".csv":
            rows_out: list[str] = []
            try:
                reader = csv.reader(io.StringIO(decoded))
                for idx, row in enumerate(reader):
                    if idx > _MAX_CSV_DATA_ROWS:
                        break
                    cleaned_cells = [cell.strip() for cell in row if cell.strip()]
                    if cleaned_cells:
                        rows_out.append(" | ".join(cleaned_cells))
                text_body = "\n".join(rows_out)
            except csv.Error:
                text_body = decoded
        else:
            text_body = decoded

        normalized = normalize_text(text_body)
        if not normalized:
            return ExtractionResult(
                text="",
                success=False,
                error_code="no_text",
                warning="No readable text found in file.",
            )
        return ExtractionResult(text=normalized, success=True)
