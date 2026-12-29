"""CR-01: the chair approves the minutes (docs/spec/06-minutes.md, CR-01 section).

Secretary sends the minutes to the chair; the chair approves them or returns them with a
reason. Behind FEATURE_BOARD_CYCLE (on by default; set it to false to hide — 404).

Eligible meetings: any scheduled meeting once the secretary has ended its live notes (the
minutes are built from them).
"""

from __future__ import annotations

import os

from sqlalchemy.orm import Session

from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository

# action -> the only persona allowed to do it
ALLOWED = {"send": "sec", "return": "chair", "approve": "chair"}


class MinutesError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def board_cycle_enabled() -> bool:
    return os.environ.get("FEATURE_BOARD_CYCLE", "true").lower() == "true"


def check_allowed(persona_id: str, action: str) -> None:
    """Allowed role passes. The other minutes editor (chair/secretary) gets a plain 403;
    everyone else gets 404, so the action isn't revealed (spec 06 CR-01)."""
    if persona_id == ALLOWED[action]:
        return
    if persona_id in ("chair", "sec"):
        messages = {
            "send": "The board secretary sends the minutes to the chair.",
            "return": "Only the chair can return the minutes.",
            "approve": "The chair approves the minutes. Send them to the chair instead.",
        }
        raise MinutesError(403, messages.get(action, "You can't do this."))
    raise MinutesError(404, "Not found")


def transition(
    status: str, action: str, reason: str | None = None, direct: bool = False
) -> tuple[str, str | None]:
    """Pure state rule: (current status, action) -> (new status, return reason).
    `direct`: someone other than the secretary took the notes (e.g. the secretary is away), so the
    chair may also approve the draft without it being sent first."""
    if action == "send":
        if status != "draft":
            raise MinutesError(409, "These minutes are not a draft, so they cannot be sent.")
        return "with_chair", None
    if action == "return":
        reason = (reason or "").strip()
        if not reason:
            raise MinutesError(400, "Say what needs changing so the secretary can fix it.")
        if len(reason) > 500:
            raise MinutesError(400, "Keep the reason under 500 characters.")
        if status != "with_chair":
            raise MinutesError(409, "These minutes are not waiting for your approval.")
        return "draft", reason
    if action == "approve":
        if status == "draft" and direct:
            return "approved", None
        if status != "with_chair":
            raise MinutesError(409, "The secretary has not sent these minutes for approval yet.")
        return "approved", None
    raise ValueError(action)


def view(status: str, return_reason: str | None, persona_id: str, direct: bool = False) -> dict[str, object]:
    return {
        "status": status,
        "return_reason": return_reason,
        "can_send": persona_id == "sec" and status == "draft",
        "can_approve": persona_id == "chair" and (status == "with_chair" or (status == "draft" and direct)),
        "can_return": persona_id == "chair" and status == "with_chair",
    }


def sentence(name: str, action: str, reason: str | None, label: str, taker: str | None = None) -> str:
    if action == "approve" and taker:
        return (
            f"{name} approved the {label} minutes directly ({taker} took the notes, "
            "so they were not sent by the secretary first)"
        )
    return {
        "send": f"{name} sent the {label} minutes to the chair for approval",
        "return": f"{name} returned the {label} minutes: {reason}",
        "approve": f"{name} approved the {label} minutes",
    }[action]


def meeting_label(db: Session, meeting_id: str) -> str:
    meeting = MeetingRepository(db).get(meeting_id)
    return meeting.title if meeting else meeting_id


def eligible(db: Session, meeting_id: str) -> bool:
    """A scheduled meeting whose live notes have ended (or whose minutes are already in the
    approval step — a return reopens the notes)."""
    notes = LiveNotesRepository(db).get(meeting_id)
    if notes is None:
        return False
    return notes.ended_at is not None or MinutesApprovalRepository(db).get(meeting_id) is not None


def attention(db: Session, persona_id: str) -> list[dict[str, str]]:
    """Extra Home "needs your attention" items (spec 07 CR-01). Empty with the flag off."""
    if not board_cycle_enabled() or persona_id not in ("chair", "sec"):
        return []
    repo = MinutesApprovalRepository(db)
    if persona_id == "chair":
        return [
            {
                "text": f"The {meeting_label(db, row.meeting_id)} minutes are ready for your approval",
                "link": f"/real-meetings/{row.meeting_id}",
            }
            for row in repo.list_with_status("with_chair")
        ]
    return [
        {
            "text": f"The chair returned the {meeting_label(db, row.meeting_id)} minutes: "
            f"{row.return_reason}",
            "link": f"/real-meetings/{row.meeting_id}",
        }
        for row in repo.list_returned()
    ]
