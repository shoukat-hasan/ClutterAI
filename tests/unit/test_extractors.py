"""Unit tests for all document extractors, error handling, OCR skips, and handle release."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pypdf
import pytest
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation
from reportlab.pdfgen import canvas

from app.extractors.docx_extractor import DocxExtractor
from app.extractors.image_extractor import ImageExtractor
from app.extractors.pdf_extractor import PdfExtractor
from app.extractors.pptx_extractor import PptxExtractor
from app.extractors.registry import ExtractorRegistry
from app.extractors.text_extractor import TextExtractor
from app.extractors.xlsx_extractor import XlsxExtractor
from app.ocr.ocr_engine import OcrEngine, OcrOutput

_HAS_TESSERACT = OcrEngine().is_available()


def _create_text_pdf(path: Path, text: str) -> Path:
    c = canvas.Canvas(str(path))
    c.drawString(72, 720, text)
    c.save()
    return path


def _create_scanned_pdf(path: Path, text: str) -> Path:
    img = Image.new("RGB", (1200, 400), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((40, 160), text, fill="black")
    img.save(path, "PDF", resolution=150.0)
    img.close()
    return path


def _create_blank_pdf(path: Path) -> Path:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with open(path, "wb") as fh:
        writer.write(fh)
    return path


def _create_encrypted_pdf(path: Path) -> Path:
    src = path.with_name("tmp_plain.pdf")
    _create_text_pdf(src, "Secret financial statement for internal use only.")
    reader = pypdf.PdfReader(src)
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt("hunter2")
    with open(path, "wb") as fh:
        writer.write(fh)
    src.unlink()
    return path


def _create_docx(path: Path) -> Path:
    doc = Document()
    doc.add_paragraph("Monthly Bank Statement")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Account"
    table.cell(0, 1).text = "Balance"
    doc.save(path)
    return path


def _create_xlsx(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Invoices"
    ws.append(["Invoice", "Amount"])
    ws.append(["INV-1001", 450])
    wb.save(path)
    wb.close()
    return path


def _create_pptx(path: Path) -> Path:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    tb = slide.shapes.add_textbox(100, 100, 4000000, 1000000)
    tb.text_frame.text = "Quarterly Architecture Roadmap"
    prs.save(path)
    return path


def _create_photo_like_image(path: Path) -> Path:
    img = Image.new("RGB", (600, 400))
    pixels = img.load()
    for y in range(400):
        for x in range(600):
            pixels[x, y] = ((x * 3) % 255, (y * 5) % 255, ((x + y) * 2) % 255)
    img.save(path, "PNG")
    img.close()
    return path


def _create_text_image(path: Path, text: str) -> Path:
    img = Image.new("RGB", (1000, 260), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((40, 100), text, fill="black")
    img.save(path, "PNG")
    img.close()
    return path


def test_docx_extractor_and_handle_release(tmp_path: Path) -> None:
    p = _create_docx(tmp_path / "sample.docx")
    res = DocxExtractor().extract(str(p))
    assert res.success is True
    assert "Monthly Bank Statement" in res.text
    assert "Account | Balance" in res.text

    renamed = tmp_path / "renamed.docx"
    p.rename(renamed)
    renamed.unlink()


def test_xlsx_extractor_and_handle_release(tmp_path: Path) -> None:
    p = _create_xlsx(tmp_path / "budget.xlsx")
    res = XlsxExtractor().extract(str(p))
    assert res.success is True
    assert "[Sheet: Invoices]" in res.text
    assert "INV-1001 | 450" in res.text

    renamed = tmp_path / "renamed.xlsx"
    p.rename(renamed)
    renamed.unlink()


def test_pptx_extractor_and_handle_release(tmp_path: Path) -> None:
    p = _create_pptx(tmp_path / "deck.pptx")
    res = PptxExtractor().extract(str(p))
    assert res.success is True
    assert res.page_count == 1
    assert "Quarterly Architecture Roadmap" in res.text

    renamed = tmp_path / "renamed.pptx"
    p.rename(renamed)
    renamed.unlink()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "cp1252"])
def test_text_extractor_encodings(tmp_path: Path, encoding: str) -> None:
    p = tmp_path / f"notes_{encoding}.txt"
    content = "Monthly utilities invoice £120 — due Friday"
    p.write_bytes(content.encode(encoding))

    res = TextExtractor().extract(str(p))
    assert res.success is True
    assert "Monthly utilities invoice" in res.text
    assert "£120" in res.text

    renamed = tmp_path / f"renamed_{encoding}.txt"
    p.rename(renamed)
    renamed.unlink()


def test_csv_extractor_header_and_row_cap(tmp_path: Path) -> None:
    p = tmp_path / "ledger.csv"
    lines = ["date,vendor,total"] + [f"2026-01-{i:02d},Acme,{i * 10}" for i in range(1, 35)]
    p.write_text("\n".join(lines), encoding="utf-8")

    res = TextExtractor().extract(str(p))
    assert res.success is True
    extracted_lines = res.text.splitlines()
    assert extracted_lines[0] == "date | vendor | total"
    assert len(extracted_lines) == 21  # header + 20 data rows

    renamed = tmp_path / "renamed.csv"
    p.rename(renamed)
    renamed.unlink()


def test_pdf_text_extractor_does_not_invoke_ocr(tmp_path: Path) -> None:
    class _SpyOcr(OcrEngine):
        called = False

        def ocr_image_result(self, image, lang: str = "eng") -> OcrOutput:
            self.called = True
            return OcrOutput(text="", success=True)

    spy = _SpyOcr()
    p = _create_text_pdf(
        tmp_path / "text_doc.pdf",
        "Electricity Bill Consumer Number 123456789 Amount Due PKR 8450",
    )
    res = PdfExtractor(ocr_engine=spy).extract(str(p))
    assert res.success is True
    assert res.used_ocr is False
    assert res.page_count == 1
    assert "Electricity Bill" in res.text
    assert spy.called is False

    renamed = tmp_path / "renamed_text.pdf"
    p.rename(renamed)
    renamed.unlink()


def test_pdf_encrypted_corrupt_blank_and_oversize(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    enc = _create_encrypted_pdf(tmp_path / "locked.pdf")
    res_enc = PdfExtractor().extract(str(enc))
    assert res_enc.success is False
    assert res_enc.error_code == "password_protected"

    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"\x99\x00not-a-pdf-header-random-garbage\xff\xfe")
    res_corrupt = PdfExtractor().extract(str(corrupt))
    assert res_corrupt.success is False
    assert res_corrupt.error_code == "corrupt"

    blank = _create_blank_pdf(tmp_path / "blank.pdf")
    res_blank = PdfExtractor().extract(str(blank))
    assert res_blank.success is False
    assert res_blank.error_code in {"no_text", "ocr_unavailable"}

    empty = tmp_path / "zero.txt"
    empty.write_bytes(b"")
    res_empty = TextExtractor().extract(str(empty))
    assert res_empty.success is False
    assert res_empty.error_code == "empty"

    oversize = tmp_path / "big.txt"
    oversize.write_text("This text exceeds our patched tiny size limit.", encoding="utf-8")
    monkeypatch.setattr("app.extractors.text_extractor.get_max_file_size_bytes", lambda _ext: 10)
    res_big = TextExtractor().extract(str(oversize))
    assert res_big.success is False
    assert res_big.error_code == "too_large"

    for idx, f in enumerate((enc, corrupt, blank, empty, oversize)):
        target = tmp_path / f"cleanup_{idx}{f.suffix}"
        f.rename(target)
        target.unlink()


def test_pdf_scanned_reports_ocr_unavailable_when_missing(tmp_path: Path) -> None:
    class _MissingOcr(OcrEngine):
        def resolve_executable(self):
            return None

    scanned = _create_scanned_pdf(tmp_path / "scanned.pdf", "TAX RECEIPT 2026 PAID IN FULL")
    res = PdfExtractor(ocr_engine=_MissingOcr()).extract(str(scanned))
    assert res.success is False
    assert res.error_code == "ocr_unavailable"

    renamed = tmp_path / "renamed_scanned.pdf"
    scanned.rename(renamed)
    renamed.unlink()


@pytest.mark.skipif(not _HAS_TESSERACT, reason="Tesseract OCR executable not found")
def test_ocr_scanned_pdf_and_images_when_tesseract_present(tmp_path: Path) -> None:
    scanned = _create_scanned_pdf(
        tmp_path / "scanned_ocr.pdf",
        "INVOICE NUMBER 88421 TOTAL AMOUNT DUE 5000",
    )
    res_pdf = PdfExtractor().extract(str(scanned))
    assert res_pdf.success is True
    assert res_pdf.used_ocr is True

    text_img = _create_text_image(
        tmp_path / "doc_image.png",
        "ELECTRICITY STATEMENT ACCOUNT 992104",
    )
    res_img = ImageExtractor().extract(str(text_img))
    assert res_img.success is True
    assert res_img.used_ocr is True

    photo = _create_photo_like_image(tmp_path / "photo.png")
    res_photo = ImageExtractor().extract(str(photo))
    assert res_photo.success is False
    assert res_photo.error_code == "no_text"

    for idx, f in enumerate((scanned, text_img, photo)):
        target = tmp_path / f"ocr_clean_{idx}{f.suffix}"
        f.rename(target)
        target.unlink()


def test_registry_supports_only_configured_extensions() -> None:
    reg = ExtractorRegistry()
    assert reg.get_extractor(".PDF") is not None
    assert reg.get_extractor(".docx") is not None
    assert reg.get_extractor(".exe") is None


def test_pdfium_8_threads_over_3_scanned_pdfs_no_crash(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    class _MockOcr(OcrEngine):
        def ocr_image_result(self, image, lang: str = "eng") -> OcrOutput:
            return OcrOutput(
                text="K-ELECTRIC CONSUMER NUMBER 12345678 UNITS CONSUMED 310",
                success=True,
            )

    pdfs = [
        _create_scanned_pdf(tmp_path / f"scan_{i}.pdf", f"Scanned invoice document {i}")
        for i in range(3)
    ]
    extractor = PdfExtractor(ocr_engine=_MockOcr())

    def _run(idx: int) -> bool:
        res = extractor.extract(str(pdfs[idx % 3]))
        return res.success and res.used_ocr

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_run, range(24)))

    assert all(outcomes)
    for idx, p in enumerate(pdfs):
        target = tmp_path / f"thread_clean_{idx}.pdf"
        p.rename(target)
        target.unlink()
