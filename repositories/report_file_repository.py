"""The one place uploaded report files are stored and read (CLAUDE.md: SQL only in repositories/).
Swap this class's internals to move storage to MinIO later; nothing else needs to change."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, defer

from app.models.report_file import ReportFile


class ReportFileRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(
        self, meeting_id: str, uploaded_by: str, filename: str, content_type: str, data: bytes
    ) -> ReportFile:
        row = ReportFile(
            meeting_id=meeting_id,
            uploaded_by=uploaded_by,
            filename=filename,
            content_type=content_type,
            size=len(data),
            data=data,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get(self, file_id: int) -> ReportFile | None:
        """With the bytes — only for downloading."""
        return self.db.get(ReportFile, file_id)

    def describe(self, ids: list[int]) -> dict[int, ReportFile]:
        """Names and sizes only (the bytes are not loaded)."""
        if not ids:
            return {}
        stmt = select(ReportFile).options(defer(ReportFile.data)).where(ReportFile.id.in_(ids))
        return {f.id: f for f in self.db.execute(stmt).scalars()}

    def list_for_meeting(self, meeting_id: str) -> list[ReportFile]:
        """Names and sizes only."""
        stmt = (
            select(ReportFile)
            .options(defer(ReportFile.data))
            .where(ReportFile.meeting_id == meeting_id)
            .order_by(ReportFile.id)
        )
        return list(self.db.execute(stmt).scalars())

    def delete(self, row: ReportFile) -> None:
        self.db.delete(row)
        self.db.commit()

    def list_for_uploaders(self, meeting_id: str, uploaders: tuple[str, ...]) -> list[ReportFile]:
        stmt = (
            select(ReportFile)
            .options(defer(ReportFile.data))
            .where(ReportFile.meeting_id == meeting_id, ReportFile.uploaded_by.in_(uploaders))
            .order_by(ReportFile.id)
        )
        return list(self.db.execute(stmt).scalars())

    def delete_for_meeting(self, meeting_id: str, exclude_uploader: str | None = None) -> None:
        stmt = delete(ReportFile).where(ReportFile.meeting_id == meeting_id)
        if exclude_uploader:
            stmt = stmt.where(ReportFile.uploaded_by != exclude_uploader)
        self.db.execute(stmt)
        self.db.commit()
