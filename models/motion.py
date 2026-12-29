"""Real board motions and votes, replacing demo.py's in-memory MOTIONS dict (W5).

persona_id is a plain string, not a foreign key — there is no personas table (see
app/routers/demo.py's PERSONAS dict, the roster's source of truth). meeting_label is free
text, not a foreign key either — real meetings are derived from CTL-Docs folder names
(app/services/real_meetings.py), never stored in a table of their own.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

# Quorum is 3 of 5 voting directors (docs/spec/00-overview.md). Shared with live notes attendance.
DEFAULT_QUORUM = 3


class Motion(Base):
    __tablename__ = "motions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(512))
    text: Mapped[str] = mapped_column(Text)
    proposer: Mapped[str] = mapped_column(String(32))  # persona id
    seconder: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|closed
    quorum: Mapped[int] = mapped_column(Integer, default=DEFAULT_QUORUM)
    meeting_label: Mapped[str | None] = mapped_column(String(256), nullable=True)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(32))  # persona id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    votes: Mapped[list["MotionVote"]] = relationship(back_populates="motion", cascade="all, delete-orphan")


class MotionVote(Base):
    __tablename__ = "motion_votes"

    motion_id: Mapped[int] = mapped_column(ForeignKey("motions.id", ondelete="CASCADE"), primary_key=True)
    persona_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    choice: Mapped[str] = mapped_column(String(16))  # for|against|abstain
    voted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    motion: Mapped[Motion] = relationship(back_populates="votes")
