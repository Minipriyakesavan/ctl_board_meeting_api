"""All database access for meeting stand-ins."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.stand_in import MeetingStandIn


class StandInRepository:
    def __init__(self, db: Session):
        self.db = db

    def for_meeting(self, meeting_id: str) -> list[MeetingStandIn]:
        q = select(MeetingStandIn).where(MeetingStandIn.meeting_id == meeting_id)
        return list(self.db.execute(q.order_by(MeetingStandIn.created_at)).scalars())

    def get(self, meeting_id: str, member_id: str) -> MeetingStandIn | None:
        return self.db.get(MeetingStandIn, (meeting_id, member_id))

    def set(self, meeting_id: str, member_id: str, stand_in_id: str, assigned_by: str) -> MeetingStandIn:
        row = self.get(meeting_id, member_id)
        if row is None:
            row = MeetingStandIn(meeting_id=meeting_id, member_id=member_id)
            self.db.add(row)
        row.stand_in_id, row.assigned_by = stand_in_id, assigned_by
        self.db.commit()
        self.db.refresh(row)
        return row

    def remove(self, meeting_id: str, member_id: str) -> bool:
        r = self.db.execute(
            delete(MeetingStandIn).where(
                MeetingStandIn.meeting_id == meeting_id, MeetingStandIn.member_id == member_id
            )
        )
        self.db.commit()
        return bool(r.rowcount)  # type: ignore[attr-defined]
