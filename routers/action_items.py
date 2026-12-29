"""HTTP only (CLAUDE.md): the owner marks an action item from approved minutes as done."""

from typing import Any

from fastapi import APIRouter, Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.database import get_db
from app.repositories.action_item_repository import ActionItemRepository
from app.repositories.meeting_repository import MeetingRepository
from app.routers.communications import notify
from app.routers.demo import _persona
from app.services import action_items as svc
from app.services.live_notes import SECRETARY
from app.services.minutes_approval import board_cycle_enabled

router = APIRouter()


@router.post("/scheduled-meetings/{meeting_id}/actions/{action_id}/done")
def mark_done(
    meeting_id: str,
    action_id: str,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _persona(demo_persona)
    meeting = MeetingRepository(db).get(meeting_id) if board_cycle_enabled() else None
    action = svc.find(db, meeting_id, action_id) if meeting else None
    # Only the owner, and only once the minutes are approved; anyone else gets 404.
    if meeting is None or action is None or action.get("owner") != persona["id"]:
        raise HTTPException(status_code=404, detail="Not found")
    if not ActionItemRepository(db).mark_done(meeting_id, action_id, persona["id"]):
        return {"done": True}  # already done: nobody is told twice
    sentence = f'{persona["name"]} marked "{action["text"]}" done (from the {meeting.title} minutes)'
    write_audit(persona["id"], "action.done", meeting_id, sentence)
    # Home promises it: "When you mark one as done, the board secretary is told" (23 Dec 2026).
    notify(
        db,
        persona,
        meeting,
        [SECRETARY],
        f'{persona["name"]} finished an action item: {action["text"]}',
        f"{sentence}.",
    )
    return {"done": True}
