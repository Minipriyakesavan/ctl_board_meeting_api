"""Live notes rules (spec 06, CR-01 additions). Pure functions — the router does the I/O.

- Only the note-taker takes notes: the secretary, or the person the secretary or chair assigned
  for that meeting. Without an assignment everyone else gets 404; with one, a clear 403 saying
  who has the notes now (the previous taker's open page must not just fail).
- Sections follow the PUBLISHED agenda. Notes on an item later removed by a republish are kept
  ("no longer on the agenda"), never dropped.
- A save based on an old version is refused (409); so is any save after "End meeting".
- Autosaves are not audited; added/removed decisions and action items and attendance changes are.
- The minutes are built straight from the notes (no AI in this step).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from app.models.motion import DEFAULT_QUORUM
from app.schemas.live_notes import NotesData

SECRETARY = "sec"
CHAIR = "chair"
# Either can hand the note-taking to someone else, so it still works while one of them is away.
ASSIGNERS = (SECRETARY, CHAIR)


def note_taker(assignee: str | None) -> str:
    """Who takes the notes: the person assigned for this meeting, otherwise the secretary."""
    return assignee or SECRETARY


class LiveNotesError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def require(persona_id: str, who: str) -> None:
    if persona_id != who:
        raise LiveNotesError(404, "Not found")


def validate(data: NotesData, item_keys: set[str], personas: set[str]) -> None:
    """Trust boundary: only known agenda items and people."""
    unknown_items = set(data.items) - item_keys
    if unknown_items:
        raise LiveNotesError(400, "These notes refer to an agenda item that does not exist.")
    if set(data.attendance) - personas:
        raise LiveNotesError(400, "Attendance includes someone who is not on the board list.")
    for item in data.items.values():
        for action in item.actions:
            if action.owner and action.owner not in personas:
                raise LiveNotesError(400, "Choose an action item owner from the board list.")


def check_save(stored_version: int, sent_version: int, ended: bool) -> None:
    if ended:
        raise LiveNotesError(409, "The meeting has ended, so the notes are locked.")
    if sent_version != stored_version:
        raise LiveNotesError(
            409,
            "These notes were changed on another device. Reload to see the latest version — "
            "your text is kept below.",
        )


def quorum(attendance: list[str], directors: list[str]) -> dict[str, Any]:
    """Quorum is a majority of the voting directors (the client's protocol: "typically a majority").
    Who votes is set per person on the People page."""
    present = sum(1 for d in directors if d in attendance)
    needed = len(directors) // 2 + 1 if directors else DEFAULT_QUORUM
    return {
        "present": present,
        "directors": len(directors),
        "needed": needed,
        "met": present >= needed,
        "text": f"{present} of {len(directors)} voting directors present — quorum is {needed}"
        + (" (met)" if present >= needed else " (not met yet)"),
    }


def audit_changes(
    old: dict[str, Any],
    new: dict[str, Any],
    secretary: str,
    meeting_title: str,
    names: dict[str, str],
    titles: dict[str, str],
) -> list[str]:
    """Plain sentences for what changed between two saves — not every keystroke."""
    out: list[str] = []
    at = f"the {meeting_title}"
    before, after = set(old.get("attendance", [])), set(new.get("attendance", []))
    for p in sorted(after - before):
        out.append(f"{secretary} marked {names.get(p, p)} present at {at}")
    for p in sorted(before - after):
        out.append(f"{secretary} marked {names.get(p, p)} absent from {at}")
    old_items, new_items = old.get("items", {}), new.get("items", {})
    for key in sorted(set(old_items) | set(new_items)):
        title = titles.get(key, "an agenda item")
        o, n = old_items.get(key, {}), new_items.get(key, {})
        for kind, label in (("decisions", "a decision"), ("actions", "an action item")):
            # Only entries with text count — an empty "Add decision" click isn't a change worth auditing.
            o_ids = {x["id"] for x in o.get(kind, []) if x.get("text", "").strip()}
            n_ids = {x["id"] for x in n.get(kind, []) if x.get("text", "").strip()}
            for _ in n_ids - o_ids:
                out.append(f'{secretary} recorded {label} on "{title}" at {at}')
            for _ in o_ids - n_ids:
                out.append(f'{secretary} removed {label} from "{title}" at {at}')
    return out


def sections(
    published: list[dict[str, Any]], data: dict[str, Any], all_titles: dict[str, str]
) -> dict[str, Any]:
    """Published agenda order, plus any notes on items a republish removed."""
    keys = [str(i["id"]) for i in published]
    removed = [k for k in data.get("items", {}) if k not in keys]
    return {
        "items": [{**i, "key": str(i["id"])} for i in published],
        "removed": [{"key": k, "title": all_titles.get(k, "An earlier agenda item")} for k in removed],
    }


# Decisions and action items written in the notes box (client request, 23 Dec 2026): a line that
# starts with "Decision:" or "Action:" (also as a list bullet or in bold) goes under that item in
# the minutes. An action may name its owner and due date: "Action: Sign the letter - Ali - by
# Jan 30". Copied as written: no AI, nothing guessed beyond a name or a date.
_NOTE_LINE = re.compile(
    r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__)?\s*(decisions?|decided|action\s+items?|actions?)"
    r"\s*(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(.*?)\s*$",
    re.IGNORECASE,
)
_PART_SPLIT = re.compile(r"\s+[-\u2013\u2014]\s+")
_WITH_YEAR = (
    "%Y-%m-%d",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%d %b %Y",
    "%m/%d/%Y",
)
_NO_YEAR = ("%B %d", "%b %d", "%d %B", "%d %b", "%m/%d")


def _plain(text: str) -> str:
    return re.sub(r"\*\*|\+\+|__", "", text).strip()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _owner(part: str, people: Mapping[str, Mapping[str, Any]]) -> str | None:
    """A board member by full name, first name, role or id ("Ali", "CFO", "C.K. Satyapriya")."""
    wanted = _norm(part)
    if not wanted:
        return None
    for pid, p in people.items():
        name, role = str(p.get("name", "")), str(p.get("role", ""))
        first = name.split()[0] if name.split() else ""
        if wanted in {_norm(name), _norm(first), _norm(role), _norm(pid)}:
            return pid
    return None


def _due(part: str, after: date | None) -> date | None:
    """'by Jan 30', 'due 2027-01-30', 'January 30, 2027'. Without a year: the next one from the meeting."""
    s = re.sub(r"^(?:by|due(?:\s+on)?|before)\s+", "", part.strip(), flags=re.IGNORECASE).strip().rstrip(".")
    s = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", s)
    for f in _WITH_YEAR:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    base = after or date.today()
    for f in _NO_YEAR:
        try:
            d = datetime.strptime(f"{s} 2000", f"{f} %Y").date()  # 2000: Feb 29 parses
        except ValueError:
            continue
        try:
            d = d.replace(year=base.year)
            return d if d >= base else d.replace(year=base.year + 1)
        except ValueError:  # Feb 29 in a year without one
            return None
    return None


def from_notes(
    key: str, notes: str, people: Mapping[str, Mapping[str, Any]], meeting_date: date | None
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """(the notes without those lines, decisions, action items) for one agenda item. Action ids
    are stable (the notes are locked once ended), so "mark done" on Home keeps working."""
    kept: list[str] = []
    decisions: list[str] = []
    actions: list[dict[str, Any]] = []
    for line in (notes or "").split("\n"):
        m = _NOTE_LINE.match(line)
        text = _plain(m.group(2)) if m else ""
        if not m or not text:
            kept.append(line)
            continue
        if m.group(1).lower().startswith("deci"):  # decision(s), decided
            decisions.append(text)
            continue
        parts = _PART_SPLIT.split(text)
        words, owner, owner_name, due = [parts[0]], None, "", None
        for p in parts[1:]:
            if due is None and (d := _due(p, meeting_date)):
                due = d
            elif owner is None and (pid := _owner(p, people)):
                owner, owner_name = pid, str(people[pid].get("name", pid))
            else:
                words.append(p)
        actions.append(
            {
                "id": f"note-{key}-{len(actions) + 1}",
                "text": " - ".join(words),
                "owner": owner,
                "owner_name": owner_name,
                "due": due.isoformat() if due else None,
            }
        )
    clean = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    return clean, decisions, actions


def build_minutes(
    data: dict[str, Any],
    published: list[dict[str, Any]],
    all_titles: dict[str, str],
    personas: dict[str, dict[str, Any]],
    directors: list[str],
    meeting_date: date | None = None,
) -> dict[str, Any]:
    """The minutes, straight from the secretary's notes (no AI)."""
    attendance = data.get("attendance", [])
    items_data = data.get("items", {})

    def name(pid: str) -> str:
        return str(personas.get(pid, {}).get("name", pid))

    def render(key: str, title: str) -> dict[str, Any]:
        d = items_data.get(key, {})
        ayes = d.get("ayes") or []
        notes, said, todo = from_notes(key, d.get("notes", ""), personas, meeting_date)
        return {
            "title": title,
            "notes": notes,
            "decisions": [x["text"] for x in d.get("decisions", []) if x.get("text", "").strip()] + said,
            "actions": [
                {"text": a["text"], "owner": name(a["owner"]) if a.get("owner") else "", "due": a.get("due")}
                for a in d.get("actions", [])
                if a.get("text", "").strip()
            ]
            + [{"text": a["text"], "owner": a["owner_name"], "due": a["due"]} for a in todo],
            "outcome": d.get("outcome"),
            "ayes": [name(p) for p in ayes],
        }

    published_keys = [str(i["id"]) for i in published]
    return {
        "present": [f"{name(p)} ({personas[p]['role']})" for p in personas if p in attendance],
        "apologies": [name(d) for d in directors if d not in attendance],
        "quorum": quorum(attendance, directors)["text"],
        "items": [render(str(i["id"]), i["title"]) for i in published],
        "removed_items": [
            render(k, all_titles.get(k, "An earlier agenda item"))
            for k in items_data
            if k not in published_keys
        ],
    }


# "Polish with the assistant" on a notes box (client request, 17 Dec 2026). The secretary sees the
# result and chooses "Use this" or "Keep mine": nothing is saved from here.
POLISH_MAX = 20_000
POLISH_PROMPT = (
    "You tidy meeting notes a board secretary typed quickly during a board meeting. "
    "Fix spelling, grammar and punctuation, and rephrase into clear, short, professional sentences. "
    "Keep every fact, name, number, date and decision exactly as written. Add nothing that is not "
    "in the notes and do not leave anything out. Keep the writer's lines, lists and headings "
    "(Markdown such as **bold**, - lists and ## headings), and lay the notes out well: separate "
    "points as - list items, the decision and who does what in **bold**. Never add a title or "
    "heading (not even a bold first line) that is not already in the notes. Reply with only the "
    "tidied notes."
)

# "Describe your change" box (client request, 21 Dec 2026): the secretary asks in their own words,
# e.g. "write up this item from my notes". Same check-before-use step as Polish.
INSTRUCTION_MAX = 1_000
WRITE_PROMPT = (
    "You help a board secretary write the meeting notes for one agenda item of a board meeting. "
    "Do what the secretary asks. Use only the facts in the agenda item details and the notes: "
    "never invent a decision, number, name, date or extra point. Where a point in the notes is "
    "missing a detail, write a short placeholder in square brackets, such as [amount]; never add "
    "placeholder points of your own. The agenda item details are background only: never list the "
    "presenter, duration or item type as notes. Write clear, professional sentences "
    "and format with Markdown only: - lists, 1. lists, **bold** and ## headings. Do not repeat the "
    "agenda item title as a heading. Reply with only the notes."
)


def polish_messages(text: str) -> list[dict[str, str]]:
    return [{"role": "system", "content": POLISH_PROMPT}, {"role": "user", "content": text}]


def write_messages(instruction: str, text: str, meeting: str, item: str) -> list[dict[str, str]]:
    content = (
        f"Meeting: {meeting}\nAgenda item: {item}\n\nThe secretary asks: {instruction}\n\n"
        f"Notes so far:\n{text or '(none yet)'}"
    )
    return [{"role": "system", "content": WRITE_PROMPT}, {"role": "user", "content": content}]


def item_details(item: dict[str, Any], names: dict[str, str]) -> str:
    presenter = names.get(item.get("presenter", ""), item.get("presenter", ""))
    parts = [item["title"]]
    if presenter:
        parts.append(f"presented by {presenter}")
    if item.get("type"):
        parts.append(f"type: {item['type']}")
    if item.get("minutes"):
        parts.append(f"{item['minutes']} minutes")
    return ", ".join(parts)


_HEADING = re.compile(r"^\s*#{1,6}\s")
_TITLE = re.compile(r"^\s*(#{1,6}\s+(.*?)|\*\*([^*]+)\*\*)\s*$")  # a heading or a bold-only line


def drop_added_title(original: str, written: str, title: str = "") -> str:
    """The model often puts a title line on top even when told not to (seen with gemma3, 21 Dec
    2026). The first line goes if it is a heading or bold-only line that is not in the notes and
    either repeats the item title or, with no title given, was not asked for."""
    lines = written.strip().splitlines()
    m = _TITLE.match(lines[0]) if lines else None
    if not m or lines[0].strip() in original:
        return written.strip()
    text = (m.group(2) or m.group(3) or "").strip().rstrip(":").lower()
    if title and text != title.strip().lower():
        return written.strip()
    return "\n".join(lines[1:]).strip()


def drop_added_headings(original: str, polished: str) -> str:
    """The model sometimes puts a title on top even when told not to: if the notes had no
    headings, any heading lines it added are removed."""
    polished = drop_added_title(original, polished)
    if any(_HEADING.match(line) for line in original.splitlines()):
        return polished
    return "\n".join(line for line in polished.splitlines() if not _HEADING.match(line)).strip()
