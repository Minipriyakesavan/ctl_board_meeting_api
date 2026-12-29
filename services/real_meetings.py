"""Real meetings, derived from the CTL-Docs folder names, plus scheduled meetings from the
`meetings` table (CR-01).

Meetings before SHOW_FROM stay indexed (Documents page, Ask the assistant) but are not shown as
meetings anywhere: use visible_meetings() for anything the UI lists or opens.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.clock import today
from app.models.meeting import Meeting
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_folder_repository import MeetingFolderRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository

_FOLDER_RE = re.compile(r"^(\d+(?:st|nd|rd|th)) Board Meeting (.+ \d{1,2} \d{4})$")

# All 4 real meetings are historical with a finalized ("FINAL") minutes file — see
# docs/spec/00-overview.md's lifecycle; "Minutes approved" is the last stage.
STATUS_LABEL = "Minutes approved"
_STATUS_PILL = {"label": STATUS_LABEL, "fg": "#2E6B3A", "bg": "#E2F0E4"}

# Scheduled meetings (CR-01): "Agenda in draft" until the chair publishes the first version.
AGENDA_DRAFT_LABEL = "Agenda in draft"
AGENDA_PUBLISHED_LABEL = "Agenda published"
_AGENDA_DRAFT_PILL = {"label": AGENDA_DRAFT_LABEL, "fg": "#2F5D8A", "bg": "#E3ECF5"}
_AGENDA_PUBLISHED_PILL = {"label": AGENDA_PUBLISHED_LABEL, "fg": "#2E6B3A", "bg": "#E2F0E4"}
_AMBER = {"fg": "#8A5A12", "bg": "#F6EBD3"}
# After the meeting (live notes ended): the status follows the minutes approval.
_MINUTES_PILLS = {
    "draft": {"label": "Minutes awaiting approval", **_AMBER},
    "with_chair": {"label": "Minutes with the chair", **_AMBER},
    "approved": _STATUS_PILL,
}
DEFAULT_AGENDA_LEAD_DAYS = 21  # spec 03 CR-01
# CTL's decision (19 Nov 2026): the 2025 meetings are history; show meetings from November 2026 on.
SHOW_FROM = date(2026, 11, 1)


def _long_date(d: date) -> str:
    # Not strftime's "%-d": that flag is glibc-only and raises on Windows.
    return f"{d:%A, %B} {d.day}, {d.year}"


def publish_by(meeting: Meeting) -> date:
    return meeting.meeting_date - timedelta(days=meeting.agenda_lead_days or DEFAULT_AGENDA_LEAD_DAYS)


def _scheduled_row(m: Meeting, published: bool, minutes: str | None, folder: str = "") -> dict[str, Any]:
    start = datetime.strptime(m.start_time, "%H:%M").strftime("%I:%M %p").lstrip("0")
    due = publish_by(m)
    return {
        "id": m.id,
        "title": m.title,
        "folder": folder,  # its Documents folder (uploads, and any CTL-Docs papers filed there)
        "date": m.meeting_date.isoformat(),
        "when": f"{_long_date(m.meeting_date)} · {start}",
        "upcoming": m.meeting_date >= today(),
        "pills": [
            _MINUTES_PILLS[minutes]
            if minutes
            else _AGENDA_PUBLISHED_PILL
            if published
            else _AGENDA_DRAFT_PILL
        ],
        "scheduled": True,
        "published": published,
        "publish_by": f"{due:%B} {due.day}, {due.year}",
    }


@dataclass
class RealMeeting:
    id: str  # slug, e.g. "1st-board-meeting-february-11-2025"
    title: str  # "1st Board Meeting"
    folder: str  # original CTL-Docs folder name — matches Document.meeting
    when: date


def parse_meeting_folder(folder: str) -> RealMeeting | None:
    match = _FOLDER_RE.match(folder)
    if not match:
        return None
    ordinal, date_text = match.groups()
    when = None
    for fmt in ("%B %d %Y", "%b %d %Y"):  # folder names mix "November" and "Nov"
        try:
            when = datetime.strptime(date_text, fmt).date()
            break
        except ValueError:
            continue
    if when is None:
        return None
    slug = folder.lower().replace(" ", "-")
    return RealMeeting(id=slug, title=f"{ordinal} Board Meeting", folder=folder, when=when)


def list_real_meetings(db: Session) -> list[dict[str, Any]]:
    """Dict shape matching the MeetingRow the frontend already expects (see api.ts)."""
    repo = DocumentRepository(db)
    folders = sorted({d.meeting for d in repo.list_documents()})
    meetings = [m for f in folders if (m := parse_meeting_folder(f)) is not None]
    meetings.sort(key=lambda m: m.when)
    rows = [
        {
            "id": m.id,
            "title": m.title,
            "folder": m.folder,
            "date": m.when.isoformat(),
            "when": _long_date(m.when),
            "upcoming": False,
            "pills": [_STATUS_PILL],
        }
        for m in meetings
    ]
    from app.services.minutes_approval import board_cycle_enabled  # local: avoid import cycle

    if board_cycle_enabled():
        agendas, notes, approvals = (
            AgendaRepository(db),
            LiveNotesRepository(db),
            MinutesApprovalRepository(db),
        )
        folder_of = {f.meeting_id: f.name for f in MeetingFolderRepository(db).list_all()}
        # A CTL-Docs folder that belongs to a scheduled meeting is that meeting, not a second one.
        linked = set(folder_of.values())
        rows = [r for r in rows if r["folder"] not in linked]
        for sm in MeetingRepository(db).list_all():
            n, ap = notes.get(sm.id), approvals.get(sm.id)
            minutes = ap.status if ap else ("draft" if n and n.ended_at else None)
            published = agendas.latest_version(sm.id) is not None
            rows.append(_scheduled_row(sm, published, minutes, folder_of.get(sm.id, "")))
    return rows


def visible_meetings(db: Session) -> list[dict[str, Any]]:
    return [m for m in list_real_meetings(db) if date.fromisoformat(m["date"]) >= SHOW_FROM]
