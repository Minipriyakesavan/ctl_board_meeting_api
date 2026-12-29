"""The agenda editor's suggested items.

Current: the assistant reads this meeting's consolidated report and the previous meeting's minutes
(whichever are there) and proposes agenda items — who presents, how long, and why. The previous
meeting's consolidated report is listed too, to open, but not read. The sources, and any that are
missing, are returned with the items. Nothing reaches the agenda until the
chair adds an item by hand; that click is the human approval step (CLAUDE.md).
Older: the real recorded agendas of earlier meetings — who presented what, and for how long.
These are the documents' own agendas, not AI.
"""

from __future__ import annotations

import json
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.ai.llm_client import LLMClient
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.assistant_report_repository import AssistantReportRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_folder_repository import MeetingFolderRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.repositories.report_repository import ReportRepository
from app.roster import DIRECTORS, PERSONAS
from app.services.agenda import (
    CONSOLIDATED_2025,
    AgendaError,
    _label,
    _pack_paper,
    _person,
    clean_item,
    previous_meeting,
    with_times,
)
from app.services.document_extraction import extract_text
from app.services.live_notes import build_minutes
from app.services.real_meeting_detail import MEETING_START_TIME, REAL_AGENDA

EXECUTIVES = ("ceo", "coo", "cfo", "cio", "cgo")
PRESENTERS = ("chair", *EXECUTIVES)  # the chair takes items such as approving the last minutes
MAX_REPORT_CHARS = 6000  # same budget as the assistant: keeps the prompt inside the model's window
MAX_ITEMS = 8
SOURCES = ("minutes", "report", "both")
# ponytail: per-process cache keyed by the sources read (minutes + report); a new upload or newer
# notes give a new key. Move to a table if the API runs several workers and repeat reads get slow.
_cache: dict[tuple[Any, ...], list[dict[str, Any]]] = {}


def _report_text(db: Session, paper: dict[str, Any], limit: int = MAX_REPORT_CHARS) -> str:
    if "file_id" in paper:
        f = ReportFileRepository(db).get(paper["file_id"])
        if f is None:
            return ""
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / f"report{Path(f.filename).suffix.lower()}"
            path.write_bytes(f.data)
            try:
                pages = extract_text(path)
            except Exception:  # a damaged or unreadable file: the card says it couldn't be read
                return ""
    else:
        pages = [
            (c.page_number, c.content)
            for c in DocumentRepository(db).get_chunks_in_order(paper["document_id"])
        ]
    return "\n".join(text for _, text in pages)[:limit]


def _minutes_text(minutes: dict[str, Any]) -> str:
    lines: list[str] = []
    for s in minutes["items"] + minutes["removed_items"]:
        lines.append(s["title"])
        if s["notes"]:
            lines.append(s["notes"])
        if s["outcome"]:
            lines.append(f"Outcome: {'N.A.' if s['outcome'] == 'na' else s['outcome'].replace('_', ' ')}")
        lines += [f"Decided: {d}" for d in s["decisions"]]
        lines += [
            f"Action: {a['text']}"
            + (f" ({a['owner']})" if a["owner"] else "")
            + (f", due {a['due']}" if a["due"] else "")
            for a in s["actions"]
        ]
        lines.append("")
    return "\n".join(lines)


def _minutes_source(
    db: Session, prev: dict[str, Any], limit: int
) -> tuple[dict[str, Any], str, tuple[Any, ...]] | None:
    """A meeting's minutes: (source shown to the chair, text, cache key), or None.
    A scheduled meeting's minutes are built from the secretary's notes once the meeting has ended;
    otherwise they are a minutes file uploaded for it in the app, or the "MINUTES …" file in its
    CTL-Docs folder (Word preferred)."""
    when = _label(date.fromisoformat(prev["date"]))
    if prev.get("scheduled"):
        row = LiveNotesRepository(db).get(prev["id"])
        agendas = AgendaRepository(db)
        latest = agendas.latest_version(prev["id"])
        if row is None or row.ended_at is None or latest is None:
            # No notes in the app: the minutes may have been uploaded, or filed in the folder.
            return _minutes_upload(db, prev, limit) or (
                _minutes_file(db, prev, limit) if prev.get("folder") else None
            )
        titles = {str(i["id"]): i["title"] for v in agendas.list_versions(prev["id"]) for i in v.items}
        minutes = build_minutes(row.data, latest.items, titles, dict(PERSONAS), list(DIRECTORS))
        approval = MinutesApprovalRepository(db).get(prev["id"])
        draft = "" if approval and approval.status == "approved" else " (draft, not yet approved)"
        name = f"Minutes of the {when} meeting{draft}"
        source = {"kind": "minutes", "name": name, "meeting_id": prev["id"]}
        return source, _minutes_text(minutes)[:limit], ("notes", prev["id"], row.version)
    return _minutes_file(db, prev, limit)


# "MINUTES Nov 19 2025 …", "Board meeting minutes.docx", "MoM 18.11.26.pdf"; not Office's "~$" lock files.
MINUTES_NAME = re.compile(r"\b(minutes|mom)\b", re.I)


def _is_minutes(filename: str) -> bool:
    return not filename.startswith("~$") and bool(MINUTES_NAME.search(filename))


def _word_first(files: list[Any]) -> Any:
    return next((f for f in files if f.filename.lower().endswith(".docx")), files[0] if files else None)


def _minutes_upload(
    db: Session, prev: dict[str, Any], limit: int
) -> tuple[dict[str, Any], str, tuple[Any, ...]] | None:
    """A minutes file uploaded in the app for the meeting (Word preferred), if there is one."""
    uploads = ReportFileRepository(db).list_for_meeting(prev["id"])
    f = _word_first([u for u in uploads if _is_minutes(u.filename)])
    if f is None:
        return None
    source = {"kind": "minutes", "name": f.filename, "file_id": f.id, "meeting_id": prev["id"]}
    return source, _report_text(db, {"file_id": f.id}, limit), ("file", f.id)


def _minutes_file(
    db: Session, prev: dict[str, Any], limit: int
) -> tuple[dict[str, Any], str, tuple[Any, ...]] | None:
    """The "MINUTES …" file in the meeting's CTL-Docs folder (Word preferred), if there is one."""
    papers = DocumentRepository(db).in_folder(prev["folder"])
    doc = _word_first([d for d in papers if _is_minutes(d.filename)])
    if doc is None:
        return None
    source = {"kind": "minutes", "name": doc.filename, "document_id": doc.id, "meeting_id": prev["id"]}
    return source, _report_text(db, {"document_id": doc.id}, limit), ("doc", doc.id)


def _presenters() -> dict[str, str]:
    """Name or role (lower case) → "Name (ROLE)", as the agenda shows presenters."""
    out: dict[str, str] = {}
    for pid in PRESENTERS:
        name = _person(pid)
        out[name.lower()] = out[pid] = f"{name} ({pid.upper()})"
    return out


def _messages(blocks: list[str]) -> list[dict[str, str]]:
    people = ", ".join(f"{_person(p)} ({p.upper()})" for p in PRESENTERS)
    # The instructions come after the documents: if a long one gets cut, its end goes, not these.
    task = (
        f"Propose up to {MAX_ITEMS} agenda items for the next board meeting, using only the documents "
        "above: topics from this meeting's consolidated report, and follow-ups, open actions and "
        "postponed items from the previous meeting's minutes. Reply with only a JSON array, no other text. "
        'Each element is an object: {"title": a short plain title, "presenter": who should present it, '
        f"one of: {people}; "
        '"minutes": whole number of minutes, 5 to 30; '
        '"type": one of "decision", "discussion", "report", "information"; '
        '"source": "minutes", "report" or "both" — the document the item comes from; '
        '"why": one short plain sentence saying what the board will discuss and why}.'
    )
    docs = "\n\n".join(blocks)
    return [
        {"role": "system", "content": "You help a company board chair plan the next board meeting."},
        {"role": "user", "content": f"{docs}\n\n{task}"},
    ]


def _parse(raw: str) -> list[dict[str, Any]]:
    """Lenient: the model may wrap the array in a code fence or a sentence. Items that don't
    pass the agenda's own rules (presenter, minutes, type) are dropped, not guessed at."""
    start, end = raw.find("["), raw.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return []
    presenters = _presenters()
    out: list[dict[str, Any]] = []
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        presenter = presenters.get(str(row.get("presenter", "")).split("(")[0].strip().lower())
        try:
            title, presenter, minutes, item_type = clean_item(
                str(row.get("title", "")),
                presenter or "",
                int(row.get("minutes", 0)),
                str(row.get("type", "")),
            )
        except (AgendaError, ValueError, TypeError):
            continue
        why = str(row.get("why", "")).strip()[:300]
        item = {"title": title, "presenter": presenter, "minutes": minutes, "type": item_type, "why": why}
        if (source := str(row.get("source", "")).strip().lower()) in SOURCES:
            item["from"] = source
        out.append(item)
    return out[:MAX_ITEMS]


def _previous_report(db: Session, prev: dict[str, Any] | None) -> dict[str, Any] | None:
    """The previous meeting's consolidated report, listed for the chair to open (not read): the one
    sent in the app, else the consolidated report in its CTL-Docs folder."""
    if prev is None:
        return None
    if prev.get("scheduled") and (found := _pack_paper(db, prev["id"])):
        return {"kind": "previous_report", "name": found[0]["name"], **_ids(found[0])}
    if not prev.get("folder"):
        return None
    known = {folder: name for folder, _, name in CONSOLIDATED_2025}
    # Not read, only opened: a scan whose text could not be read still opens as the original.
    papers = [d for d in DocumentRepository(db).list_for_library() if d.meeting == prev["folder"]]
    doc = next((d for d in papers if d.filename == known.get(prev["folder"])), None) or next(
        # The executives' "… Board report …" — not "CTL Consolidated <month>", the CFO's statements.
        (d for d in papers if re.search(r"board report", d.filename, re.I)),
        None,
    )
    return {"kind": "previous_report", "name": doc.filename, "document_id": doc.id} if doc else None


def _ids(paper: dict[str, Any]) -> dict[str, Any]:
    return {k: paper[k] for k in ("file_id", "document_id") if k in paper}


def current_proposal(db: Session, llm: LLMClient, meeting_id: str) -> list[dict[str, Any]]:
    """One group: the items the assistant proposes from this meeting's consolidated report and the
    previous meeting's minutes, with the sources and a sentence for each one missing. The previous meeting's
    consolidated report is listed to open, not read. Nothing to read: no items and no call to the
    model. LLMError propagates (the router says try again)."""
    meeting = MeetingRepository(db).get(meeting_id)
    prev = previous_meeting(db, meeting_id)
    found = _pack_paper(db, meeting_id)
    # No pack from the CEO/COO: the consolidated report sent from Ask the assistant, the latest.
    written = (
        None
        if found
        else next(reversed(AssistantReportRepository(db).sent_for_meeting(meeting_id, "consolidated")), None)
    )
    # Two documents share the prompt; one read alone gets all of it.
    half = MAX_REPORT_CHARS // 2
    minutes = _minutes_source(db, prev, half if (found or written) else MAX_REPORT_CHARS) if prev else None
    budget = half if minutes else MAX_REPORT_CHARS  # the report's share
    when = _label(date.fromisoformat(prev["date"])) if prev else ""

    sources: list[dict[str, Any]] = []
    missing: list[str] = []
    blocks: list[str] = []
    key: list[Any] = []
    if found:
        paper = found[0]
        sources.append({"kind": "report", "name": paper["name"], **_ids(paper)})
        blocks.append(f"Consolidated report for this meeting:\n{_report_text(db, paper, budget)}")
        key.append(("file", paper["file_id"]) if "file_id" in paper else ("doc", paper["document_id"]))
    elif written:
        sources.append({"kind": "report", "name": written.title, "report_id": written.id})
        blocks.append(f"Consolidated report for this meeting:\n{(written.body or '')[:budget]}")
        key.append(("report", written.id))
    has_report = bool(found or written)  # either way, this meeting's consolidated report was read
    if minutes:
        source, text, minutes_key = minutes
        sources.append(source)
        blocks.append(f"Minutes of the previous board meeting ({when}):\n{text}")
        key.append(minutes_key)
    no_minutes = (
        f"There are no minutes for the previous meeting ({when}) in the app or its folder"
        if prev
        else "There is no earlier meeting in the app, so there are no minutes to read"
    )
    if has_report and not minutes:
        missing.append(
            f"{no_minutes}, so the suggestions come from this meeting’s consolidated report alone."
        )
    elif minutes and not has_report:
        missing.append(
            "The consolidated report has not been sent for this meeting yet, so these suggestions are "
            "based on the previous meeting’s minutes alone."
        )
    elif not has_report:
        missing.append(
            f"The consolidated report has not been sent for this meeting yet. {no_minutes}, so there is "
            "nothing to suggest from."
        )
    shown = [*sources]
    if earlier := _previous_report(db, prev):
        shown.append(earlier)

    group = {
        "label": "This meeting",
        "month": f"{meeting.meeting_date:%B %Y}" if meeting else "",
        "source": ", ".join(s["name"] for s in sources),
        "ai": True,
        "sources": shown,
        "missing": missing,
    }
    cache_key = tuple(key)
    if not blocks:
        return [{**group, "items": []}]
    if cache_key not in _cache:
        readable = any(b.split(":\n", 1)[1].strip() for b in blocks)
        items = _parse(llm.complete(_messages(blocks))) if readable else []
        if not items:
            return [{**group, "items": []}]
        if len(sources) == 1:  # one document read: that's where every item came from, whatever the model says
            items = [{**i, "from": sources[0]["kind"]} for i in items]
        else:  # both read: an item the model did not place is from the two together
            items = [{**i, "from": i.get("from", "both")} for i in items]
        _cache[cache_key] = items
    return [{**group, "items": _cache[cache_key]}]


def _minutes_paper(db: Session, meeting: dict[str, Any]) -> dict[str, Any] | None:
    """Where a meeting's minutes can be opened (not read): the minutes in the app once its notes
    are ended, else a minutes file uploaded for it, else the one in its CTL-Docs folder."""
    if meeting.get("scheduled"):
        row = LiveNotesRepository(db).get(meeting["id"])
        if row is not None and row.ended_at is not None:
            when = _label(date.fromisoformat(meeting["date"]))
            return {"kind": "minutes", "name": f"Minutes of the {when} meeting", "meeting_id": meeting["id"]}
        uploads = ReportFileRepository(db).list_for_meeting(meeting["id"])
        if f := _word_first([u for u in uploads if _is_minutes(u.filename)]):
            return {"kind": "minutes", "name": f.filename, "file_id": f.id, "meeting_id": meeting["id"]}
    if meeting.get("folder"):
        papers = DocumentRepository(db).in_folder(meeting["folder"])
        if doc := _word_first([d for d in papers if _is_minutes(d.filename)]):
            return {"kind": "minutes", "name": doc.filename, "document_id": doc.id}
    return None


def _older_sources(report: dict[str, Any] | None, minutes: dict[str, Any] | None) -> list[dict[str, Any]]:
    """An older meeting's consolidated report and its minutes (MOM), to open."""
    out = [{"kind": "report", "name": report["name"], **_ids(report)}] if report else []
    return out + ([minutes] if minutes else [])


def older_proposals(db: Session, meeting_id: str) -> list[dict[str, Any]]:
    """Earlier meetings' real agendas, newest first: earlier scheduled meetings' published
    agendas, then the four 2025 meetings' agendas as recorded in their documents."""
    meetings = MeetingRepository(db).list_all()  # sorted ascending
    ids = [m.id for m in meetings]
    earlier = meetings[: ids.index(meeting_id)] if meeting_id in ids else []
    agendas = AgendaRepository(db)
    groups: list[dict[str, Any]] = []
    folders = {f.meeting_id: f.name for f in MeetingFolderRepository(db).list_all()}
    for m in reversed(earlier):
        latest = agendas.latest_version(m.id)
        if latest and latest.items:
            found = _pack_paper(db, m.id)
            info = {
                "id": m.id,
                "date": m.meeting_date.isoformat(),
                "scheduled": True,
                "folder": folders.get(m.id),
            }
            groups.append(
                {
                    "key": m.id,  # matches the older suggestion "o-<key>" for this meeting's report
                    "label": f"{_label(m.meeting_date)} meeting",
                    "month": f"{m.meeting_date:%B %Y}",
                    "source": found[0]["name"] if found else None,
                    "ai": False,
                    "sources": _older_sources(found[0] if found else None, _minutes_paper(db, info)),
                    "items": with_times(latest.items, m.start_time),
                }
            )
    reports = ReportRepository(db)
    for folder, when, filename in CONSOLIDATED_2025:
        slug = folder.lower().replace(" ", "-")
        if items := REAL_AGENDA.get(slug):
            doc = reports.find_document(folder, filename)
            report = {"document_id": doc.id, "name": doc.filename} if doc else None
            minutes = _minutes_paper(db, {"id": slug, "date": when.isoformat(), "folder": folder})
            groups.append(
                {
                    "key": slug,
                    "label": f"{_label(when)} meeting",
                    "month": f"{when:%B %Y}",
                    "source": filename,
                    "ai": False,
                    "sources": _older_sources(report, minutes),
                    "items": with_times([dict(i) for i in items], MEETING_START_TIME.get(slug, "13:00")),
                }
            )
    return groups
