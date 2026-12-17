from dataclasses import dataclass
from collections.abc import Iterator
from pathlib import Path

import pymupdf as fitz
from docx import Document as open_docx
from docx.document import Document as DocxDocumentType
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.shapes.base import BaseShape


class ExtractionError(Exception):
    """A safe, user-displayable explanation for why extraction failed."""


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    content: str


def _require_text(pages: list[ExtractedPage], file_type: str) -> list[ExtractedPage]:
    if not pages:
        raise ExtractionError(f"The {file_type.upper()} document contains no pages to extract.")
    if not any(page.content.strip() for page in pages):
        if file_type == "pdf":
            raise ExtractionError("No selectable text was found in this PDF. Scanned PDFs require OCR, which is not available.")
        raise ExtractionError(f"No extractable text was found in this {file_type.upper()} document.")
    return pages


def extract_pdf(file_path: str | Path) -> list[ExtractedPage]:
    try:
        with fitz.open(file_path) as pdf:
            if pdf.needs_pass:
                raise ExtractionError("Password-protected PDFs are not supported.")
            pages = [ExtractedPage(index + 1, page.get_text("text")) for index, page in enumerate(pdf)]
    except ExtractionError:
        raise
    except (fitz.FileDataError, RuntimeError, ValueError, OSError):
        raise ExtractionError("Could not read this PDF. It may be corrupted or malformed.") from None
    return _require_text(pages, "pdf")


def _docx_blocks(document: DocxDocumentType) -> Iterator[Paragraph | Table]:
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, document)
        elif isinstance(child, CT_Tbl):
            yield Table(child, document)


def sections(text: str, limit: int = 2800):
    if not text:
        yield ""
    start = 0
    while start < len(text):
        end = start + limit
        if end < len(text):
            for delimiter in ("\r\n\r\n", "\n\n", "\n", " "):
                pos = text.rfind(delimiter, start + limit // 2, end)
                if pos >= 0:
                    end = pos + len(delimiter)
                    break
        yield text[start:end]
        start = end


def extract_docx(file_path: str | Path) -> list[ExtractedPage]:
    try:
        document = open_docx(file_path)
        groups = []
        blocks: list[str] = []
        for block in _docx_blocks(document):
            if isinstance(block, Paragraph):
                text = block.text
                if text:
                    if block.style and block.style.name.startswith("Heading") and blocks:
                        groups.append("\n".join(blocks))
                        blocks = []
                    blocks.append(text)
            else:
                rows = ["\t".join(cell.text.replace("\n", " / ") for cell in row.cells) for row in block.rows]
                table_text = "\n".join(rows)
                if table_text.strip():
                    blocks.append(table_text)
    except Exception:
        raise ExtractionError("Could not read this DOCX document. It may be corrupted or malformed.") from None
    groups.append("\n".join(blocks))
    parts = (part for group in groups for part in sections(group))
    return _require_text([ExtractedPage(i, part) for i, part in enumerate(parts, 1)], "docx")


def _shape_text(shape: BaseShape) -> list[str]:
    if getattr(shape, "has_table", False):
        return ["\t".join(cell.text for cell in row.cells) for row in shape.table.rows]
    if getattr(shape, "has_text_frame", False):
        return [shape.text] if shape.text else []
    if hasattr(shape, "shapes"):
        return [text for child in shape.shapes for text in _shape_text(child)]
    return []


def extract_pptx(file_path: str | Path) -> list[ExtractedPage]:
    try:
        presentation = Presentation(file_path)
        pages = [
            ExtractedPage(index + 1, "\n".join(text for shape in slide.shapes for text in _shape_text(shape)))
            for index, slide in enumerate(presentation.slides)
        ]
    except Exception:
        raise ExtractionError("Could not read this PPTX presentation. It may be corrupted or malformed.") from None
    return _require_text(pages, "pptx")


def extract_txt(file_path: str | Path) -> list[ExtractedPage]:
    try:
        with Path(file_path).open("r", encoding="utf-8-sig", newline="") as text_file:
            content = text_file.read()
    except UnicodeDecodeError:
        raise ExtractionError("Could not decode this TXT file as UTF-8 text.") from None
    except OSError:
        raise ExtractionError("Could not read this TXT file.") from None
    return _require_text([ExtractedPage(i, part) for i, part in enumerate(sections(content), 1)], "txt")


def extract_document(file_path: str | Path, file_type: str) -> list[ExtractedPage]:
    extractors = {
        "pdf": extract_pdf,
        "docx": extract_docx,
        "pptx": extract_pptx,
        "txt": extract_txt,
    }
    extractor = extractors.get(file_type.lower())
    if extractor is None:
        raise ExtractionError("This document format is not supported for text extraction.")
    return extractor(file_path)
