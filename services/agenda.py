"""Agenda rules for scheduled meetings (spec 03 + CR-01 additions: lead time, republishing).

The chair and secretary edit a working copy; publishing freezes a numbered version. Everyone
else reads only the latest published version, and gets 404 before the first one.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.clock import today
from app.models.agenda import AgendaItem
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.report_repository import ReportRepository
from app.services.real_meetings import list_real_meetings, publish_by

EDITORS = ("chair", "sec")
# ponytail: one meeting length for every meeting; add a column when CTL meetings vary.
MEETING_LENGTH_MINUTES = 180
ITEM_TYPES = ("decision", "discussion", "report", "information")


class AgendaError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def require_editor(persona_id: str) -> None:
    """Spec 03: anyone else gets 404, not 403 — don't reveal a draft exists."""
    if persona_id not in EDITORS:
        raise AgendaError(404, "Not found")


def clean_item(title: str, presenter: str, minutes: int, item_type: str) -> tuple[str, str, int, str]:
    title, presenter = title.strip(), presenter.strip()
    if not title or len(title) > 512:
        raise AgendaError(400, "Give the item a title (up to 512 characters).")
    if not presenter or len(presenter) > 256:
        raise AgendaError(400, "Say who presents this item.")
    if not 1 <= minutes <= 240:
        raise AgendaError(400, "Give the item between 1 and 240 minutes.")
    if item_type not in ITEM_TYPES:
        raise AgendaError(400, "Choose decision, discussion, report or information.")
    return title, presenter, minutes, item_type


def check_move(count: int, from_index: int, to_index: int) -> None:
    if not (0 <= from_index < count and 0 <= to_index < count):
        raise AgendaError(400, "That item can't move any further.")


def check_lead_days(days: int) -> None:
    if not 1 <= days <= 90:
        raise AgendaError(400, "Choose between 1 and 90 days before the meeting.")


def as_dict(item: AgendaItem) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": item.id,
        "title": item.title,
        "presenter": item.presenter,
        "minutes": item.minutes,
        "type": item.item_type,
    }
    # Only when there are papers: versions published before papers existed have no "papers" key,
    # and "has unpublished changes" compares these dicts.
    if item.papers:
        out["papers"] = item.papers
    return out


def _fmt(t: datetime) -> str:
    return f"{t.strftime('%I').lstrip('0') or '12'}:{t.strftime('%M %p')}"


def with_times(items: list[dict[str, Any]], start_time: str) -> list[dict[str, Any]]:
    """Each item's start and end, running a clock from the meeting start (spec 03: reordering
    updates every start time)."""
    clock = datetime.strptime(start_time, "%H:%M")
    out = []
    for item in items:
        start = clock
        clock += timedelta(minutes=item["minutes"])
        out.append({**item, "start_time": _fmt(start), "end_time": _fmt(clock)})
    return out


def time_range(items: list[dict[str, Any]], start_time: str) -> str | None:
    if not items:
        return None
    timed = with_times(items, start_time)
    return f"{timed[0]['start_time']} – {timed[-1]['end_time']}"


def _long(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def lead_text(days: int) -> str:
    return {7: "one week", 14: "two weeks", 21: "three weeks", 28: "four weeks"}.get(days, f"{days} days")


def publish_line(due: date, lead_days: int, now: date) -> dict[str, Any]:
    """The editor's "publish by" line (spec 03 CR-01). Amber once the date has passed."""
    days_left = (due - now).days
    if days_left >= 0:
        return {
            "publish_by": _long(due),
            "late": False,
            "text": f"Publish by {_long(due)} so the board has {lead_text(lead_days)} to prepare.",
        }
    late = -days_left
    return {
        "publish_by": _long(due),
        "late": True,
        "text": f"The agenda is {late} day{'' if late == 1 else 's'} late. "
        "Publish it as soon as it is ready.",
    }


def previous_meeting(db: Session, meeting_id: str) -> dict[str, Any] | None:
    """The meeting just before this one: a scheduled meeting or a CTL-Docs folder meeting (the
    November 2026 meeting is only a folder), as a list_real_meetings() row."""
    rows = list_real_meetings(db)
    me = next((r for r in rows if r["id"] == meeting_id), None)
    earlier = [r for r in rows if me is not None and r["date"] < me["date"]]
    return max(earlier, key=lambda r: r["date"]) if earlier else None


# The executives' consolidated board report from each 2025 meeting (CTL-Docs folder, file),
# newest first. The "CTL Consolidated <month>" files are the CFO's financial statements, not this.
CONSOLIDATED_2025 = [
    (
        "4th Board Meeting Nov 19 2025",
        date(2025, 11, 19),
        "CEO_COO_CFO_CGO Board report 11.19.25 Consolidated.pptx",
    ),
    ("3rd Board Meeting July 30 2025", date(2025, 7, 30), "CEO_COO Board report 07.30.25.pdf"),
    ("2nd Board Meeting May 1 2025", date(2025, 5, 1), "COO Board report 05.01.25.pptx"),
    ("1st Board Meeting February 11 2025", date(2025, 2, 11), "COO Board report 02.11.24.pptx"),
]


def _person(persona_id: str) -> str:
    from app.roster import PERSONAS

    return str(PERSONAS.get(persona_id, {}).get("name", persona_id))


def _attached(db: Session, meeting_id: str) -> list[dict[str, Any]]:
    return [p for i in AgendaRepository(db).list_items(meeting_id) for p in (i.papers or [])]


def _pack_paper(db: Session, meeting_id: str) -> tuple[dict[str, Any], Any] | None:
    """The consolidated report the CEO/COO sent to the chair for a meeting, as an agenda paper."""
    from app.repositories.report_file_repository import ReportFileRepository

    reports = ReportRepository(db)
    pack = reports.get_pack(meeting_id)
    if pack is None:
        return None
    if pack.cover_file_id:
        f = ReportFileRepository(db).describe([pack.cover_file_id]).get(pack.cover_file_id)
        return ({"file_id": pack.cover_file_id, "name": f.filename}, pack) if f else None
    if pack.cover_document_id:
        d = reports.documents([pack.cover_document_id]).get(pack.cover_document_id)
        return ({"document_id": pack.cover_document_id, "name": d.filename}, pack) if d else None
    return None


def _report_item(sid: str, title: str, presenter: str, paper: dict[str, Any], why: str) -> dict[str, Any]:
    return {
        "id": sid,
        "title": title,
        "presenter": presenter,
        "minutes": 15,
        "type": "report",
        "why": why,
        "paper": paper,  # attached to the new item when the chair adds it
    }


def suggestions(existing_titles: list[str], db: Session, meeting_id: str) -> list[dict[str, Any]]:
    """Current: this meeting and the one before it — the consolidated report the CEO/COO sent to
    the chair (it stays listed once added, marked on_agenda, so it can't be added twice), then the
    previous meeting's items, postponed first. Older meetings are under older_suggestions.
    Nothing is added without a click."""
    have = {t.strip().lower() for t in existing_titles}
    previous = _previous_items(have, db, meeting_id)
    found = _pack_paper(db, meeting_id)
    if found is None:
        return previous
    paper, pack = found
    title = "Consolidated executive report"
    sender = _person(pack.sent_by)
    item = _report_item(
        "c-pack",
        title,
        sender,
        paper,
        f"Sent to the chair by {sender} on {_label(pack.sent_at.date())} ({paper['name']}).",
    )
    item["on_agenda"] = paper in _attached(db, meeting_id) or title.lower() in have
    item["from"] = "report"
    return [item, *previous]


def _previous_items(have: set[str], db: Session, meeting_id: str) -> list[dict[str, Any]]:
    """The previous meeting's published agenda, if it was scheduled in the app: postponed items
    first, then the rest (standing items repeat each meeting)."""
    prev = previous_meeting(db, meeting_id)
    prev_id = prev["id"] if prev and prev.get("scheduled") else None
    latest = AgendaRepository(db).latest_version(prev_id) if prev_id else None
    if prev_id is None or latest is None:
        return []
    row = MeetingRepository(db).get(prev_id)
    label = f"{row.meeting_date:%B} {row.meeting_date.day}, {row.meeting_date.year}" if row else ""
    notes = LiveNotesRepository(db).get(prev_id)
    outcomes = {k: v.get("outcome") for k, v in ((notes.data.get("items") or {}) if notes else {}).items()}
    postponed: list[dict[str, Any]] = []
    standing: list[dict[str, Any]] = []
    for item in latest.items:
        if item["title"].strip().lower() in have:
            continue
        was_postponed = outcomes.get(str(item["id"])) == "postponed"
        (postponed if was_postponed else standing).append(
            {
                "id": f"{'p' if was_postponed else 's'}-{item['id']}",
                "title": item["title"],
                "presenter": item.get("presenter", ""),
                "minutes": item.get("minutes", 15),
                "type": item.get("type", "discussion"),
                "why": "Postponed from the previous meeting." if was_postponed else f"On the {label} agenda.",
                # postponed = recorded in the previous meeting's minutes (MOM)
                "from": "minutes" if was_postponed else "agenda",
            }
        )
    return postponed + standing


def _label(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def older_suggestions(existing_titles: list[str], db: Session, meeting_id: str) -> list[dict[str, Any]]:
    """Only when the chair asks, shown under the default ones: for each meeting before the
    previous one, newest first, its consolidated report and then its minutes (MOM) — earlier
    scheduled meetings, then the four 2025 meetings. The previous meeting is in the default
    suggestions, so it is left out here."""
    from app.repositories.meeting_folder_repository import MeetingFolderRepository
    from app.services.agenda_proposal import _minutes_paper

    have = {t.strip().lower() for t in existing_titles}
    attached = _attached(db, meeting_id)
    prev = previous_meeting(db, meeting_id)
    out: list[dict[str, Any]] = []
    meetings = MeetingRepository(db).list_all()  # sorted ascending
    ids = [m.id for m in meetings]
    earlier = meetings[: ids.index(meeting_id)] if meeting_id in ids else []
    folders = {f.meeting_id: f.name for f in MeetingFolderRepository(db).list_all()}

    def add(key: str, label: str, presenter: str, paper: dict[str, Any] | None, info: dict[str, Any]) -> None:
        if prev and key == prev["id"]:
            return
        title = f"Consolidated report from the {label} meeting"
        if paper and title.lower() not in have and paper not in attached:
            item = _report_item(
                f"o-{key}", title, presenter, paper, f"The executives' report ({paper['name']})."
            )
            out.append({**item, "from": "report"})
        mom = _minutes_paper(db, info)
        title = f"MOM report from the {label} meeting"
        if mom and title.lower() not in have:
            file: dict[str, Any] = {k: mom[k] for k in ("document_id", "file_id") if k in mom}
            paper = {**file, "name": mom["name"]} if file else None
            if paper is None or paper not in attached:
                why = f"The minutes of that meeting ({mom['name']})."
                item = _report_item(f"om-{key}", title, _person("sec"), paper or {}, why)
                if paper is None:
                    del item["paper"]  # minutes kept in the app: nothing to attach
                out.append({**item, "type": "discussion", "from": "minutes"})

    for m in reversed(earlier):
        found = _pack_paper(db, m.id)
        info = {
            "id": m.id,
            "date": m.meeting_date.isoformat(),
            "scheduled": True,
            "folder": folders.get(m.id),
        }
        add(
            m.id,
            _label(m.meeting_date),
            _person(found[1].sent_by) if found else "",
            found[0] if found else None,
            info,
        )
    reports = ReportRepository(db)
    for folder, when, filename in CONSOLIDATED_2025:
        doc = reports.find_document(folder, filename)
        paper = {"document_id": doc.id, "name": doc.filename} if doc else None
        key = folder.lower().replace(" ", "-")
        add(key, _label(when), _person("coo"), paper, {"id": key, "date": when.isoformat(), "folder": folder})
    return out


def find_suggestion(
    suggestion_id: str, existing_titles: list[str], db: Session, meeting_id: str
) -> dict[str, Any]:
    older = suggestion_id.startswith(("o-", "om-"))
    pool = (older_suggestions if older else suggestions)(existing_titles, db, meeting_id)
    match = next((s for s in pool if s["id"] == suggestion_id), None)
    if match is None:
        raise AgendaError(404, "That suggestion is no longer available.")
    if match.get("on_agenda"):
        raise AgendaError(409, "This report is already on the agenda.")
    return match


def sentence(name: str, action: str, meeting_title: str, **kw: Any) -> str:
    agenda = f"the {meeting_title} agenda"
    return {
        "add": f'{name} added "{kw.get("title")}" to {agenda}',
        "update": f'{name} changed "{kw.get("title")}" on {agenda}',
        "remove": f'{name} removed "{kw.get("title")}" from {agenda}',
        "move": f'{name} moved "{kw.get("title")}" to position {kw.get("position")} on {agenda}',
        "publish": f"{name} published {agenda} (version {kw.get('version')})",
        "republish": f"{name} republished {agenda} (version {kw.get('version')})",
        "lead": f"{name} set {agenda} to be published {kw.get('days')} days before the meeting",
        "attach": f'{name} attached "{kw.get("doc")}" to "{kw.get("item")}" on {agenda}',
        "detach": f'{name} removed "{kw.get("doc")}" from "{kw.get("item")}" on {agenda}',
        "upload": f'{name} uploaded "{kw.get("doc")}" as a supporting document for {agenda}',
        "delete_file": f'{name} deleted "{kw.get("doc")}" from {agenda}',
        "import": f'{name} added {kw.get("count")} items from "{kw.get("doc")}" to {agenda}',
    }[action]


def attention(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Chair and secretary Home item (spec 07/09 CR-01): "Publish the … agenda by …", amber when late."""
    if persona_id not in EDITORS:
        return []
    repo, now = AgendaRepository(db), today()
    items = []
    for meeting in MeetingRepository(db).list_all():
        if meeting.meeting_date < now or repo.latest_version(meeting.id) is not None:
            continue
        due = publish_by(meeting)
        late = due < now
        items.append(
            {
                "text": f"Publish the {meeting.title} agenda by {_long(due)}"
                + (" — it is late" if late else ""),
                "link": f"/real-meetings/{meeting.id}",
                "late": late,
            }
        )
    return items
