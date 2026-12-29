"""The board protocol and ERISA fiduciary oversight guide (app/reference/board_protocol.md), given
by the client in November 2026. Readable at any time on the Board protocol page, and the
assistant adds the matching sections to its context when a question is about governance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROTOCOL_FILE = Path(__file__).resolve().parent.parent / "reference" / "board_protocol.md"
SOURCE_NAME = "Board protocol and ERISA oversight"

_STOP = set(
    "the and for with that this what when where which who whom how does did are was were has have "
    "had our your their they them you can could should would will shall may might must about into "
    "from than then there here also only just any all each every its it's not but yes board "
    "meeting meetings".split()
)
# A question is about governance only if it names one of these, or asks what the board should
# or must do. Otherwise questions about a meeting's minutes, executive session or valuation
# report are about the documents, and the protocol would crowd them out.
_GOVERNANCE = re.compile(
    r"\b(erisa|fiduciar\w*|co-fiduciar\w*|trustee\w*|settlor|quorum|bylaws?|protocol|governance)\b"
    r"|\b(should|must|duty|duties|required|responsibilit\w*|supposed to|allowed to)\b"
    r"|\b(does|do|can|may|is) (the )?(board|directors?)\b",
    re.I,
)
# Words that make a section a strong match.
_STRONG = {
    "erisa",
    "fiduciary",
    "fiduciaries",
    "trustee",
    "settlor",
    "quorum",
    "esop",
    "appraiser",
    "valuation",
    "conflict",
    "conflicts",
    "executive",
    "session",
    "protocol",
    "governance",
    "co-fiduciary",
    "dol",
    "minutes",
    "bylaws",
    "consent",
    "adjournment",
    "repurchase",
    "stock",
    "price",
    "shares",
    "projections",
    "insurance",
    "liability",
    "sars",
    "notice",
    "directors",
}


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    text: str  # markdown


@lru_cache(maxsize=1)
def load() -> tuple[str, tuple[Section, ...]]:
    """(document title, sections). The text before the first "## " is the introduction."""
    raw = PROTOCOL_FILE.read_text(encoding="utf-8")
    title = raw.splitlines()[0].lstrip("# ").strip()
    parts = re.split(r"^## ", raw, flags=re.M)
    intro = parts[0].split("\n", 1)[1].strip()
    sections = [Section("introduction", "Introduction", intro)]
    for part in parts[1:]:
        head, _, body = part.partition("\n")
        sid = re.sub(r"[^a-z0-9]+", "-", head.lower()).strip("-")
        sections.append(Section(sid, head.strip(), body.strip()))
    return title, tuple(sections)


def plain(text: str) -> str:
    return text.replace("**", "").replace("*", "")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z'-]{2,}", text.lower()) if w not in _STOP}


def search(question: str, limit: int = 2) -> list[Section]:
    """The sections that best match the question, or none when it isn't about governance."""
    asked = _words(question)
    if not asked or not _GOVERNANCE.search(question):
        return []
    scored = []
    for s in load()[1]:
        words = _words(s.title + " " + s.text)
        hits = asked & words
        score = len(hits) + 2 * len(asked & _words(s.title)) + 2 * len(hits & _STRONG)
        if score >= 3 and hits & _STRONG:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:limit]]
