"""All database access for minutes approvals lives here (CLAUDE.md: never write SQL outside
repositories/).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.minutes_approval import MinutesApproval


class MinutesApprovalRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, meeting_id: str) -> MinutesApproval | None:
        return self.db.get(MinutesApproval, meeting_id)

    def list_with_status(self, status: str) -> list[MinutesApproval]:
        stmt = select(MinutesApproval).where(MinutesApproval.status == status)
        return list(self.db.execute(stmt).scalars())

    def list_returned(self) -> list[MinutesApproval]:
        stmt = select(MinutesApproval).where(
            MinutesApproval.status == "draft", MinutesApproval.return_reason.is_not(None)
        )
        return list(self.db.execute(stmt).scalars())

    def save(self, meeting_id: str, status: str, return_reason: str | None, updated_by: str) -> None:
        row = self.get(meeting_id)
        if row is None:
            row = MinutesApproval(meeting_id=meeting_id)
            self.db.add(row)
        row.status = status
        row.return_reason = return_reason
        row.updated_by = updated_by
        self.db.commit()

    def delete(self, meeting_id: str) -> None:
        row = self.get(meeting_id)
        if row is not None:
            self.db.delete(row)
            self.db.commit()
