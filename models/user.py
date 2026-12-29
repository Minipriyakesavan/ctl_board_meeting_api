"""Board users and their sign-in sessions.

User ids for the original 11 people are the old persona ids ("chair", "sec", "coo", "ellis"...):
motions, live notes, reports, uploads and the audit log all store them, and role rules key off
them (app/services/agenda.EDITORS, app/services/reports.EXECUTIVES). Users are never deleted,
only disabled, so old records keep a name.
"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(64))  # display label: "Board member", "CFO"...
    votes: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True)
    # Null until the person sets their own: sign-in then accepts DEFAULT_USER_PASSWORD from .env.
    password_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sort_order: Mapped[int] = mapped_column(Integer, default=0)  # the old roster order; new people last
    # Profile (Nov 2026): all optional, edited by the person themself or the chair/secretary.
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    company: Mapped[str | None] = mapped_column(String(128), nullable=True)
    committees: Mapped[str | None] = mapped_column(String(256), nullable=True)
    joined_board: Mapped[date | None] = mapped_column(Date, nullable=True)
    about: Mapped[str | None] = mapped_column(Text, nullable=True)


class UserPhoto(Base):
    """Kept apart from users so listing people never loads image bytes."""

    __tablename__ = "user_photos"

    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id"), primary_key=True)
    content_type: Mapped[str] = mapped_column(String(32))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the cookie
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
