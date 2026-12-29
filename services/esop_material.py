"""The ESOP Association's "ESOP Fiduciary Rules", shown on the Board protocol page next to CTL's own
protocol, always with its source link.

The app never fetches it while someone is reading (no external calls at runtime). An administrator
copies it in once with `python -m app.services.esop_material`, which stores it in
app/reference/esop_fiduciary_rules.md with the source and the date it was copied. If that copy is
missing or empty, the page says so and still offers the link to the original.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

TITLE = "ESOP Fiduciary Rules"
PUBLISHER = "The ESOP Association"
SOURCE_URL = "https://www.esopassociation.org/articles/esop-fiduciary-rules"
FILE = Path(__file__).resolve().parent.parent / "reference" / "esop_fiduciary_rules.md"
NOT_COPIED = (
    "The ESOP Association’s guide could not be retrieved, so it is not shown here. "
    "Open it on the ESOP Association website with the link above."
)

_HEADINGS = {"h2", "h3", "h4", "h5", "h6"}


class _Body(HTMLParser):
    """Markdown from the article body: headings become sections; paragraphs and lists stay."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0  # <div> depth inside the body; 0 = not in it
        self.blocks: list[str] = []
        self.text = ""
        self.kind = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.depth == 0:
            # Only the first body block: later ones are the site's menus.
            if not self.blocks and tag == "div" and "field--name-body" in (dict(attrs).get("class") or ""):
                self.depth = 1
            return
        if tag == "div":
            self.depth += 1
        elif tag in _HEADINGS or tag in ("p", "li"):
            self._flush()
            self.kind = tag
        elif tag in ("strong", "b"):
            self.text += "**"
        elif tag == "br":
            self.text += " "

    def handle_endtag(self, tag: str) -> None:
        if self.depth == 0:
            return
        if tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self._flush()
        elif tag in _HEADINGS or tag in ("p", "li"):
            self._flush()
        elif tag in ("strong", "b"):
            self.text += "**"

    def handle_data(self, data: str) -> None:
        if self.depth:
            self.text += data

    def _flush(self) -> None:
        text = re.sub(r"\s+", " ", self.text.replace("\xa0", " ")).strip().replace("****", "")
        if text and text != "**":
            if self.kind in _HEADINGS:
                self.blocks.append("## " + text.replace("**", ""))
            elif self.kind == "li":
                self.blocks.append("- " + text)
            else:
                self.blocks.append(text)
        self.text, self.kind = "", ""


def to_markdown(html: str, retrieved: date) -> str:
    """The stored copy: title, source and date, then the article body as sections."""
    parser = _Body()
    start = html.find("node--view-mode-full")  # the article itself, after the site menus
    parser.feed(html[start:] if start >= 0 else html)
    if not parser.blocks:
        raise ValueError("the article text was not found on the page")
    body = "\n\n".join(parser.blocks)
    body = re.sub(r"\n\n(?=- )", "\n", body)  # list items stay together
    return (
        f"# {TITLE}\n<!-- source: {SOURCE_URL} -->\n<!-- retrieved: {retrieved.isoformat()} -->\n\n{body}\n"
    )


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252")  # the page mixes in Windows quote marks


def fetch(today: date | None = None) -> str:
    r = httpx.get(SOURCE_URL, follow_redirects=True, timeout=30, headers={"User-Agent": "CTL board portal"})
    r.raise_for_status()
    return to_markdown(unescape(_decode(r.content)) if False else _decode(r.content), today or date.today())


def sections(markdown: str) -> list[dict[str, str]]:
    """Intro plus one section per "## " heading; headings with nothing under them are dropped."""
    parts = re.split(r"^## ", markdown, flags=re.M)
    intro = re.sub(r"^#.*\n|<!--.*?-->\n?", "", parts[0]).strip()
    out = [{"id": "esop-introduction", "title": "Introduction", "text": intro}] if intro else []
    for part in parts[1:]:
        head, _, text = part.partition("\n")
        if text.strip():
            sid = "esop-" + re.sub(r"[^a-z0-9]+", "-", head.lower()).strip("-")
            out.append({"id": sid, "title": head.strip(), "text": text.strip()})
    return out


def material() -> dict[str, Any]:
    """What the Board protocol page shows; `message` instead of sections when there is no copy."""
    base: dict[str, Any] = {"title": TITLE, "publisher": PUBLISHER, "url": SOURCE_URL}
    raw = FILE.read_text(encoding="utf-8") if FILE.exists() else ""
    found = sections(raw) if raw.strip() else []
    if not found:
        return {**base, "retrieved": None, "sections": [], "message": NOT_COPIED}
    when = re.search(r"<!-- retrieved: (\d{4}-\d{2}-\d{2}) -->", raw)
    retrieved = date.fromisoformat(when.group(1)) if when else None
    return {
        **base,
        "retrieved": f"{retrieved:%B} {retrieved.day}, {retrieved.year}" if retrieved else None,
        "sections": found,
        "message": None,
    }


def main() -> int:
    try:
        text = fetch()
    except (httpx.HTTPError, ValueError) as e:
        print(f"Could not copy {TITLE} from {SOURCE_URL}: {e}. The existing copy (if any) is unchanged.")
        return 1
    FILE.write_text(text, encoding="utf-8")
    print(f"Copied {TITLE} ({len(sections(text))} sections) to {FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
