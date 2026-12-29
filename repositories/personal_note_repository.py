"""All database access for personal notes lives here (CLAUDE.md: never write SQL outside repositories/)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.personal_note import PersonalNote


class PersonalNoteRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, persona_id: str, meeting_id: str) -> PersonalNote | None:
        stmt = select(PersonalNote).where(
            PersonalNote.persona_id == persona_id, PersonalNote.meeting_id == meeting_id
        )
        return self.db.execute(stmt).scalars().first()

    def list_for(self, persona_id: str) -> list[PersonalNote]:
        stmt = (
            select(PersonalNote)
            .where(PersonalNote.persona_id == persona_id)
            .order_by(PersonalNote.updated_at.desc())
        )
        return list(self.db.execute(stmt).scalars())

    def save(self, persona_id: str, meeting_id: str, data: dict[str, Any], version: int) -> PersonalNote:
        row = self.get(persona_id, meeting_id)
        if row is None:
            row = PersonalNote(persona_id=persona_id, meeting_id=meeting_id, data=data, version=1)
            self.db.add(row)
        else:
            if row.version != version:
                raise ValueError(f"Conflict: expected version {row.version}, got {version}")
            row.data = data
            row.version += 1
            row.updated_at = datetime.now(timezone.utc)  # noqa: UP017
        self.db.commit()
        self.db.refresh(row)
        return row
