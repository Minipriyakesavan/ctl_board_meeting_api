"""Ingestion idempotency (W2-06: running twice creates no duplicates) and that extracted text
becomes searchable (W2-05). Needs a real Postgres — run via `make test` (inside the api
container, where DATABASE_URL resolves). Builds its own tiny fixture file rather than
committing a binary to the repo, and cleans up the rows it creates.
"""

from pathlib import Path

import pymupdf as fitz
import pytest

from app.database import get_sessionmaker
from app.jobs import ingest_documents
from app.repositories.document_repository import DocumentRepository


@pytest.fixture
def fixture_pdf(tmp_path: Path) -> Path:
    meeting_dir = tmp_path / "Test Board Meeting"
    meeting_dir.mkdir()
    pdf_path = meeting_dir / "Test minutes.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "The board approved the unique phrase xyzzyplanet42.")
    doc.save(pdf_path)
    doc.close()
    return pdf_path


def test_ingest_then_search_finds_the_text(fixture_pdf: Path, tmp_path: Path) -> None:
    db = get_sessionmaker()()
    repo = DocumentRepository(db)
    try:
        counts = ingest_documents.run(root=tmp_path)
        assert counts["indexed"] == 1
        assert counts["failed"] == 0

        hits = repo.search("xyzzyplanet42")
        assert len(hits) == 1
        assert hits[0].filename == "Test minutes.pdf"
        assert hits[0].meeting == "Test Board Meeting"

        # Running again on the same unchanged file must not re-index it (idempotent by hash).
        counts_again = ingest_documents.run(root=tmp_path)
        assert counts_again["indexed"] == 0
        assert counts_again["unchanged"] == 1
    finally:
        doc = repo.get_by_relative_path(str(fixture_pdf.relative_to(tmp_path)))
        if doc:
            db.delete(doc)
            db.commit()
        db.close()


def _make_pdf(path: Path, text: str) -> None:
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_editing_a_file_in_place_reindexes_instead_of_crashing(tmp_path: Path) -> None:
    """A real bug: keying ingest on sha256 made an edited file collide with its own old row
    (unique(relative_path) violation) and abort the whole run.
    """
    meeting_dir = tmp_path / "Meeting A"
    meeting_dir.mkdir()
    path = meeting_dir / "Report.pdf"
    db = get_sessionmaker()()
    repo = DocumentRepository(db)
    try:
        _make_pdf(path, "original content alpha111")
        counts = ingest_documents.run(root=tmp_path)
        assert counts["indexed"] == 1

        _make_pdf(path, "edited content beta222")
        counts2 = ingest_documents.run(root=tmp_path)
        assert counts2["indexed"] == 1
        assert counts2["failed"] == 0

        assert repo.search("alpha111") == []
        assert len(repo.search("beta222")) == 1
    finally:
        doc = repo.get_by_relative_path(str(path.relative_to(tmp_path)))
        if doc:
            db.delete(doc)
            db.commit()
        db.close()


def test_same_content_in_two_meetings_indexes_both(tmp_path: Path) -> None:
    """A real bug: keying ingest on sha256 recorded an identical file once and silently
    dropped the second meeting's copy, so its citations pointed at the wrong meeting.
    """
    (tmp_path / "Meeting A").mkdir()
    (tmp_path / "Meeting B").mkdir()
    path_a = tmp_path / "Meeting A" / "Shared Report.pdf"
    path_b = tmp_path / "Meeting B" / "Shared Report.pdf"
    db = get_sessionmaker()()
    repo = DocumentRepository(db)
    try:
        _make_pdf(path_a, "identical content gamma333")
        _make_pdf(path_b, "identical content gamma333")
        counts = ingest_documents.run(root=tmp_path)
        assert counts["indexed"] == 2

        hits = repo.search("gamma333")
        meetings = {h.meeting for h in hits}
        assert meetings == {"Meeting A", "Meeting B"}
    finally:
        for path in (path_a, path_b):
            doc = repo.get_by_relative_path(str(path.relative_to(tmp_path)))
            if doc:
                db.delete(doc)
                db.commit()
        db.close()
