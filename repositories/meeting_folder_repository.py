"""All database access for meetings' Documents folders."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.meeting import MeetingFolder


class MeetingFolderRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, meeting_id: str) -> MeetingFolder | None:
        return self.db.get(MeetingFolder, meeting_id)

    def list_all(self) -> list[MeetingFolder]:
        return list(self.db.execute(select(MeetingFolder)).scalars())

    def add(self, meeting_id: str, name: str, year: int) -> tuple[MeetingFolder, bool]:
        """(folder, created). The meeting id is the key, so a retry or a second request at the
        same moment finds the folder already there instead of making another."""
        row = MeetingFolder(meeting_id=meeting_id, name=name, year=year)
        self.db.add(row)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.get(meeting_id)
            if existing is None:
                raise
            return existing, False
        self.db.refresh(row)
        return row, True

    def rename(self, row: MeetingFolder, name: str, year: int) -> None:
        row.name, row.year = name, year
        self.db.commit()
