"""All database access for live notes lives here (CLAUDE.md: never write SQL outside repositories/)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.live_notes import LiveNotes

EMPTY: dict[str, Any] = {"attendance": [], "items": {}}


class LiveNotesRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, meeting_id: str) -> LiveNotes | None:
        return self.db.get(LiveNotes, meeting_id)

    def create(self, meeting_id: str, started_by: str) -> LiveNotes:
        row = LiveNotes(meeting_id=meeting_id, data=EMPTY, version=0, started_by=started_by)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def save(self, row: LiveNotes, data: dict[str, Any]) -> int:
        row.data = data
        row.version += 1
        self.db.commit()
        return row.version

    def end(self, row: LiveNotes, ended_by: str) -> None:
        row.ended_at = datetime.now(timezone.utc)  # noqa: UP017 — server Python version unconfirmed
        row.ended_by = ended_by
        self.db.commit()

    def reopen(self, row: LiveNotes) -> None:
        row.ended_at = None
        row.ended_by = None
        self.db.commit()

    def delete(self, meeting_id: str) -> None:
        row = self.get(meeting_id)
        if row is not None:
            self.db.delete(row)
            self.db.commit()
