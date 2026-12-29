"""All database access for documents/chunks lives here (CLAUDE.md: never write SQL outside
repositories/, never build SQL from strings).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk

# Letters and digits only: "CEO_COO" and "250204.pptx" split into plain words, and nothing but
# [a-z0-9] ever reaches to_tsquery, so its syntax can't be broken by user input.
_WORD_RE = re.compile(r"[a-z0-9]+")
# Words people type around a file name or question that say nothing about the content.
_NOISE = {
    "find", "search", "show", "give", "tell", "open", "please", "file", "files", "document",
    "documents", "doc", "docx", "pdf", "pptx", "ppt", "xlsx", "xls", "named", "called",
}  # fmt: skip
NAME_WEIGHT = 2.0  # a file-name match counts double: users search by a part of the name
PER_DOCUMENT = 3  # pages from one file in a result list


@dataclass
class ChunkHit:
    document_id: int
    filename: str
    relative_path: str
    meeting: str
    page_number: int | None
    content: str
    rank: float


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_relative_path(self, relative_path: str) -> Document | None:
        return self.db.execute(
            select(Document).where(Document.relative_path == relative_path)
        ).scalar_one_or_none()

    def upsert_pending(self, relative_path: str, filename: str, meeting: str, sha256: str) -> Document:
        """Keyed on relative_path (see Document's docstring on why, not sha256). Updates the
        hash in place so a changed file at the same path gets re-extracted on the next pass.
        """
        existing = self.get_by_relative_path(relative_path)
        if existing:
            existing.sha256 = sha256
            self.db.commit()
            return existing
        doc = Document(relative_path=relative_path, filename=filename, meeting=meeting, sha256=sha256)
        self.db.add(doc)
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def replace_chunks(self, document: Document, pages: list[tuple[int | None, str]]) -> None:
        self.db.query(DocumentChunk).filter(DocumentChunk.document_id == document.id).delete()
        for page_number, content in pages:
            self.db.add(
                DocumentChunk(
                    document_id=document.id,
                    page_number=page_number,
                    content=content,
                    content_tsv=func.to_tsvector("english", content),
                )
            )
        document.status = "indexed"
        document.error = None
        self.db.commit()

    def mark_failed(self, document: Document, error: str) -> None:
        document.status = "failed"
        document.error = error
        self.db.commit()

    def search(self, query_text: str, limit: int = 10, meetings: list[str] | None = None) -> list[ChunkHit]:
        """Full-text search via Postgres tsvector/GIN (the project's settled search approach —
        docs/decisions/, not a vector database). All ingested documents are historical board
        papers already approved/published, so there is no draft-agenda visibility filter to
        apply yet (docs/spec/02-meetings-documents.md) — hook it in here once real documents
        link to real (non-demo) agenda items.

        OR, not AND: websearch_to_tsquery requires every word on the same page, so a real
        question ("What did the board decide about the holiday bonus in November?") usually
        matches nothing. Words are sanitized to plain lexemes and passed as one bound parameter
        — never built into the SQL text — so this stays injection-safe.

        Users rarely know a file's exact name, so the file name and meeting folder are searched
        too ("CGO report February 2025", "250204"), and longer words match as prefixes
        ("consolid" finds "consolidated"). At most PER_DOCUMENT pages come from one file, so one
        long PDF can't push every other file out of the results. meetings: only these folders.
        """
        words = [w for w in _WORD_RE.findall(query_text.lower()) if w not in _NOISE]
        if not words:
            return []
        terms = [f"{w}:*" if len(w) >= 4 and not w.isdigit() else w for w in words]
        tsquery = func.to_tsquery("english", " | ".join(terms))
        # ponytail: name vector is computed per query (no index); fine for a few thousand pages.
        name_tsv = func.to_tsvector(
            "english",
            func.regexp_replace(Document.filename + " " + Document.meeting, "[^A-Za-z0-9]+", " ", "g"),
        )
        rank = (
            func.ts_rank(DocumentChunk.content_tsv, tsquery) + NAME_WEIGHT * func.ts_rank(name_tsv, tsquery)
        ).label("rank")
        stmt = (
            select(DocumentChunk, Document, rank)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.status == "indexed",
                or_(DocumentChunk.content_tsv.op("@@")(tsquery), name_tsv.op("@@")(tsquery)),
            )
            .order_by(rank.desc(), DocumentChunk.page_number.asc().nulls_first())
            .limit(limit * 10)
        )
        if meetings is not None:
            stmt = stmt.where(Document.meeting.in_(meetings))
        hits: list[ChunkHit] = []
        per_doc: dict[int, int] = {}
        for chunk, doc, rank_value in self.db.execute(stmt).all():
            if per_doc.get(doc.id, 0) >= PER_DOCUMENT:
                continue
            per_doc[doc.id] = per_doc.get(doc.id, 0) + 1
            hits.append(
                ChunkHit(
                    document_id=doc.id,
                    filename=doc.filename,
                    relative_path=doc.relative_path,
                    meeting=doc.meeting,
                    page_number=chunk.page_number,
                    content=chunk.content,
                    rank=float(rank_value),
                )
            )
            if len(hits) == limit:
                break
        return hits

    def meeting_names(self) -> list[str]:
        """Every meeting folder that has a readable file."""
        stmt = select(Document.meeting).where(Document.status == "indexed").distinct()
        return [m for m in self.db.execute(stmt).scalars() if m]

    def list_documents(self) -> list[Document]:
        return list(self.db.execute(select(Document).where(Document.status == "indexed")).scalars())

    def list_for_library(self) -> list[Document]:
        """Every file in CTL-Docs, including those whose text could not be read: they are still
        board papers, and can be opened as the original."""
        stmt = select(Document).where(Document.status.in_(("indexed", "failed")))
        return list(self.db.execute(stmt.order_by(Document.id)).scalars())

    def folder_names(self) -> set[str]:
        return set(self.db.execute(select(Document.meeting).distinct()).scalars())

    def in_folder(self, meeting_folder: str) -> list[Document]:
        stmt = select(Document).where(Document.meeting == meeting_folder, Document.status == "indexed")
        return list(self.db.execute(stmt.order_by(Document.id)).scalars())

    def get(self, document_id: int) -> Document | None:
        return self.db.get(Document, document_id)

    def get_chunks_in_order(self, document_id: int) -> list[DocumentChunk]:
        stmt = (
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.page_number.asc().nulls_first(), DocumentChunk.id.asc())
        )
        return list(self.db.execute(stmt).scalars())
