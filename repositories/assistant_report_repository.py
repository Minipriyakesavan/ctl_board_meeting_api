"""All database access for reports written in Ask the assistant and their files."""

from __future__ import annotations

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, defer

from app.models.assistant_report import AssistantReport, AssistantReportFile, AssistantReportRecipient


class AssistantReportRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, report_id: int) -> AssistantReport | None:
        return self.db.get(AssistantReport, report_id)

    def mine(self, author: str) -> list[AssistantReport]:
        q = select(AssistantReport).where(AssistantReport.author == author)
        return list(self.db.execute(q.order_by(AssistantReport.updated_at.desc())).scalars())

    def sent_to(self, recipient: str) -> list[AssistantReport]:
        q = (
            select(AssistantReport)
            .join(AssistantReportRecipient, AssistantReportRecipient.report_id == AssistantReport.id)
            .where(
                AssistantReportRecipient.user_id == recipient,
                or_(AssistantReport.status == "submitted", AssistantReport.status == "read"),
            )
        )
        return list(self.db.execute(q.order_by(AssistantReport.submitted_at.desc())).scalars())

    def sent_for_meeting(
        self, meeting_id: str, kind: str | None = None, author: str | None = None
    ) -> list[AssistantReport]:
        """The reports sent for this meeting, oldest first (its Documents folder); kind and author
        narrow it (a consolidated report, or one person's)."""
        q = select(AssistantReport).where(
            AssistantReport.meeting_id == meeting_id,
            or_(AssistantReport.status == "submitted", AssistantReport.status == "read"),
        )
        if kind:
            q = q.where(AssistantReport.kind == kind)
        if author:
            q = q.where(AssistantReport.author == author)
        return list(self.db.execute(q.order_by(AssistantReport.submitted_at)).scalars())

    def unread_by(self, recipient: str) -> list[AssistantReport]:
        """Sent to this person and not yet opened by them."""
        q = (
            select(AssistantReport)
            .join(AssistantReportRecipient, AssistantReportRecipient.report_id == AssistantReport.id)
            .where(
                AssistantReportRecipient.user_id == recipient,
                AssistantReportRecipient.read_at.is_(None),
                AssistantReport.status != "draft",
            )
        )
        return list(self.db.execute(q.order_by(AssistantReport.submitted_at.desc())).scalars())

    def add(self, author: str, title: str, meeting_id: str | None) -> AssistantReport:
        row = AssistantReport(author=author, title=title, body="", meeting_id=meeting_id, status="draft")
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def recipients(self, report_id: int) -> list[AssistantReportRecipient]:
        q = select(AssistantReportRecipient).where(AssistantReportRecipient.report_id == report_id)
        return list(self.db.execute(q).scalars())

    def _set_recipients(self, row: AssistantReport, ids: list[str]) -> None:
        self.db.execute(delete(AssistantReportRecipient).where(AssistantReportRecipient.report_id == row.id))
        self.db.add_all(AssistantReportRecipient(report_id=row.id, user_id=i) for i in ids)
        row.recipient = ids[0] if ids else None  # the first, for code that reads one recipient

    def save(
        self, row: AssistantReport, title: str, body: str, meeting_id: str | None, recipients: list[str]
    ) -> None:
        row.title, row.body, row.meeting_id = title, body, meeting_id
        self._set_recipients(row, recipients)
        row.updated_at = func.now()
        self.db.commit()
        self.db.refresh(row)

    def set_body(self, row: AssistantReport, body: str) -> None:
        row.body, row.updated_at = body, func.now()
        self.db.commit()
        self.db.refresh(row)

    def submit(
        self,
        row: AssistantReport,
        title: str,
        body: str,
        meeting_id: str | None,
        recipients: list[str],
        kind: str | None = None,
    ) -> None:
        """The last edits and the sending in one commit: if it fails, nothing changes and the
        saved draft is still there to send again."""
        row.title, row.body, row.meeting_id = title, body, meeting_id
        row.kind = kind
        self._set_recipients(row, recipients)
        row.status, row.submitted_at, row.updated_at = "submitted", func.now(), func.now()
        self.db.commit()
        self.db.refresh(row)

    def mark_read(self, row: AssistantReport, user_id: str) -> bool:
        """This recipient opened it (only the first time counts). The report is "read" once every
        recipient has. True if this was their first opening."""
        mine = self.db.get(AssistantReportRecipient, (row.id, user_id))
        if mine is None or mine.read_at is not None:
            return False
        mine.read_at = func.now()
        self.db.flush()
        if all(r.read_at is not None for r in self.recipients(row.id)):
            row.status, row.read_at = "read", func.now()
        self.db.commit()
        self.db.refresh(row)
        return True

    def delete(self, row: AssistantReport) -> None:
        self.db.delete(row)
        self.db.commit()

    # --- files ---------------------------------------------------------------------------------
    def files(self, report_id: int) -> list[AssistantReportFile]:
        q = (
            select(AssistantReportFile)
            .options(defer(AssistantReportFile.data))
            .where(AssistantReportFile.report_id == report_id)
            .order_by(AssistantReportFile.id)
        )
        return list(self.db.execute(q).scalars())

    def files_with_data(self, report_id: int) -> list[AssistantReportFile]:
        q = select(AssistantReportFile).where(AssistantReportFile.report_id == report_id)
        return list(self.db.execute(q.order_by(AssistantReportFile.id)).scalars())

    def file(self, report_id: int, file_id: int) -> AssistantReportFile | None:
        f = self.db.get(AssistantReportFile, file_id)
        return f if f is not None and f.report_id == report_id else None

    def add_file(self, report_id: int, filename: str, content_type: str, data: bytes) -> AssistantReportFile:
        f = AssistantReportFile(
            report_id=report_id, filename=filename, content_type=content_type, size=len(data), data=data
        )
        self.db.add(f)
        self.db.commit()
        self.db.refresh(f)
        return f

    def delete_file(self, f: AssistantReportFile) -> None:
        self.db.delete(f)
        self.db.commit()
