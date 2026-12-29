"""All database access for document highlights, notes and comments."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.document_note import DocumentNote


class DocumentNoteRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def visible_to(self, person_id: str, document_key: str | None = None) -> list[DocumentNote]:
        """Everything the person wrote, plus comments shared with everyone; oldest first."""
        q = select(DocumentNote).where(
            or_(DocumentNote.author == person_id, DocumentNote.visibility == "all")
        )
        if document_key is not None:
            q = q.where(DocumentNote.document_key == document_key)
        return list(self.db.execute(q.order_by(DocumentNote.created_at, DocumentNote.id)).scalars())

    def count_for(self, person_id: str) -> int:
        return len(self.visible_to(person_id))

    def own_highlight(
        self,
        person_id: str,
        document_key: str,
        paragraph: int | None,
        start: int | None,
        end: int | None,
        page: int | None = None,
    ) -> DocumentNote | None:
        """The person's highlight on exactly these words (or this whole block), in the Text view
        (paragraph) or on the original pages (page)."""
        q = select(DocumentNote).where(
            DocumentNote.author == person_id,
            DocumentNote.document_key == document_key,
            DocumentNote.paragraph.is_(None) if paragraph is None else DocumentNote.paragraph == paragraph,
            DocumentNote.page.is_(None) if page is None else DocumentNote.page == page,
            DocumentNote.kind == "highlight",
            DocumentNote.start_offset.is_(None) if start is None else DocumentNote.start_offset == start,
            DocumentNote.end_offset.is_(None) if end is None else DocumentNote.end_offset == end,
        )
        return self.db.execute(q).scalars().first()

    def set_text(self, note: DocumentNote, text: str) -> None:
        note.text = text
        self.db.commit()
        self.db.refresh(note)

    def get(self, note_id: int) -> DocumentNote | None:
        return self.db.get(DocumentNote, note_id)

    def add(self, note: DocumentNote) -> DocumentNote:
        self.db.add(note)
        self.db.commit()
        self.db.refresh(note)
        return note

    def delete(self, note: DocumentNote) -> None:
        self.db.delete(note)
        self.db.commit()
