"""Ask the assistant's memory and the files attached in the chat (CR-01).

A memory is a short note one person asked the assistant to keep ("remember that I am the CFO");
only that person sees it, and they can delete it. A chat file keeps only the text read from an
uploaded file (not the file itself), for the person who uploaded it, until they clear the chat.
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AssistantMemory(Base):
    __tablename__ = "assistant_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssistantChatFile(Base):
    __tablename__ = "assistant_chat_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)  # what was read from it; the file itself is not kept
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
