"""Turn the chair's uploaded agenda file into proposed agenda items (no AI: plain rules).

Real agendas come two ways: one paragraph per item ("Status of the Company – Hassan Zahran –
15 Minutes"), or a numbered list whose items wrap onto several lines (old .doc files). Nothing
reaches the agenda until the chair ticks the items and clicks Add — that is the approval step.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

from app.services.document_extraction import extract_text

DEFAULT_MINUTES = 10
NO_PRESENTER = "To be confirmed"

_NUMBERED = re.compile(r"^\s*(\d{1,2})[.)]\s+(.*)$")
_SKIP = re.compile(
    r"^(agenda\b|.*\bagenda for\b|.*board meeting (beginning|starting) at\b|.*\bmeeting to end\b|"
    r"adjourn|dinner\b|leave\s+at\b|in lieu of\b|items? \d+.*optional)",
    re.I,
)
_BREAK = re.compile(r"^[-–—\s]*\(?\s*break\b", re.I)
_DASH = re.compile(r"\s*[–—]\s*|\s+-\s*|\s*-\s+|-(?=\d)")
_HOURS = re.compile(r"\(?\s*(\d+(?:\.\d+)?)\s*hours?\s*\)?", re.I)
_HM = re.compile(r"\(?\s*(\d+):(\d{2})\s*(?:min(?:ute)?s?)\.?\s*\)?", re.I)
_MINS = re.compile(r"\(?\s*(\d{1,3})\s*min(?:ute)?s?\.?\s*\)?", re.I)
_RANGE = re.compile(r"\(\s*(\d{1,2}):(\d{2})\s*(?:[–—-]|to)\s*(\d{1,2}):(\d{2})\s*(?:[AP]M)?\s*\)", re.I)


def _clean(s: str) -> str:
    s = s.replace("**", "").replace("�", "–")
    s = re.sub(r"^#+\s*", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def _logical_lines(text: str) -> list[str]:
    """One string per agenda line; a numbered item's wrapped lines are joined back together."""
    raw = [line.rstrip() for line in text.splitlines()]
    numbered = sum(1 for line in raw if _NUMBERED.match(line)) >= 2
    out: list[str] = []
    joining = False
    for line in raw:
        if not line.strip() or not re.search(r"[A-Za-z]", line):
            joining = False
            continue
        m = _NUMBERED.match(line)
        if m:
            out.append(m.group(2))
            joining = True
        elif (
            numbered
            and joining
            and line[:1].isspace()
            and not _BREAK.match(line.strip())
            and not _SKIP.match(_clean(line))
        ):
            out[-1] += " " + line.strip()
        else:
            joining = False
            # In a numbered agenda, lines without a number are notes, breaks and headings.
            if not numbered:
                out.append(line)
    return [c for c in (_clean(o) for o in out) if c]


def _minutes(line: str) -> tuple[int | None, str]:
    """The item's length and the line without it. Uses the last length given on the line."""
    for pattern in (_HM, _HOURS, _MINS, _RANGE):
        found = list(pattern.finditer(line))
        if found:
            m = found[-1]
            g = m.groups()
            if pattern is _HM:
                minutes = int(g[0]) * 60 + int(g[1])
            elif pattern is _HOURS:
                minutes = round(float(g[0]) * 60)
            elif pattern is _MINS:
                minutes = int(g[0])
            else:
                minutes = (int(g[2]) * 60 + int(g[3])) - (int(g[0]) * 60 + int(g[1]))
            if minutes <= 0:  # "(2:50 to 3:00)" read on a 12-hour clock across noon
                minutes += 12 * 60
            rest = (line[: m.start()] + line[m.end() :]).strip()
            return minutes, rest
    return None, line


def _is_name(segment: str) -> bool:
    words = segment.replace("&", " ").split()
    return (
        1 <= len(words) <= 5
        and not re.search(r"\d", segment)
        and all(w[:1].isupper() or w.lower() in ("and", "de", "van") for w in words)
    )


def _item_type(title: str) -> str:
    t = title.lower()
    if re.search(r"\b(approv|resolution|vote)|^last meeting minutes", t):
        return "decision"
    if re.search(r"\b(presentation|status|report|update|financial performance)", t):
        return "report"
    if re.search(r"\b(introduction|welcome)", t):
        return "information"
    return "discussion"


def parse_agenda(text: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for line in _logical_lines(text):
        if _SKIP.match(line) or _BREAK.match(line):
            continue
        minutes, rest = _minutes(line)
        parts = [p.strip(" .,=:;") for p in _DASH.split(rest)]
        parts = [p for p in parts if p]
        if not parts:
            continue
        presenter = ""
        if len(parts) > 1 and _is_name(parts[-1]):
            presenter = parts.pop()
        title = re.sub(r"[\s–—-]+$", "", " – ".join(parts))[:512]
        if not title:
            continue
        items.append(
            {
                "title": title,
                "presenter": presenter or NO_PRESENTER,
                "minutes": min(max(minutes or DEFAULT_MINUTES, 1), 240),
                "type": _item_type(title),
                "minutes_given": minutes is not None,
            }
        )
    return items


# Agendas are Word or PDF files; old ones are .doc, which board report uploads don't accept.
AGENDA_TYPES = {
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
    ".doc": ("application/msword", b"\xd0\xcf\x11\xe0"),
    ".pdf": ("application/pdf", b"%PDF"),
}


def check_agenda_file(filename: str, data: bytes, max_bytes: int) -> str:
    """Returns the content type; ValueError says what's wrong with the file."""
    ext = filename[filename.rfind(".") :].lower() if "." in filename else ""
    if ext not in AGENDA_TYPES:
        raise ValueError("Upload the agenda as a Word (.docx or .doc) or PDF file.")
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > max_bytes:
        raise ValueError("The file is larger than 100 MB. Save a smaller copy and try again.")
    content_type, magic = AGENDA_TYPES[ext]
    if not data.startswith(magic):
        raise ValueError(f"This doesn't look like a real {ext} file. Check the file and try again.")
    return content_type


def parse_file(filename: str, data: bytes) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / f"agenda{Path(filename).suffix.lower()}"
        path.write_bytes(data)
        pages = extract_text(path)
    return parse_agenda("\n".join(text for _, text in pages))
