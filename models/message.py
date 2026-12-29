"""The board's communications kept in the app: invitations, changes, notes from the chair or
secretary and RSVP confirmations. Each has one row per person it went to, with whether it was
emailed and when that person acknowledged it. And each member's RSVP for a meeting.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str | None] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(32))  # invitation | change | note | rsvp
    subject: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text)
    needs_ack: Mapped[bool] = mapped_column(Boolean, default=False)
    sender_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageRecipient(Base):
    __tablename__ = "message_recipients"

    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # sent | not_set_up (no email server yet) | no_email (person has no address) | failed
    email_status: Mapped[str] = mapped_column(String(32))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MeetingRsvp(Base):
    __tablename__ = "meeting_rsvps"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    attending: Mapped[str] = mapped_column(String(8))  # yes | no | maybe
    dinner: Mapped[str | None] = mapped_column(String(8), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # in_person | virtual — asked when the answer is yes; null for no / maybe and older answers
    attendance_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)


class MessageGuest(Base):
    """Someone outside the app (no account) who was sent the message by email only."""

    __tablename__ = "message_guests"

    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    email_status: Mapped[str] = mapped_column(String(32))  # same values as MessageRecipient


class MessageAttachment(Base):
    """A file sent with a message: attached to every email and downloadable on the Messages page."""

    __tablename__ = "message_attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
