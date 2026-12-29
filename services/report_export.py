"""A report written in Ask the assistant as a Word file (python-docx, from the report's simple
markdown). Also the email that carries it to the recipients."""

from __future__ import annotations

import io
import re

from docx import Document

from app.services import renditions

_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _runs(paragraph, text: str) -> None:  # type: ignore[no-untyped-def]  # python-docx has no stubs
    """**bold** parts become bold; everything else stays as written."""
    for i, part in enumerate(_BOLD.split(text)):
        if part:
            paragraph.add_run(part).bold = i % 2 == 1


_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")  # |---|:--:|


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table(doc, rows: list[str]) -> None:  # type: ignore[no-untyped-def]
    """A markdown pipe table as a real Word table, the first row as the header (bold)."""
    data = [_cells(r) for r in rows if not _SEPARATOR.match(r.strip())]
    if not data:
        return
    width = max(len(r) for r in data)
    table = doc.add_table(rows=len(data), cols=width)
    table.style = "Table Grid"
    for i, row in enumerate(data):
        for j in range(width):
            cell = table.cell(i, j)
            _runs(cell.paragraphs[0], row[j] if j < len(row) else "")
            if i == 0:
                for run in cell.paragraphs[0].runs:
                    run.bold = True


def _list_style(raw: str, kind: str) -> str:
    """Two or more spaces of indent: the second list level."""
    indent = len(raw) - len(raw.lstrip(" "))
    return f"List {kind} 2" if indent >= 2 else f"List {kind}"


def docx_bytes(title: str, body: str) -> bytes:
    doc = Document()
    lines = body.splitlines()
    if not any(line.startswith("# ") for line in lines[:3]):
        doc.add_heading(title, 0)
    table: list[str] = []
    for raw in [*lines, ""]:  # the blank line at the end closes a table that ends the report
        line = raw.rstrip()
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        if table:
            _table(doc, table)
            table = []
        if not line.strip():
            continue
        heading = re.match(r"^(#{1,6}) (.*)", line)
        if heading:
            doc.add_heading(heading.group(2).strip(), min(len(heading.group(1)) - 1, 4))
        elif re.match(r"\s*[-*] ", line):
            _runs(doc.add_paragraph(style=_list_style(raw, "Bullet")), re.sub(r"^\s*[-*] ", "", line))
        elif re.match(r"\s*\d+[.)] ", line):
            _runs(doc.add_paragraph(style=_list_style(raw, "Number")), re.sub(r"^\s*\d+[.)] ", "", line))
        else:
            _runs(doc.add_paragraph(), line)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _plain(text: str) -> str:
    """Markdown marks off: '**June**' -> 'June', '## Cash' -> 'Cash', '- item' -> 'item'. The
    chat's citations ('[3]') point at its source list, which a spreadsheet doesn't have."""
    text = re.sub(r"^\s*(#{1,6}|[-*]|\d+[.)])\s+", "", text)
    text = re.sub(r"\s*\[\d+\](\s*(&|and|,)\s*\[\d+\])*", "", text)
    return text.replace("**", "").strip()


def _value(text: str) -> str | float | int:
    """'3,900' -> 3900, '12.5' -> 12.5; money and words stay text, as written."""
    t = _plain(text)
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+|-?\d+", t):
        return int(t.replace(",", ""))
    if re.fullmatch(r"-?\d+\.\d+", t):
        return float(t)
    return t


def xlsx_bytes(title: str, body: str) -> bytes:
    """An answer as a spreadsheet: each Markdown table on its own sheet, the header bold. An
    answer with no table goes on one sheet, a line per row."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    tables: list[list[list[str]]] = []
    rows: list[str] = []
    for line in [*body.splitlines(), ""]:
        if line.strip().startswith("|"):
            rows.append(line)
        elif rows:
            data = [_cells(r) for r in rows if not _SEPARATOR.match(r.strip())]
            tables.append(data)
            rows = []
    book = Workbook()
    sheet = book.worksheets[0]
    if not tables:
        sheet.title = "Answer"
        for line in body.splitlines():
            if _plain(line):
                sheet.append([_plain(line)])
        sheet.column_dimensions["A"].width = 100
    for n, data in enumerate(tables):
        if n:
            sheet = book.create_sheet()
        sheet.title = f"Table {n + 1}" if len(tables) > 1 else (_plain(title)[:31] or "Table")
        for row in data:
            sheet.append([_value(c) for c in row])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for i, col in enumerate(sheet.columns, start=1):  # wide enough to read, not past a screen
            width = max(len(str(c.value or "")) for c in col)
            sheet.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 60)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def file_name(title: str, ext: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', " ", title).strip() or "Report"
    return f"{clean[:100]}.{ext}"


def pdf_bytes(docx: bytes) -> bytes:
    """Raises renditions.RenditionError when LibreOffice can't make it."""
    return renditions.convert("report.docx", docx)


def files(title: str, body: str) -> tuple[list[tuple[str, str, bytes]], bool]:
    """What goes with a sent report: the Word file only (CTL's choice, 8 Dec 2026).
    Returns (files, pdf_made) — pdf_made is always False now."""
    word = docx_bytes(title, body)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return [(file_name(title, "docx"), mime, word)], False


def email(author: str, title: str, link: str) -> tuple[str, str]:
    """(subject, body) — a short note; the report itself is in the attachment and the app."""
    return (
        f"Report from {author}: {title}",
        f"{author} sent you a report: “{title}”.\n\n"
        f"It is attached as a Word file. You can also read it in the CTL Board app:\n{link}\n",
    )


def outcome(status: str, recipient: str) -> str:
    """One sentence for the writer (and the audit log) on what happened to the email."""
    return {
        "sent": f"It was emailed to {recipient} with the Word file.",
        "not_set_up": "It was not emailed, because email is not set up on the server yet.",
        "no_email": f"It was not emailed: {recipient} has no email address in People.",
    }.get(status, f"The email to {recipient} could not be sent; they can still read it in the app.")
