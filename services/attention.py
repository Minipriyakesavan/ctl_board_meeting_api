"""Home "needs your attention" items (spec 07 CR-01), collected in one place."""

from typing import Any

from sqlalchemy.orm import Session

from app.clock import today
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.repositories.note_taker_repository import NoteTakerRepository
from app.roster import PERSONAS
from app.services import agenda, assistant_reports, minutes_approval, reports


# Board members (directors) who vote but are not executives or staff.
def _board_members() -> set[str]:
    return {p for p, v in PERSONAS.items() if v["votes"] and v["active"] and p != "chair"}


def _secretary_attention(db: Session) -> list[dict[str, Any]]:
    """Secretary: start notes once the agenda is published, finish them, then send the minutes."""
    out: list[dict[str, Any]] = []
    agenda_repo = AgendaRepository(db)
    notes_repo = LiveNotesRepository(db)
    approval_repo = MinutesApprovalRepository(db)
    for meeting in MeetingRepository(db).list_all():
        link = f"/real-meetings/{meeting.id}"
        notes = notes_repo.get(meeting.id)
        approval = approval_repo.get(meeting.id)
        handed_over = NoteTakerRepository(db).get(meeting.id) is not None  # their card, not hers
        # Gate on "agenda published + notes not started" (not date) so UAT works with frozen today.
        if notes is None and not handed_over and agenda_repo.latest_version(meeting.id):
            out.append(
                {
                    "text": f"Take live notes for the {meeting.title} ({meeting.meeting_date:%B} {meeting.meeting_date.day}, {meeting.meeting_date.year})",
                    "link": link + "/notes",
                    "late": False,
                }
            )
        # Once minutes are in the approval step, that flow owns the Home items (returned card etc).
        if notes and notes.ended_at is None and approval is None and not handed_over:
            out.append(
                {
                    "text": f"Live notes for the {meeting.title} are open — carry on, and end the meeting when it finishes",
                    "link": link + "/notes",
                    "late": False,
                }
            )
        if notes and notes.ended_at and (approval is None or approval.status == "draft"):
            out.append(
                {
                    "text": f"Send the {meeting.title} minutes to the chair for approval",
                    "link": link,
                    "late": False,
                }
            )
    return out


def _note_taker_attention(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Someone the secretary or chair asked to take a meeting's notes, until they end it."""
    out: list[dict[str, Any]] = []
    for row in NoteTakerRepository(db).for_person(persona_id):
        meeting = MeetingRepository(db).get(row.meeting_id)
        notes = LiveNotesRepository(db).get(row.meeting_id)
        if meeting is None or (notes and notes.ended_at):
            continue
        day = f"{meeting.meeting_date:%B} {meeting.meeting_date.day}, {meeting.meeting_date.year}"
        out.append(
            {
                "text": f"You are taking the notes for the {meeting.title} ({day})",
                "link": f"/real-meetings/{meeting.id}",
                "late": False,
            }
        )
    return out


def _board_member_attention(db: Session) -> list[dict[str, Any]]:
    """Board members: review agenda before upcoming meeting; read minutes once approved."""
    now = today()
    out: list[dict[str, Any]] = []
    approval_repo = MinutesApprovalRepository(db)
    approved_ids = {row.meeting_id for row in approval_repo.list_with_status("approved")}
    for row in approval_repo.list_with_status("approved"):
        label = minutes_approval.meeting_label(db, row.meeting_id)
        out.append(
            {
                "text": f"The {label} minutes have been approved — available to read",
                "link": f"/real-meetings/{row.meeting_id}",
                "late": False,
            }
        )
    # Upcoming scheduled meetings with agenda published.
    agenda_repo = AgendaRepository(db)
    notes_repo = LiveNotesRepository(db)
    for meeting in MeetingRepository(db).list_all():
        if meeting.id in approved_ids or meeting.meeting_date < now:
            continue
        if not agenda_repo.latest_version(meeting.id):
            continue
        notes = notes_repo.get(meeting.id)
        if notes and notes.ended_at:
            continue
        out.append(
            {
                "text": f"The {meeting.title} agenda is published — review it before the meeting",
                "link": f"/real-meetings/{meeting.id}",
                "late": False,
            }
        )
    return out


def _next_date_attention(db: Session) -> list[dict[str, Any]]:
    """Chair and secretary: when no board meeting is coming up, set the next date (the cycle starts here)."""
    if any(m.meeting_date >= today() for m in MeetingRepository(db).list_all()):
        return []
    return [
        {
            "text": "No board meeting is scheduled — set the date of the next meeting",
            "link": "/?new=meeting",
            "late": False,
        }
    ]


def collect(db: Session, persona_id: str) -> list[dict[str, Any]]:
    if not minutes_approval.board_cycle_enabled():
        return []
    names = {p: v["name"] for p, v in PERSONAS.items()}
    sent_to_me = (
        _note_taker_attention(db, persona_id)
        + assistant_reports.attention(db, persona_id)
        + reports.recipient_attention(db, persona_id)
    )
    if persona_id == "sec":
        # Returned minutes first: it is the only item that blocks someone else.
        return (
            minutes_approval.attention(db, persona_id)
            + _next_date_attention(db)
            + _secretary_attention(db)
            + agenda.attention(db, persona_id)
            + reports.attention(db, persona_id, names)
            + sent_to_me
        )
    base = (
        reports.attention(db, persona_id, names)
        + agenda.attention(db, persona_id)
        + minutes_approval.attention(db, persona_id)
    )
    if persona_id == "chair":
        base = _next_date_attention(db) + base
    elif persona_id in _board_members():
        base += _board_member_attention(db)
    return base + sent_to_me
