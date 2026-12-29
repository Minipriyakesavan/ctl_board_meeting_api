"""Agenda for a scheduled meeting (spec 03, CR-01 additions).

agenda_items is the chair's working copy — only the chair and secretary see it. Publishing
freezes a numbered copy into agenda_versions; everyone else only ever reads the latest
version, so edits made after publishing stay private until the chair republishes.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AgendaItem(Base):
    __tablename__ = "agenda_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(String(256), ForeignKey("meetings.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(512))
    presenter: Mapped[str] = mapped_column(String(256))  # real name, like the real 2025 agendas
    minutes: Mapped[int] = mapped_column(Integer)
    item_type: Mapped[str] = mapped_column(String(16))  # decision|discussion|report|information
    # Linked papers from the executive report pack: [{"document_id": 42, "name": "…"}]. Null = none.
    papers: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)


class AgendaVersion(Base):
    __tablename__ = "agenda_versions"
    __table_args__ = (UniqueConstraint("meeting_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(String(256), ForeignKey("meetings.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON)  # frozen copy of agenda_items
    published_by: Mapped[str] = mapped_column(String(32))  # persona id
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
