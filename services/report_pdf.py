"""Renders a report (same row shape app/routers/demo.py's generate_report returns) to a real
PDF — using pymupdf (already a dependency for document extraction, see
app/services/document_extraction.py) instead of adding a new PDF-generation library.
"""

from __future__ import annotations

from typing import Any

import pymupdf as fitz

_MARGIN = 50
_PAGE_WIDTH, _PAGE_HEIGHT = fitz.paper_size("a4")
_CONTENT_WIDTH = _PAGE_WIDTH - 2 * _MARGIN
_SECONDARY = (0.37, 0.39, 0.42)
_PRIMARY = (0.706, 0.455, 0.055)


class _Writer:
    def __init__(self) -> None:
        self.doc = fitz.open()  # type: ignore[no-untyped-call]  # PyMuPDF ships no stubs
        self.page = self.doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
        self.y: float = _MARGIN

    def text(self, text: str, fontsize: float, color: tuple[float, float, float] = (0, 0, 0)) -> None:
        """Always wraps within the page's content width via insert_textbox — insert_text (no
        wrapping) ran long titles/pills straight off the page edge, so every line goes through
        this instead, single-line or not.
        """
        self._ensure_space(fontsize * 2)
        box_height = _PAGE_HEIGHT - _MARGIN - self.y
        rect = fitz.Rect(  # type: ignore[no-untyped-call]
            _MARGIN, self.y, _MARGIN + _CONTENT_WIDTH, self.y + box_height
        )
        leftover = self.page.insert_textbox(rect, text, fontsize=fontsize, color=color)
        used = box_height - max(leftover, 0)
        self.y += used + 4

    def _ensure_space(self, needed: float) -> None:
        if self.y + needed > _PAGE_HEIGHT - _MARGIN:
            self.page = self.doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
            self.y = _MARGIN


def render_report_pdf(title: str, subtitle: str, rows: list[dict[str, Any]]) -> bytes:
    w = _Writer()
    w.text("CTL LTD · BOARD REPORT", 10, _PRIMARY)
    w.text(title, 20)
    if subtitle:
        w.text(subtitle, 11, _SECONDARY)
    w.y += 10

    if not rows:
        w.text("Nothing matches these filters.", 12, _SECONDARY)

    for row in rows:
        w.y += 8
        w.text(f"{row['title']}  [{row['pill']}]", 13)
        if row.get("meta"):
            w.text(row["meta"], 9, _SECONDARY)
        if row.get("body"):
            w.text(row["body"], 10)

    return bytes(w.doc.tobytes())  # type: ignore[no-untyped-call]  # PyMuPDF ships no stubs
