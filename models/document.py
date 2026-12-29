"""Real documents ingested from CTL-Docs (per docs/spec/02-meetings-documents.md, W2-03/W2-05).

Replaces demo.py's static DOCUMENTS dict for the real board-paper corpus. Text is extracted
once at ingest time (app/jobs/ingest_documents.py) and stored per page/slide/sheet here, with a
Postgres full-text search column — the project's settled search approach (CLAUDE.md), not a
vector database.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Path relative to the CTL_DOCS_PATH root, e.g. "2025 Board Meetings/1st Board Meeting
    # February 11 2025/MINUTES February 11 2025 CTL BOARD MEETING FINAL.pdf". Never the
    # absolute host path — that would leak local filesystem layout.
    #
    # Unique on relative_path, not sha256: the same file content can legitimately appear under
    # two different meeting folders (a report resent the next quarter) — each occurrence gets
    # its own row so citations credit the right meeting. sha256 only tells us whether a given
    # path's file changed since the last ingest, so a re-run can skip unchanged files.
    relative_path: Mapped[str] = mapped_column(String(1024), unique=True)
    filename: Mapped[str] = mapped_column(String(512))
    # The meeting folder name, e.g. "1st Board Meeting February 11 2025" — used for the
    # "draft agenda" visibility rule once real meetings link to real documents.
    meeting: Mapped[str] = mapped_column(String(256))
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # idempotent re-ingest (W2-06)
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending|indexed|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunk(Base):
    """One page (PDF), slide (PPTX) or sheet (XLSX) of extracted text."""

    __tablename__ = "document_chunks"
    __table_args__ = (Index("ix_document_chunks_tsv", "content_tsv", postgresql_using="gin"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    content_tsv: Mapped[str] = mapped_column(TSVECTOR)

    document: Mapped[Document] = relationship(back_populates="chunks")
