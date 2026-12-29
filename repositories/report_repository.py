"""All database access for executive reports lives here (CLAUDE.md: never write SQL outside
repositories/)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.report import ReportPack, ReportRecipient, ReportRequest


class ReportRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_requests(self, meeting_id: str) -> list[ReportRequest]:
        stmt = select(ReportRequest).where(ReportRequest.meeting_id == meeting_id).order_by(ReportRequest.id)
        return list(self.db.execute(stmt).scalars())

    def get_request(self, meeting_id: str, executive: str) -> ReportRequest | None:
        stmt = select(ReportRequest).where(
            ReportRequest.meeting_id == meeting_id, ReportRequest.executive == executive
        )
        return self.db.execute(stmt).scalars().first()

    def save_request(
        self,
        row: ReportRequest,
        status: str,
        summary: str | None = None,
        document_ids: list[int] | None = None,
        return_reason: str | None = None,
        file_ids: list[int] | None = None,
        submitted: bool = False,
    ) -> None:
        row.status = status
        if document_ids is not None:
            row.document_ids = document_ids
            row.summary = summary
            row.file_ids = file_ids or None
        row.return_reason = return_reason
        if submitted:
            row.submitted_at = datetime.now(timezone.utc)  # noqa: UP017 — server Python version unconfirmed
        self.db.commit()

    def get_pack(self, meeting_id: str) -> ReportPack | None:
        return self.db.get(ReportPack, meeting_id)

    def send_pack(
        self,
        meeting_id: str,
        cover_document_id: int | None,
        cover_file_id: int | None,
        note: str | None,
        sent_by: str,
    ) -> ReportPack:
        pack = ReportPack(
            meeting_id=meeting_id,
            cover_document_id=cover_document_id,
            cover_file_id=cover_file_id,
            note=note,
            sent_by=sent_by,
        )
        self.db.add(pack)
        self.db.commit()
        self.db.refresh(pack)
        return pack

    def create_requests(self, meeting_id: str, executives: tuple[str, ...]) -> None:
        """Create a "requested" row for each executive when a new meeting is created."""
        for executive in executives:
            self.db.add(
                ReportRequest(meeting_id=meeting_id, executive=executive, status="requested", document_ids=[])
            )
        self.db.commit()

    # --- documents (the library) ----------------------------------------------------------------

    def documents(self, ids: list[int]) -> dict[int, Document]:
        if not ids:
            return {}
        stmt = select(Document).where(Document.id.in_(ids))
        return {d.id: d for d in self.db.execute(stmt).scalars()}

    def find_document(self, meeting_folder: str, filename: str) -> Document | None:
        stmt = select(Document).where(Document.meeting == meeting_folder, Document.filename == filename)
        return self.db.execute(stmt).scalars().first()

    # --- who a report went to (chosen by the sender) -----------------------------------------
    def set_recipients(
        self, meeting_id: str, kind: str, sender: str, recipients: list[str], file_id: int | None
    ) -> None:
        """Replace the people this sender's report for the meeting goes to."""
        self.clear_recipients(meeting_id, kind, sender)
        self.db.add_all(
            ReportRecipient(meeting_id=meeting_id, kind=kind, sender=sender, recipient=r, file_id=file_id)
            for r in recipients
        )
        self.db.commit()

    def clear_recipients(self, meeting_id: str, kind: str, sender: str) -> None:
        self.db.execute(
            delete(ReportRecipient).where(
                ReportRecipient.meeting_id == meeting_id,
                ReportRecipient.kind == kind,
                ReportRecipient.sender == sender,
            )
        )
        self.db.commit()

    def recipients(self, meeting_id: str, kind: str, sender: str) -> list[str]:
        stmt = (
            select(ReportRecipient.recipient)
            .where(
                ReportRecipient.meeting_id == meeting_id,
                ReportRecipient.kind == kind,
                ReportRecipient.sender == sender,
            )
            .order_by(ReportRecipient.id)
        )
        return list(self.db.execute(stmt).scalars())

    def received_by(self, recipient: str) -> list[ReportRecipient]:
        """Every report sent to this person from a meeting page, newest first."""
        stmt = (
            select(ReportRecipient)
            .where(ReportRecipient.recipient == recipient)
            .order_by(ReportRecipient.sent_at.desc(), ReportRecipient.id.desc())
        )
        return list(self.db.execute(stmt).scalars())

    def unread_for(self, recipient: str) -> list[ReportRecipient]:
        stmt = (
            select(ReportRecipient)
            .where(ReportRecipient.recipient == recipient, ReportRecipient.read_at.is_(None))
            .order_by(ReportRecipient.sent_at)
        )
        return list(self.db.execute(stmt).scalars())

    def mark_read(self, recipient: str, file_id: int) -> list[ReportRecipient]:
        """The recipient opened the file their notice points to: the notice goes. Returns the
        rows it closed (none if it was not sent to them, or already opened)."""
        rows = [r for r in self.unread_for(recipient) if r.file_id == file_id]
        if rows:
            self.db.execute(
                update(ReportRecipient)
                .where(ReportRecipient.id.in_([r.id for r in rows]))
                .values(read_at=datetime.now(timezone.utc))  # noqa: UP017 — Python 3.10
            )
            self.db.commit()
        return rows
