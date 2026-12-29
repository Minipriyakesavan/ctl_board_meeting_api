"""Scheduled board meetings (CR-01). The 2025 meetings still come from the CTL-Docs folder names
(app/services/real_meetings.py); meetings that haven't happened yet live here. The agenda,
executive reports and live notes for a meeting will hang off this table.
"""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Meeting(Base):
    __tablename__ = "meetings"

    id: Mapped[str] = mapped_column(String(256), primary_key=True)  # slug, used in URLs
    title: Mapped[str] = mapped_column(String(256))
    meeting_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[str] = mapped_column(String(16))  # "13:00"
    location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    # Days before the meeting the agenda should be published (spec 03 CR-01). Null = default 21.
    agenda_lead_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(32))  # persona id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    dinner_location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    dinner_time: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "18:30"
    # Set when the chair/secretary sends the invitation; changes after that go out as updates.
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Calendar file version: raised on every date/time/place change so calendars replace the event.
    calendar_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True)


class MeetingFolder(Base):
    """The meeting's one folder on the Documents page, e.g. "1st Board Meeting February 17 2027"
    under 2027. Named like the CTL-Docs folders, so papers later filed in CTL-Docs under the same
    name land in the same folder. The meeting's uploads (agenda file, reports) show in it too;
    they stay in the database and never enter the document library or the assistant."""

    __tablename__ = "meeting_folders"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(256))
    year: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NoteTaker(Base):
    """Who takes the notes for a meeting, when the secretary has handed it to someone else (for
    example while she is on leave). No row means the secretary takes them. The notes themselves
    stay with the meeting (live_notes), so a change of note-taker never loses what was written."""

    __tablename__ = "note_takers"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    assignee: Mapped[str] = mapped_column(String(32))  # user id
    assigned_by: Mapped[str] = mapped_column(String(32))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
