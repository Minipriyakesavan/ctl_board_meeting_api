"""Highlights, private notes and shared comments a person makes on a paragraph of a board paper
(Documents → Open → Highlight / Add note / Comment). Kept in the database so they survive
restarts; they used to live in a list in memory (routers/demo.py) and were lost on every deploy.
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DocumentNote(Base):
    __tablename__ = "document_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_key: Mapped[str] = mapped_column(String(256), index=True)  # document id (or old filename)
    paragraph: Mapped[int | None] = mapped_column(Integer, nullable=True)  # index in the viewer
    # Marks made on the original pages: the page number (from 0); start/end are then positions in
    # that page's text. Null = made in the Text view (paragraph is set instead).
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The selected words: character positions in that block's text as shown in the viewer.
    # Null = the whole block (notes made before word selection existed).
    start_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")  # the paragraph's text, for showing later
    kind: Mapped[str] = mapped_column(String(16))  # highlight | note | comment
    text: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(String(32), index=True)
    visibility: Mapped[str] = mapped_column(String(8))  # me | all
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
