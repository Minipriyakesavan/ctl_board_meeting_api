"""Action items from APPROVED minutes, for their owner's Home (spec 06 base rule: "From the
approved <meeting> minutes"). As built: only after approval — draft minutes stay private to the
chair and secretary, so their action items do too."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.repositories.action_item_repository import ActionItemRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.roster import PERSONAS
from app.services.live_notes import from_notes


def actions_in(data: dict[str, Any], meeting_date: date | None = None) -> list[dict[str, Any]]:
    """Every action item with text, across the agenda items in the notes: the ones recorded on
    their own, and the "Action: …" lines in the notes box (23 Dec 2026)."""
    out: list[dict[str, Any]] = []
    people = dict(PERSONAS)  # the roster reads the database: once, not per name looked up
    for key, item in data.get("items", {}).items():
        out += [a for a in item.get("actions", []) if a.get("text", "").strip()]
        out += from_notes(key, item.get("notes", ""), people, meeting_date)[2]
    return out


def due_text(due: str | None) -> str:
    if not due:
        return "No due date"
    d = date.fromisoformat(due)
    return f"Due {d:%B} {d.day}, {d.year}"


def _approved_notes(db: Session, meeting_id: str) -> dict[str, Any] | None:
    approval = MinutesApprovalRepository(db).get(meeting_id)
    row = LiveNotesRepository(db).get(meeting_id)
    if approval is None or approval.status != "approved" or row is None:
        return None
    return row.data


def for_owner(db: Session, persona_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    done = ActionItemRepository(db)
    for meeting in MeetingRepository(db).list_all():
        data = _approved_notes(db, meeting.id)
        if data is None:
            continue
        finished = done.done_ids(meeting.id)
        for a in actions_in(data, meeting.meeting_date):
            if a.get("owner") != persona_id:
                continue
            out.append(
                {
                    "id": f"{meeting.id}:{a['id']}",
                    "meeting_id": meeting.id,
                    "action_id": a["id"],
                    "title": a["text"],
                    "meta": f"{due_text(a.get('due'))} · From the approved {meeting.title} minutes",
                    "done": a["id"] in finished,
                }
            )
    return out


def find(db: Session, meeting_id: str, action_id: str) -> dict[str, Any] | None:
    data = _approved_notes(db, meeting_id)
    if data is None:
        return None
    return next((a for a in actions_in(data) if a["id"] == action_id), None)
