"""A board member who cannot attend a meeting, and the board member who stands in for them (CR-01).

The stand-in only takes notes in their own account and sends them to the secretary: no vote, no
quorum, no minutes or live-notes access. One stand-in per absent member per meeting."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MeetingStandIn(Base):
    __tablename__ = "meeting_stand_ins"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[str] = mapped_column(String(32), primary_key=True)  # the one on leave
    stand_in_id: Mapped[str] = mapped_column(String(32), index=True)
    assigned_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
