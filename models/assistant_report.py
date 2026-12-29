"""Reports written in Ask the assistant: the writer uploads supporting files, the assistant drafts
from them, the writer edits and saves, then sends it to one or more board members. Status: draft ->
submitted -> read (every recipient opened it); each recipient's reading is in
assistant_report_recipients. Files stay with the report (never in the document
library or search), like report_files.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AssistantReport(Base):
    __tablename__ = "assistant_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author: Mapped[str] = mapped_column(String(32))  # user id
    title: Mapped[str] = mapped_column(String(256))
    body: Mapped[str] = mapped_column(Text, default="")
    meeting_id: Mapped[str | None] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True
    )
    recipient: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | submitted | read
    kind: Mapped[str | None] = mapped_column(String(32), nullable=True)  # 'general' | 'consolidated'
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssistantReportFile(Base):
    __tablename__ = "assistant_report_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int] = mapped_column(Integer, ForeignKey("assistant_reports.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssistantReportRecipient(Base):
    """Who a report goes to, and when each of them first opened it. (The report's own
    `recipient` column keeps the first one, for reports sent before this table.)"""

    __tablename__ = "assistant_report_recipients"

    report_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assistant_reports.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
