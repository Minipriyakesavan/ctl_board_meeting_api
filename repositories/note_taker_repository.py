"""All database access for who takes a meeting's notes."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.meeting import NoteTaker


class NoteTakerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, meeting_id: str) -> NoteTaker | None:
        return self.db.get(NoteTaker, meeting_id)

    def for_person(self, user_id: str) -> list[NoteTaker]:
        return list(self.db.execute(select(NoteTaker).where(NoteTaker.assignee == user_id)).scalars())

    def assign(self, meeting_id: str, assignee: str, by: str) -> None:
        row = self.get(meeting_id)
        if row is None:
            self.db.add(NoteTaker(meeting_id=meeting_id, assignee=assignee, assigned_by=by))
        else:
            row.assignee, row.assigned_by, row.assigned_at = assignee, by, func.now()
        self.db.commit()

    def clear(self, meeting_id: str) -> None:
        row = self.get(meeting_id)
        if row is not None:
            self.db.delete(row)
            self.db.commit()
