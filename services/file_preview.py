"""What to show when someone opens an uploaded file (agenda file, reports, consolidated report):
a PDF shows its own pages; Word, PowerPoint and Excel show their text; anything else says
plainly that there is no preview and offers the download."""

from __future__ import annotations

import tempfile
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.services.document_extraction import extract_text

TEXT_TYPES = (".docx", ".pptx", ".xlsx", ".xls", ".doc")
NO_PREVIEW = "There is no preview for this file. Download it to open it on your computer."
NO_TEXT = (
    "There is no text preview for this file: its text could not be read (it may be a scanned "
    "image). Download it to open it on your computer."
)

# ponytail: in-process cache of the last 16 files' text (uploads never change; a new upload is a
# new id). Move to a column if previews of large decks get slow after restarts.
_cache: OrderedDict[int, list[str]] = OrderedDict()
_CACHE_SIZE = 16


def extract(filename: str, data: bytes) -> list[str]:
    """The file's text in paragraphs (the readers need a file on disk)."""
    suffix = Path(filename).suffix.lower()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"file{suffix}"
        path.write_bytes(data)
        return [t for _, t in extract_text(path) if t.strip()]


def _text(file_id: int, filename: str, load: Callable[[], bytes]) -> list[str]:
    if file_id in _cache:
        _cache.move_to_end(file_id)
        return _cache[file_id]
    paragraphs = extract(filename, load())
    _cache[file_id] = paragraphs
    if len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return paragraphs


def preview(file_id: int, filename: str, load: Callable[[], bytes]) -> dict[str, Any]:
    """{"kind": "pdf" | "text" | "none", "paragraphs": [...], "message": str | None}."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return {"kind": "pdf", "paragraphs": [], "message": None}
    if suffix not in TEXT_TYPES:
        return {"kind": "none", "paragraphs": [], "message": NO_PREVIEW}
    try:
        paragraphs = _text(file_id, filename, load)
    except Exception:  # a damaged file, or a reader missing on the server: say so, offer the file
        paragraphs = []
    if not paragraphs:
        return {"kind": "none", "paragraphs": [], "message": NO_TEXT}
    return {"kind": "text", "paragraphs": paragraphs, "message": None}
