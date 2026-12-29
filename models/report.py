"""Executive reports for a scheduled meeting (spec 10, CR-01).

The CFO, CIO and CGO each have one report request per meeting. They upload their files and
submit to the CEO/COO, who accept or return each one, then upload the consolidated report and
send the pack to the chair. The chair attaches pack files to agenda items.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReportRequest(Base):
    __tablename__ = "report_requests"
    __table_args__ = (UniqueConstraint("meeting_id", "executive"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(String(256), ForeignKey("meetings.id", ondelete="CASCADE"))
    executive: Mapped[str] = mapped_column(String(32))  # persona id: cfo | cio | cgo
    status: Mapped[str] = mapped_column(
        String(16), default="requested"
    )  # requested|submitted|returned|accepted
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    return_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)  # uploaded files
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ReportPack(Base):
    """The consolidated pack the CEO/COO send to the chair. One row = sent."""

    __tablename__ = "report_packs"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    # The consolidated report: an uploaded file (cover_file_id) or, for older packs, a library document.
    cover_document_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cover_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_by: Mapped[str] = mapped_column(String(32))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReportRecipient(Base):
    """Who a report sent from the meeting page went to (chosen by the sender): an executive's
    report (kind "report") or the consolidated report (kind "pack"). read_at: opened its file."""

    __tablename__ = "report_recipients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(String(256), ForeignKey("meetings.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    sender: Mapped[str] = mapped_column(String(32))
    recipient: Mapped[str] = mapped_column(String(32), index=True)
    file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # what the notice opens
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
