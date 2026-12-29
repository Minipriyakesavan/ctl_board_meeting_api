"""All database access for Ask the assistant's memory and chat files. Every query is for one
person: nobody reads or deletes another person's memory or files."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, defer

from app.models.assistant_chat import AssistantChatFile, AssistantMemory


class AssistantChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- memory ---
    def memories(self, user_id: str) -> list[AssistantMemory]:
        q = select(AssistantMemory).where(AssistantMemory.user_id == user_id)
        return list(self.db.execute(q.order_by(AssistantMemory.created_at, AssistantMemory.id)).scalars())

    def add_memory(self, user_id: str, text: str) -> AssistantMemory:
        row = AssistantMemory(user_id=user_id, text=text)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_memory(self, user_id: str, memory_id: int) -> bool:
        r = self.db.execute(
            delete(AssistantMemory).where(AssistantMemory.id == memory_id, AssistantMemory.user_id == user_id)
        )
        self.db.commit()
        return bool(r.rowcount)  # type: ignore[attr-defined]

    def clear_memories(self, user_id: str) -> int:
        r = self.db.execute(delete(AssistantMemory).where(AssistantMemory.user_id == user_id))
        self.db.commit()
        return int(r.rowcount)  # type: ignore[attr-defined]

    # --- chat files ---
    def files(self, user_id: str) -> list[AssistantChatFile]:
        q = (
            select(AssistantChatFile)
            .options(defer(AssistantChatFile.text))
            .where(AssistantChatFile.user_id == user_id)
        )
        return list(self.db.execute(q.order_by(AssistantChatFile.id)).scalars())

    def files_by_id(self, user_id: str, ids: list[int]) -> list[AssistantChatFile]:
        if not ids:
            return []
        q = select(AssistantChatFile).where(
            AssistantChatFile.user_id == user_id, AssistantChatFile.id.in_(ids)
        )
        return list(self.db.execute(q.order_by(AssistantChatFile.id)).scalars())

    def add_file(self, user_id: str, filename: str, size: int, text: str) -> AssistantChatFile:
        row = AssistantChatFile(user_id=user_id, filename=filename, size=size, text=text)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def delete_file(self, user_id: str, file_id: int) -> bool:
        r = self.db.execute(
            delete(AssistantChatFile).where(
                AssistantChatFile.id == file_id, AssistantChatFile.user_id == user_id
            )
        )
        self.db.commit()
        return bool(r.rowcount)  # type: ignore[attr-defined]

    def clear_files(self, user_id: str, older_than: timedelta | None = None) -> int:
        q = delete(AssistantChatFile).where(AssistantChatFile.user_id == user_id)
        if older_than is not None:
            q = q.where(AssistantChatFile.created_at < datetime.now(timezone.utc) - older_than)  # noqa: UP017 — Python 3.10
        r = self.db.execute(q)
        self.db.commit()
        return int(r.rowcount)  # type: ignore[attr-defined]
