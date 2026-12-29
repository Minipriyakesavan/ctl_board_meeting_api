"""All database access for action-item completion lives here (CLAUDE.md)."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.action_item import ActionItemDone


class ActionItemRepository:
    def __init__(self, db: Session):
        self.db = db

    def done_ids(self, meeting_id: str) -> set[str]:
        stmt = select(ActionItemDone.action_id).where(ActionItemDone.meeting_id == meeting_id)
        return set(self.db.execute(stmt).scalars())

    def mark_done(self, meeting_id: str, action_id: str, done_by: str) -> bool:
        """True when it was marked now (False: it was already done)."""
        if self.db.get(ActionItemDone, (meeting_id, action_id)) is not None:
            return False
        self.db.add(ActionItemDone(meeting_id=meeting_id, action_id=action_id, done_by=done_by))
        self.db.commit()
        return True

    def clear(self, meeting_id: str) -> None:
        self.db.execute(delete(ActionItemDone).where(ActionItemDone.meeting_id == meeting_id))
        self.db.commit()
