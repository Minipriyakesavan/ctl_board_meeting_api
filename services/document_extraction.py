"""Text extraction per file type (docs/spec/02-meetings-documents.md, W2-03).
Returns a list of (page_number | None, text) — one entry per page/slide/sheet, or a single
entry for formats with no page concept (DOCX, legacy DOC).
"""

from __future__ import annotations

import io
import re
import subprocess
from pathlib import Path

import olefile
import pymupdf as fitz
import pymupdf4llm
import pytesseract
import xlrd
from docx import Document as DocxDocument
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation

Pages = list[tuple[int | None, str]]

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_SUP_SUB_RE = re.compile(r"</?su[bp]>", re.IGNORECASE)


def _clean_markdown(text: str) -> str:
    """pymupdf4llm embeds raw HTML for things plain Markdown can't express inside a table cell
    (forced line breaks, picture-caption markers, super/subscript) — real for structured data,
    but ctl-board-ui's renderer (src/ui/markdown.tsx) treats Markdown as plain text, not HTML, so
    these would otherwise show as literal "<br>" noise instead of being invisible/converted.
    """
    text = _HTML_COMMENT_RE.sub("", text)
    text = _BR_RE.sub(" ", text)
    text = _SUP_SUB_RE.sub("", text)
    return text


def extract_pdf(path: Path) -> Pages:
    """pymupdf4llm (already a dependency, pulled in alongside pymupdf) extracts each page as
    Markdown — headings, bold and tables detected from the PDF's own font/layout, not guessed —
    instead of plain get_text()'s flat wall of text. ctl-board-ui's DocumentViewer renders this
    Markdown directly (see src/ui/markdown.tsx). Dense, irregular tables (e.g. a packed financial
    benchmark sheet) can still come out as a malformed pipe table pymupdf4llm itself couldn't
    fully reconstruct — that's a pymupdf4llm layout-detection limit, not something cleaned up
    here; it still reads as plain text with real line breaks, just not a <table>.
    """
    pages: Pages = []
    with fitz.open(path) as doc:  # type: ignore[no-untyped-call]  # PyMuPDF ships no stubs
        for i in range(doc.page_count):
            text = _clean_markdown(pymupdf4llm.to_markdown(doc, pages=[i], show_progress=False).strip())
            if not text:
                # Scanned page, no embedded text layer — OCR it (W2-03).
                page = doc[i]
                pixmap = page.get_pixmap(dpi=200)
                image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                text = pytesseract.image_to_string(image).strip()
            if text:
                pages.append((i + 1, text))
    return pages


def extract_docx(path: Path) -> Pages:
    doc = DocxDocument(str(path))
    blocks = []
    for p in doc.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name or "").lower() if p.style else ""
        if style.startswith("heading") or style == "title":
            blocks.append(f"## {text}")
        elif p.runs and all(r.bold for r in p.runs if r.text.strip()):
            blocks.append(f"**{text}**")
        else:
            blocks.append(text)
    # Blank line between paragraphs (not a single "\n") — a real paragraph boundary the viewer
    # can render as a visual break, not just a line-wrap (see ctl-board-ui's DocumentViewer).
    full = "\n\n".join(blocks)
    return [(None, full)] if full.strip() else []


def extract_doc_legacy(path: Path) -> Pages:
    """Legacy binary .doc — antiword, not LibreOffice (one file in the corpus doesn't justify
    a ~300MB LibreOffice install).
    """
    result = subprocess.run(["antiword", str(path)], capture_output=True, text=True, timeout=30, check=False)
    text = result.stdout.strip()
    return [(None, text)] if text else []


def extract_pptx(path: Path) -> Pages:
    prs = Presentation(str(path))
    pages: Pages = []
    for i, slide in enumerate(prs.slides, start=1):
        texts = [s.text_frame.text for s in slide.shapes if s.has_text_frame]
        text = "\n\n".join(t for t in texts if t.strip())
        if text.strip():
            pages.append((i, text))
    return pages


def extract_xlsx(path: Path) -> Pages:
    wb = load_workbook(str(path), data_only=True, read_only=True)
    pages: Pages = []
    try:
        for i, ws in enumerate(wb.worksheets, start=1):
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) for c in row if c is not None]
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                pages.append((i, f"Sheet: {ws.title}\n" + "\n".join(rows)))
    finally:
        wb.close()  # read-only workbooks keep the file open until closed
    return pages


def extract_xls(path: Path) -> Pages:
    wb = xlrd.open_workbook(str(path))
    pages: Pages = []
    for i, sh in enumerate(wb.sheets(), start=1):
        rows = []
        for r in range(sh.nrows):
            cells = [str(c) for c in sh.row_values(r) if c not in ("", None)]
            if cells:
                rows.append(" | ".join(cells))
        if rows:
            pages.append((i, f"Sheet: {sh.name}\n" + "\n".join(rows)))
    return pages


# MAPI property streams in an Outlook .msg; "001F" = UTF-16 text, "001E" = 8-bit text.
_MSG_FIELDS = [("Subject", "0037"), ("From", "0C1A"), ("To", "0E04"), ("Cc", "0E03"), ("", "1000")]


def extract_msg(path: Path) -> Pages:
    with olefile.OleFileIO(str(path)) as ole:

        def prop(tag: str) -> str:
            for suffix, enc in (("001F", "utf-16-le"), ("001E", "cp1252")):
                name = f"__substg1.0_{tag}{suffix}"
                if ole.exists(name):
                    raw: bytes = ole.openstream(name).read()
                    return raw.decode(enc, errors="replace").rstrip("\x00").strip()
            return ""

        parts = []
        for label, tag in _MSG_FIELDS:
            value = prop(tag)
            if value:
                parts.append(f"**{label}:** {value}" if label else value)
    text = "\n\n".join(parts)
    return [(None, text)] if text.strip() else []


_EXTRACTORS = {
    ".pdf": extract_pdf,
    ".docx": extract_docx,
    ".doc": extract_doc_legacy,
    ".pptx": extract_pptx,
    ".xlsx": extract_xlsx,
    ".xls": extract_xls,
    ".msg": extract_msg,
}

_MAX_CHUNK_CHARS = 1500


def _split_oversized(page_number: int | None, text: str) -> Pages:
    """DOCX is one page for the whole document and XLSX one per sheet — either can be far
    bigger than a PDF page. Split on line boundaries so one chunk never blows the LLM's context
    budget (app/services/assistant_service.py sizes its context to this).
    """
    if len(text) <= _MAX_CHUNK_CHARS:
        return [(page_number, text)]
    windows: Pages = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines():
        if current_len + len(line) > _MAX_CHUNK_CHARS and current:
            windows.append((page_number, "\n".join(current)))
            current, current_len = [], 0
        current.append(line)
        current_len += len(line) + 1
    if current:
        windows.append((page_number, "\n".join(current)))
    return windows


def extract_text(path: Path) -> Pages:
    extractor = _EXTRACTORS.get(path.suffix.lower())
    if extractor is None:
        raise ValueError(f"No extractor for {path.suffix}")
    pages = extractor(path)
    return [window for page_number, text in pages for window in _split_oversized(page_number, text)]
