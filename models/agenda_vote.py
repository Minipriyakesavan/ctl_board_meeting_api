"""A board member's answer to "Is this agenda okay?" for one published version (CR-01).
One answer per person per version: a new version asks again, and earlier answers stay."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AgendaVote(Base):
    __tablename__ = "agenda_votes"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    vote: Mapped[str] = mapped_column(String(8))  # yes | no
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)  # required for "no"
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
