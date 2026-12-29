"""Search finds a file by (part of) its name or meeting, matches word prefixes, and doesn't let
one long file take every place. Needs a real Postgres at head; cleans up its rows."""

import pytest

from app.database import get_sessionmaker
from app.repositories.document_repository import DocumentRepository

MEETING = "Search Test Meeting Zephyr 2031"


@pytest.fixture
def repo():
    db = get_sessionmaker()()
    r = DocumentRepository(db)
    named = r.upsert_pending(f"{MEETING}/QRX Report 771204.pptx", "QRX Report 771204.pptx", MEETING, "a" * 64)
    # Its pages never mention its own name — users only know the file name.
    r.replace_chunks(named, [(1, "Growth pipeline for the northern region."), (2, "Hiring plan.")])
    long_doc = r.upsert_pending(f"{MEETING}/Long.pdf", "Long.pdf", MEETING, "b" * 64)
    r.replace_chunks(long_doc, [(n, f"Quokkafinance statement page {n}.") for n in range(1, 7)])
    other = r.upsert_pending(f"{MEETING}/Other.pdf", "Other.pdf", MEETING, "c" * 64)
    r.replace_chunks(other, [(1, "A short quokkafinance note.")])
    yield r
    for d in (named, long_doc, other):
        db.delete(d)
    db.commit()
    db.close()


def test_a_file_is_found_by_part_of_its_name(repo) -> None:
    for question in ("Find this QRX Report 771204.pptx", "qrx report", "771204", "show the qrx file"):
        assert repo.search(question, limit=8)[0].filename == "QRX Report 771204.pptx", question


def test_the_meeting_name_counts_too(repo) -> None:
    assert {h.filename for h in repo.search("zephyr 2031", limit=8)} >= {"QRX Report 771204.pptx"}


def test_word_prefixes_match(repo) -> None:
    assert repo.search("quokkafin", limit=8)  # "quokkafinance"


def test_one_file_cannot_take_every_place(repo) -> None:
    hits = repo.search("quokkafinance", limit=8)
    assert sum(h.filename == "Long.pdf" for h in hits) == 3
    assert "Other.pdf" in {h.filename for h in hits}


def test_filler_words_alone_find_nothing(repo) -> None:
    assert repo.search("find the file pptx") == []
