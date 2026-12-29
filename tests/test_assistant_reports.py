"""Reports written in Ask the assistant: upload files, the assistant drafts from them, the writer
edits and saves, then sends to one or more board members. Needs real Postgres at head.

Who may do what: anyone signed in writes; only the writer changes a draft; the recipient reads it
once sent; everyone else gets 404. Flag off 404, signed out 401."""

import io
from datetime import date
from types import SimpleNamespace

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError

from app.ai.llm_client import FakeLLMClient, LLMError
from app.clock import today
from app.database import get_sessionmaker
from app.main import app
from app.models.assistant_report import AssistantReport
from app.repositories.assistant_report_repository import AssistantReportRepository
from app.repositories.document_repository import ChunkHit
from app.routers.demo import PERSONAS
from app.services import assistant_reports, attention, mailer, renditions, report_export

client = TestClient(app)
WRITER, TO = "ellis", "cfo"
PDF = b"%PDF-1.4\n% test\n"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    # Sending makes a PDF with LibreOffice and emails it: neither runs here unless a test asks.
    monkeypatch.setattr(report_export, "pdf_bytes", lambda word: PDF)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    yield
    db = get_sessionmaker()()
    db.execute(delete(AssistantReport).where(AssistantReport.title.like("TEST %")))
    db.commit()
    db.close()


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLMClient("# CFO update\n\n## Cash\n\n- Cash rose to $4.1M.")
    monkeypatch.setattr("app.routers.assistant_reports.get_llm_client", lambda **_: fake)
    return fake


def word(text: str) -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def new(title: str = "TEST Q4 update", who: str = WRITER) -> dict:
    r = as_(who).post("/assistant/reports", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()


def upload(rid: int, name: str, data: bytes, who: str = WRITER):
    return as_(who).post(f"/assistant/reports/{rid}/files", files={"file": (name, data)})


def send(rid: int, who: str = WRITER, **over):
    body = {"title": "TEST Q4 update", "body": "Cash rose.", "recipient": TO, "confirmed": True, **over}
    return as_(who).post(f"/assistant/reports/{rid}/submit", json=body)


# --- write: files, the assistant's draft, edit and save ------------------------------------------
def test_files_become_the_assistants_context_and_the_draft_is_saved(llm) -> None:
    r = new()
    assert (r["status"], r["status_label"], r["can_edit"]) == ("draft", "Draft — not sent", True)
    r = upload(r["id"], "Cash report.docx", word("Cash rose to $4.1M in Q4.")).json()
    r = upload(r["id"], "Scan.pdf", PDF).json()  # no text in it
    assert [f["name"] for f in r["files"]] == ["Cash report.docx", "Scan.pdf"]

    out = as_(WRITER).post(f"/assistant/reports/{r['id']}/draft", json={"instructions": "Focus on cash."})
    assert out.status_code == 200, out.text
    out = out.json()
    assert out["body"].startswith("# CFO update")
    prompt = llm.calls[0][1]["content"]
    assert "Cash rose to $4.1M in Q4." in prompt and "Focus on cash." in prompt
    assert any("Scan.pdf" in n and "could not be read" in n for n in out["notes"])
    # The writer edits and saves; it is still only theirs.
    saved = (
        as_(WRITER)
        .post(
            f"/assistant/reports/{r['id']}",
            json={"title": "TEST Q4 update", "body": "Edited by me.", "recipient": TO},
        )
        .json()
    )
    assert (saved["body"], saved["recipient"], saved["status"]) == ("Edited by me.", TO, "draft")
    assert as_(TO).get(f"/assistant/reports/{r['id']}").status_code == 404  # not sent yet


def test_when_the_assistant_is_down_the_draft_and_files_stay(monkeypatch) -> None:
    def down(**_):
        class Broken:
            def complete(self, *_a, **_k):
                raise LLMError("down")

        return Broken()

    monkeypatch.setattr("app.routers.assistant_reports.get_llm_client", down)
    r = new()
    upload(r["id"], "Cash.docx", word("Cash."))
    as_(WRITER).post(f"/assistant/reports/{r['id']}", json={"title": "TEST Q4 update", "body": "Mine."})
    out = as_(WRITER).post(f"/assistant/reports/{r['id']}/draft", json={"instructions": "x"})
    assert out.status_code == 503 and "saved" in out.json()["detail"]
    after = as_(WRITER).get(f"/assistant/reports/{r['id']}").json()
    assert after["body"] == "Mine." and len(after["files"]) == 1


def test_nothing_to_draft_from_and_bad_files_are_refused(llm) -> None:
    r = new()
    assert as_(WRITER).post(f"/assistant/reports/{r['id']}/draft", json={}).status_code == 400
    assert upload(r["id"], "notes.txt", b"hello").status_code == 400
    assert upload(r["id"], "fake.pdf", b"not a pdf").status_code == 400
    assert as_(WRITER).post("/assistant/reports", json={"title": "  "}).status_code == 400


# --- send, status, read ---------------------------------------------------------------------------
def test_send_shows_the_recipient_and_status_and_the_recipient_reads_it(llm) -> None:
    r = new()
    upload(r["id"], "Cash.docx", word("Cash."))
    assert send(r["id"], confirmed=False).status_code == 400  # the confirmation tick is required
    assert send(r["id"], recipient=None).status_code == 400
    assert send(r["id"], recipient=WRITER).status_code == 400  # not to yourself
    assert send(r["id"], recipient="nobody").status_code == 400  # not a board member
    assert send(r["id"], body="   ").status_code == 400

    out = send(r["id"])
    assert out.status_code == 200, out.text
    out = out.json()
    assert (out["status"], out["recipient"], out["can_edit"]) == ("submitted", TO, False)
    assert out["status_label"] == "Sent — not yet read" and out["submitted"]
    assert "CFO" in out["recipient_name"] or out["recipient_name"]
    mine = as_(WRITER).get("/assistant/reports").json()["mine"]
    assert next(m for m in mine if m["id"] == r["id"])["status"] == "submitted"

    # The recipient: on Home, in "Sent to you", opens it, and the writer sees "Read".
    db = get_sessionmaker()()
    try:
        cards = attention.collect(db, TO)
    finally:
        db.close()
    assert any(c["link"] == f"/chat?report={r['id']}" for c in cards)
    assert r["id"] in [x["id"] for x in as_(TO).get("/assistant/reports").json()["to_me"]]
    seen = as_(TO).get(f"/assistant/reports/{r['id']}").json()
    assert seen["body"] == "Cash rose." and seen["files"][0]["name"] == "Cash.docx"
    assert as_(TO).get(f"/assistant/reports/{r['id']}/files/{seen['files'][0]['id']}").status_code == 200
    assert as_(TO).post(f"/assistant/reports/{r['id']}/read").json()["status"] == "read"
    assert as_(WRITER).get(f"/assistant/reports/{r['id']}").json()["status_label"] == "Read"
    db = get_sessionmaker()()
    try:
        assert not any(c["link"] == f"/chat?report={r['id']}" for c in attention.collect(db, TO))
    finally:
        db.close()
    # Sent means fixed.
    assert send(r["id"]).status_code == 409
    assert upload(r["id"], "More.docx", word("x")).status_code == 409
    assert as_(TO).post(f"/assistant/reports/{r['id']}", json={"title": "TEST x"}).status_code == 403


def test_a_failed_send_keeps_the_draft_and_its_latest_words_for_a_retry(monkeypatch) -> None:
    r = new()

    def broken(*_a, **_k):
        raise SQLAlchemyError("database busy")

    monkeypatch.setattr(AssistantReportRepository, "submit", broken)
    out = send(r["id"], body="Final words.")
    assert out.status_code == 503 and "draft is saved" in out.json()["detail"]
    after = as_(WRITER).get(f"/assistant/reports/{r['id']}").json()
    assert (after["status"], after["body"], after["recipient"]) == ("draft", "Final words.", TO)
    monkeypatch.undo()
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    assert send(r["id"], body="Final words.").json()["status"] == "submitted"


def test_recipients_are_every_board_member_but_never_the_writer(monkeypatch) -> None:
    ids = [x["id"] for x in as_("cfo").get("/assistant/reports").json()["recipients"]]
    assert set(ids) == {p for p, v in PERSONAS.items() if p != "cfo" and v.get("active", True)}
    # Someone who can no longer sign in is not offered, and cannot be chosen.
    people = {k: dict(v) for k, v in PERSONAS.items()}
    people["coo"]["active"] = False
    monkeypatch.setattr(assistant_reports, "PERSONAS", people)
    assert "coo" not in [x["id"] for x in as_("cfo").get("/assistant/reports").json()["recipients"]]
    assert send(new()["id"], recipient="coo").status_code == 400


# --- who may see and change it --------------------------------------------------------------------
@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in (WRITER, TO)])
def test_no_one_else_sees_or_changes_a_report(persona: str) -> None:
    r = new()
    f = upload(r["id"], "Cash.docx", word("Cash.")).json()["files"][0]
    send(r["id"])
    rid = r["id"]
    assert as_(persona).get(f"/assistant/reports/{rid}").status_code == 404
    assert as_(persona).get(f"/assistant/reports/{rid}/files/{f['id']}").status_code == 404
    assert as_(persona).post(f"/assistant/reports/{rid}/read").status_code == 404
    assert as_(persona).post(f"/assistant/reports/{rid}/delete").status_code == 404
    assert rid not in [x["id"] for x in as_(persona).get("/assistant/reports").json()["to_me"]]


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p != WRITER])
def test_only_the_writer_sees_or_changes_a_draft(persona: str) -> None:
    rid = new()["id"]
    assert as_(persona).post(f"/assistant/reports/{rid}", json={"title": "TEST x"}).status_code == 404
    assert upload(rid, "x.docx", word("x"), who=persona).status_code == 404
    assert as_(persona).post(f"/assistant/reports/{rid}/draft", json={"instructions": "x"}).status_code == 404


def test_a_draft_can_be_deleted_by_its_writer() -> None:
    rid = new()["id"]
    assert as_(WRITER).post(f"/assistant/reports/{rid}/delete").status_code == 200
    assert as_(WRITER).get(f"/assistant/reports/{rid}").status_code == 404


def test_signed_out_and_flag_off(monkeypatch) -> None:
    rid = new()["id"]
    client.cookies.clear()
    assert client.get("/assistant/reports").status_code == 401
    assert client.post("/assistant/reports", json={"title": "TEST x"}).status_code == 401
    assert client.post(f"/assistant/reports/{rid}/submit", json={"title": "TEST x"}).status_code == 401
    assert client.get(f"/assistant/reports/{rid}/export").status_code == 401
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_(WRITER).get("/assistant/reports").status_code == 404
    assert as_(WRITER).get(f"/assistant/reports/{rid}/export").status_code == 404
    assert as_(WRITER).get(f"/assistant/reports/{rid}").status_code == 404
    assert as_(WRITER).post("/assistant/reports", json={"title": "TEST x"}).status_code == 404
    db = get_sessionmaker()()
    try:
        assert attention.collect(db, TO) == []
    finally:
        db.close()


# --- a report asked for in the chat: the board documents, Word and PDF, the email -------------
def test_a_report_asked_for_in_the_chat_reads_the_board_documents(monkeypatch) -> None:
    llm = FakeLLMClient("# TEST Holiday bonus 2025\n\n- Paid in December.")
    monkeypatch.setattr("app.routers.assistant_reports.get_llm_client", lambda **_: llm)
    asked: list[str] = []

    def search(self, text: str, limit: int = 10) -> list[ChunkHit]:
        asked.append(text)
        return [ChunkHit(5, "CFO report.pdf", "x/CFO report.pdf", "July 2025", 2, "Revenue was $12.4M.", 1.0)]

    monkeypatch.setattr("app.services.assistant_reports.DocumentRepository.search", search)
    rid = new()["id"]
    ask = "Write the Q4 report from last year's papers and add: hiring is on track"
    out = as_(WRITER).post(
        f"/assistant/reports/{rid}/draft", json={"instructions": ask, "use_documents": True}
    )
    assert out.status_code == 200, out.text
    prompt = llm.calls[-1][1]["content"]
    assert "Board document: CFO report.pdf (July 2025, page 2)" in prompt and "Revenue was $12.4M." in prompt
    assert "hiring is on track" in prompt
    assert str(today().year - 1) in asked[0]  # "last year" searched as the year itself
    assert "Used from the board documents: CFO report.pdf (July 2025)." in out.json()["notes"]
    # The request's own words are not searched for; the draft's heading becomes the title.
    assert "report" not in asked[0].lower() and "write" not in asked[0].lower() and "hiring" in asked[0]
    assert out.json()["title"] == "TEST Holiday bonus 2025"
    # The "Write a report" tab, without asking for documents, does not search them.
    as_(WRITER).post(f"/assistant/reports/{rid}/draft", json={"instructions": "Cover cash"})
    assert len(asked) == 1


class _People:
    """The report router's user lookup: everyone has an address here."""

    def __init__(self, db) -> None:
        pass

    def get(self, uid: str) -> SimpleNamespace:
        return SimpleNamespace(id=uid, email=f"{uid}@test.local")


@pytest.fixture
def mailbox(monkeypatch):
    """Email set up, the recipient with an address; returns what was sent."""
    sent: list[tuple] = []

    def capture(to, subject, body, calendar=None, attachments=()):
        sent.append((to, subject, body, attachments))

    monkeypatch.setenv("SMTP_HOST", "mail.test")
    monkeypatch.setenv("SMTP_FROM", "board@test.local")
    monkeypatch.setattr(mailer, "send", capture)
    monkeypatch.setattr("app.routers.assistant_reports.UserRepository", _People)
    return sent


def test_sending_emails_the_recipient_the_word_file(llm, mailbox) -> None:
    rid = new()["id"]
    assert send(rid, confirmed=False).status_code == 400
    assert mailbox == []  # nothing goes out without the confirmation tick
    out = send(rid, body="# Q4\n\n## Cash\n\n- Cash rose to **$4.1M**.")
    assert out.status_code == 200, out.text
    assert "It was emailed to" in out.json()["email"] and "Word file" in out.json()["email"]
    ((to, subject, body, files),) = mailbox
    assert to == f"{TO}@test.local" and "TEST Q4 update" in subject and f"/chat?report={rid}" in body
    assert [f[0] for f in files] == ["TEST Q4 update.docx"]
    assert files[0][2][:2] == b"PK"
    assert "Cash rose to" not in body  # the email is a short note; the report is in the file


def test_the_email_never_undoes_the_send(llm, mailbox, monkeypatch) -> None:
    def broken(*a, **k):
        raise mailer.MailError("down")

    monkeypatch.setattr(mailer, "send", broken)
    out = send(new()["id"]).json()
    assert out["status"] == "submitted" and "could not be sent" in out["email"]
    monkeypatch.delenv("SMTP_HOST")
    out = send(new("TEST second")["id"], title="TEST second").json()
    assert out["status"] == "submitted" and "email is not set up" in out["email"]


def test_consolidated_report_renames_title_with_its_date(llm, mailbox) -> None:
    rid = new("TEST draft for consolidate", who="coo")["id"]  # only the COO consolidates
    try:
        # No meeting and no date: the writer is asked for the date; nothing is sent.
        out = send(rid, "coo", title="TEST draft for consolidate", kind="consolidated")
        assert out.status_code == 400 and "date" in out.json()["detail"] and mailbox == []
        out = send(
            rid, "coo", title="TEST draft for consolidate", kind="consolidated", report_date="2027-02-16"
        )
        assert out.status_code == 200, out.text
        data = out.json()
        assert data["title"] == "Consolidated Report 16 Feb 2027" and data["kind"] == "consolidated"
        assert "Consolidated Report 16 Feb 2027" in mailbox[0][1]  # the email subject too
    finally:
        db = get_sessionmaker()()
        db.execute(delete(AssistantReport).where(AssistantReport.id == rid))
        db.commit()
        db.close()


def test_consolidated_title_takes_the_meetings_date(monkeypatch) -> None:
    meeting = SimpleNamespace(meeting_date=date(2027, 2, 9))
    monkeypatch.setattr(assistant_reports.MeetingRepository, "get", lambda self, mid: meeting)
    t = assistant_reports.sent_title
    assert t(None, "consolidated", "Q4", "m1") == "Consolidated Report 9 Feb 2027"  # type: ignore[arg-type]
    chosen = t(None, "consolidated", "Q4", "m1", date(2027, 2, 16))  # type: ignore[arg-type]
    assert chosen == "Consolidated Report 16 Feb 2027"  # the writer's date wins
    assert t(None, "general", "Q4", "m1") == "Q4"  # type: ignore[arg-type]
    assert t(None, None, "Q4", "m1") == "Q4"  # type: ignore[arg-type]


def test_general_report_keeps_title(llm) -> None:
    rid = new()["id"]
    out = as_(WRITER).post(
        f"/assistant/reports/{rid}/submit",
        json={
            "title": "TEST Q4 update",
            "body": "Cash rose.",
            "recipient": TO,
            "confirmed": True,
            "kind": "general",
        },
    )
    assert out.status_code == 200, out.text
    data = out.json()
    assert data["title"] == "TEST Q4 update"
    assert data["kind"] == "general"


def test_invalid_kind_returns_422() -> None:
    rid = new()["id"]
    out = as_(WRITER).post(
        f"/assistant/reports/{rid}/submit",
        json={
            "title": "TEST Q4 update",
            "body": "Cash.",
            "recipient": TO,
            "confirmed": True,
            "kind": "nonsense",
        },
    )
    assert out.status_code == 422


def test_summary_includes_kind(llm) -> None:
    rid = new()["id"]
    send(rid, body="Cash.")
    r = as_(WRITER).get(f"/assistant/reports/{rid}").json()
    assert "kind" in r


@pytest.mark.parametrize("other", ["greene", "sec", "chair"])
def test_word_and_pdf_only_for_the_writer_and_then_the_recipient(other) -> None:
    rid = new()["id"]
    url = f"/assistant/reports/{rid}/export"
    assert as_(WRITER).get(url).status_code == 400  # nothing written yet
    as_(WRITER).post(
        f"/assistant/reports/{rid}", json={"title": "TEST Q4 update", "body": "# Q4\n\nCash rose."}
    )
    word_file = as_(WRITER).get(url)
    assert word_file.status_code == 200 and word_file.content[:2] == b"PK"
    assert "TEST%20Q4%20update.docx" in word_file.headers["content-disposition"]
    assert as_(WRITER).get(url, params={"format": "pdf"}).content == PDF
    opened = as_(WRITER).get(url, params={"format": "pdf", "inline": "true"})  # the chat's "Open PDF"
    assert opened.headers["content-disposition"].startswith("inline;")
    assert word_file.headers["content-disposition"].startswith("attachment;")
    assert as_(WRITER).get(url, params={"format": "exe"}).status_code == 422
    assert as_(TO).get(url).status_code == 404  # the recipient: only once it is sent
    send(rid, body="# Q4\n\nCash rose.")
    assert as_(TO).get(url).status_code == 200
    assert as_(other).get(url).status_code == 404


def test_the_word_file_keeps_headings_lists_and_bold() -> None:
    body = "# Q4 update\n\n## Cash\n\n- Cash rose to **$4.1M** — up\n1. First"
    d = docx.Document(io.BytesIO(report_export.docx_bytes("Q4", body)))
    rows = [(p.style.name, p.text) for p in d.paragraphs]
    assert rows == [
        ("Title", "Q4 update"),
        ("Heading 1", "Cash"),
        ("List Bullet", "Cash rose to $4.1M — up"),
        ("List Number", "First"),
    ]
    assert [r.bold for r in d.paragraphs[2].runs] == [False, True, False]


@pytest.mark.skipif(renditions.soffice() is None, reason="LibreOffice is not installed here")
def test_the_pdf_prints_dashes_and_quotes() -> None:
    import pymupdf

    pdf = renditions.convert("r.docx", report_export.docx_bytes("Q4", "Cash — “steady” and ‘fine’."))
    assert "Cash — “steady” and ‘fine’." in pymupdf.open(stream=pdf).get_page_text(0)


def test_one_report_to_several_people_each_reads_it(llm) -> None:
    r = new()
    out = send(r["id"], recipient=None, recipients=[TO, "nair", TO])  # each once
    assert out.status_code == 200, out.text
    assert out.json()["recipients"] == [TO, "nair"]
    for who in (TO, "nair"):
        assert r["id"] in [x["id"] for x in as_(who).get("/assistant/reports").json()["to_me"]]
    assert as_("greene").get(f"/assistant/reports/{r['id']}").status_code == 404  # not sent to them
    assert as_("nair").post(f"/assistant/reports/{r['id']}/read").json()["status"] == "read"  # for nair
    mine = as_(WRITER).get(f"/assistant/reports/{r['id']}").json()
    assert (mine["status"], mine["status_label"]) == ("submitted", "Read by 1 of 2")
    theirs = next(x for x in as_(TO).get("/assistant/reports").json()["to_me"] if x["id"] == r["id"])
    assert theirs["status"] == "submitted"  # TO has not opened it yet
    as_(TO).post(f"/assistant/reports/{r['id']}/read")
    assert as_(WRITER).get(f"/assistant/reports/{r['id']}").json()["status_label"] == "Read"


def test_a_report_sent_to_me_is_in_my_bell_until_i_open_it(llm) -> None:
    r = new()
    assert send(r["id"]).status_code == 200
    link = f"/chat?report={r['id']}"
    assert any(n["link"] == link for n in as_(TO).get("/me/pending").json()["notices"])
    as_(TO).post(f"/assistant/reports/{r['id']}/read")
    assert not any(n["link"] == link for n in as_(TO).get("/me/pending").json()["notices"])
