"""All database access for answers to "Is this agenda okay?"."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agenda_vote import AgendaVote


class AgendaVoteRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, meeting_id: str, version: int, user_id: str) -> AgendaVote | None:
        return self.db.get(AgendaVote, (meeting_id, version, user_id))

    def for_version(self, meeting_id: str, version: int) -> list[AgendaVote]:
        q = select(AgendaVote).where(AgendaVote.meeting_id == meeting_id, AgendaVote.version == version)
        return list(self.db.execute(q).scalars())

    def save(self, meeting_id: str, version: int, user_id: str, vote: str, reason: str | None) -> AgendaVote:
        row = self.get(meeting_id, version, user_id)
        if row is None:
            row = AgendaVote(meeting_id=meeting_id, version=version, user_id=user_id)
            self.db.add(row)
        row.vote, row.reason = vote, reason
        self.db.commit()
        self.db.refresh(row)
        return row
