"""All database access for scheduled meetings lives here (CLAUDE.md: never write SQL outside
repositories/).
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.meeting import Meeting


class MeetingRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_all(self) -> list[Meeting]:
        return list(self.db.execute(select(Meeting).order_by(Meeting.meeting_date)).scalars())

    def get(self, meeting_id: str) -> Meeting | None:
        return self.db.get(Meeting, meeting_id)

    def create(
        self,
        meeting_id: str,
        title: str,
        meeting_date: date,
        start_time: str,
        location: str | None,
        created_by: str,
    ) -> Meeting:
        m = Meeting(
            id=meeting_id,
            title=title,
            meeting_date=meeting_date,
            start_time=start_time,
            location=location,
            created_by=created_by,
        )
        self.db.add(m)
        self.db.commit()
        self.db.refresh(m)
        return m

    def update(
        self, meeting: Meeting, title: str, meeting_date: date, start_time: str, location: str | None
    ) -> None:
        meeting.title = title
        meeting.meeting_date = meeting_date
        meeting.start_time = start_time
        meeting.location = location
        self.db.commit()

    def set_dinner(self, meeting: Meeting, location: str | None, time: str | None) -> None:
        meeting.dinner_location, meeting.dinner_time = location, time
        self.db.commit()

    def mark_invited(self, meeting: Meeting, when: datetime) -> None:
        meeting.invited_at = when
        meeting.calendar_sequence = meeting.calendar_sequence or 0
        self.db.commit()

    def bump_calendar(self, meeting: Meeting) -> None:
        meeting.calendar_sequence = (meeting.calendar_sequence or 0) + 1
        self.db.commit()

    def delete(self, meeting: Meeting) -> None:
        """Agenda, reports, notes, invitations and answers go with it (ON DELETE CASCADE);
        personal notes and the minutes approval have no foreign key, so remove them here."""
        from sqlalchemy import delete as sql_delete

        from app.models.minutes_approval import MinutesApproval
        from app.models.personal_note import PersonalNote

        self.db.execute(sql_delete(PersonalNote).where(PersonalNote.meeting_id == meeting.id))
        self.db.execute(sql_delete(MinutesApproval).where(MinutesApproval.meeting_id == meeting.id))
        self.db.delete(meeting)
        self.db.commit()

    def set_agenda_lead_days(self, meeting: Meeting, days: int) -> None:
        meeting.agenda_lead_days = days
        self.db.commit()
