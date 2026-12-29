"""Ask the assistant: memory, attached files and the follow-up chat. Needs real Postgres at head.

Each person sees and deletes only their own memory and files; the flag off is 404, signed out 401."""

import io

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.ai.llm_client import FakeLLMClient, LLMError
from app.database import get_sessionmaker
from app.main import app
from app.models.assistant_chat import AssistantChatFile, AssistantMemory
from app.models.audit import AuditLog
from app.services import assistant_chat, report_export

client = TestClient(app)
ME, OTHER = "ellis", "cfo"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setattr(report_export, "pdf_bytes", lambda word: b"%PDF-1.4\n")
    monkeypatch.setattr(
        "app.services.assistant_chat.DocumentRepository.search", lambda self, q, limit=8, **kw: []
    )
    yield
    db = get_sessionmaker()()
    for model in (AssistantMemory, AssistantChatFile):
        db.execute(delete(model).where(model.user_id.in_([ME, OTHER])))
    db.commit()
    db.close()


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLMClient("Cash rose to $4.1M, says **cash.docx**.")
    monkeypatch.setattr("app.routers.assistant.get_llm_client", lambda **_: fake)
    return fake


def word(text: str) -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def upload(*files: tuple[str, bytes], who: str = ME):
    return as_(who).post("/assistant/files", files=[("files", f) for f in files])


def ask(question: str, who: str = ME, **body):
    return as_(who).post("/assistant/chat", json={"question": question, **body})


# --- files ---------------------------------------------------------------------------------------
def test_several_files_are_read_and_given_to_the_assistant(llm) -> None:
    r = upload(("cash.docx", word("Cash rose to $4.1M.")), ("notes.txt", b"Hiring is paused."))
    assert r.status_code == 200, r.text
    assert [f["name"] for f in r.json()] == ["cash.docx", "notes.txt"]
    ids = [f["id"] for f in r.json()]

    r = ask("What happened to cash?", file_ids=ids)
    assert r.status_code == 200, r.text
    assert r.json()["answer"].startswith("Cash rose")
    prompt = llm.calls[0][-1]["content"]
    assert "Files the user attached" in prompt
    assert "Cash rose to $4.1M." in prompt and "Hiring is paused." in prompt
    assert [f["name"] for f in as_(ME).get("/assistant/files").json()] == ["cash.docx", "notes.txt"]


def test_a_file_that_cannot_be_read_stops_the_upload() -> None:
    r = upload(("ok.txt", b"fine"), ("app.exe", b"MZ..."))
    assert r.status_code == 400
    assert "can’t be read" in r.json()["detail"]
    assert as_(ME).get("/assistant/files").json() == []  # nothing saved
    assert upload(("empty.txt", b"")).status_code == 400
    assert upload(("bad.docx", b"not a word file")).status_code == 400


def test_long_files_are_cut_and_the_person_is_told(llm, monkeypatch) -> None:
    monkeypatch.setattr(assistant_chat, "FILES_CHARS", 100)
    ids = [f["id"] for f in upload(("long.txt", b"x" * 500)).json()]
    r = ask("Summarise it", file_ids=ids)
    assert r.json()["notes"] == ["“long.txt” is long, so only its beginning was read."]


def test_files_are_private_and_can_be_removed(llm) -> None:
    fid = upload(("cash.txt", b"Cash rose.")).json()[0]["id"]
    assert as_(OTHER).get("/assistant/files").json() == []
    assert ask("What?", who=OTHER, file_ids=[fid]).status_code == 404
    assert as_(OTHER).post(f"/assistant/files/{fid}/delete").status_code == 404
    assert as_(ME).post(f"/assistant/files/{fid}/delete").status_code == 200
    assert as_(ME).get("/assistant/files").json() == []
    upload(("a.txt", b"a"), ("b.txt", b"b"))
    assert as_(ME).post("/assistant/files/clear").json() == {"deleted": 2}


def test_too_many_files_at_once() -> None:
    r = upload(*[(f"f{i}.txt", b"x") for i in range(assistant_chat.MAX_FILES + 1)])
    assert r.status_code == 400


# --- memory --------------------------------------------------------------------------------------
def test_remember_in_the_chat_saves_a_note_without_asking_the_ai(llm) -> None:
    r = ask("Remember that I am the CFO and like short answers")
    assert r.status_code == 200
    assert r.json()["remembered"]["text"] == "I am the CFO and like short answers."
    assert llm.calls == []
    db = get_sessionmaker()()
    last = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one()
    db.close()
    assert last.action == "assistant.memory_add"
    assert "CFO" not in last.sentence  # never the note itself
    ask("What is the cash position?", history=[{"role": "user", "text": "Hello"}])
    system = llm.calls[-1][0]["content"]  # the answer (calls[0] turned the follow-up into a question)
    assert "Notes the user asked you to remember" in system
    assert "I am the CFO and like short answers." in system


def test_memory_is_private_and_can_be_deleted() -> None:
    m = as_(ME).post("/assistant/memories", json={"text": "Answer in short bullet points"}).json()
    assert [x["text"] for x in as_(ME).get("/assistant/memories").json()] == ["Answer in short bullet points"]
    assert as_(OTHER).get("/assistant/memories").json() == []
    assert as_(OTHER).post(f"/assistant/memories/{m['id']}/delete").status_code == 404
    assert as_(ME).post(f"/assistant/memories/{m['id']}/delete").status_code == 200
    assert as_(ME).get("/assistant/memories").json() == []
    as_(ME).post("/assistant/memories", json={"text": "one"})
    as_(ME).post("/assistant/memories", json={"text": "two"})
    assert as_(ME).post("/assistant/memories/clear").json() == {"deleted": 2}
    assert as_(ME).post("/assistant/memories", json={"text": "  "}).status_code == 400


def test_other_people_do_not_get_my_memory_in_their_prompt(llm) -> None:
    as_(ME).post("/assistant/memories", json={"text": "I am the CFO"})
    ask("Cash?", who=OTHER, history=[{"role": "user", "text": "Hello"}])
    assert "I am the CFO" not in llm.calls[0][0]["content"]


# --- the conversation ----------------------------------------------------------------------------
def test_earlier_turns_are_sent_so_follow_ups_work(llm) -> None:
    history = [{"role": "user", "text": "Cash in 2026?"}, {"role": "assistant", "text": "$4.1M."}]
    ask("And in 2025?", history=history)
    roles = [m["role"] for m in llm.calls[-1]]  # the answer; calls[0] turned the follow-up into a question
    assert roles == ["system", "user", "assistant", "user"]
    assert llm.calls[-1][2]["content"] == "$4.1M."


def test_asking_for_a_pdf_offers_the_answer_as_a_file(llm) -> None:
    assert ask("Give me the cash summary as a PDF").json()["as_file"] == "pdf"
    assert ask("Put it in a Word document").json()["as_file"] == "docx"
    assert ask("What is the cash?").json()["as_file"] is None
    assert ask("What does the attached PDF say?").json()["as_file"] is None
    r = as_(ME).post("/assistant/answer-file", json={"title": "Cash", "text": "Cash rose.", "format": "pdf"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert "attachment" in r.headers["content-disposition"]
    r = as_(ME).post("/assistant/answer-file", json={"text": "Cash rose.", "format": "docx"})
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_the_ai_down_says_try_again(monkeypatch) -> None:
    class Down:
        def complete(self, messages, schema=None):
            raise LLMError("down")

    monkeypatch.setattr("app.routers.assistant.get_llm_client", lambda **_: Down())
    r = ask("Cash?", history=[{"role": "user", "text": "hello"}])
    assert r.status_code == 503


# --- who may -------------------------------------------------------------------------------------
ENDPOINTS = [
    ("post", "/assistant/chat", {"json": {"question": "x"}}),
    ("get", "/assistant/files", {}),
    ("post", "/assistant/files", {"files": [("files", ("a.txt", b"a"))]}),
    ("post", "/assistant/files/1/delete", {}),
    ("post", "/assistant/files/clear", {}),
    ("get", "/assistant/memories", {}),
    ("post", "/assistant/memories", {"json": {"text": "x"}}),
    ("post", "/assistant/memories/1/delete", {}),
    ("post", "/assistant/memories/clear", {}),
    ("post", "/assistant/answer-file", {"json": {"text": "x"}}),
]


@pytest.mark.parametrize(("method", "url", "kw"), ENDPOINTS)
def test_signed_out_is_401(method, url, kw) -> None:
    client.cookies.clear()
    assert getattr(client, method)(url, **kw).status_code == 401


@pytest.mark.parametrize(("method", "url", "kw"), ENDPOINTS)
def test_flag_off_is_404(method, url, kw, monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert getattr(as_(ME), method)(url, **kw).status_code == 404


def test_remembered_phrases() -> None:
    assert assistant_chat.remembered("remember: I chair audit") == "I chair audit."
    assert assistant_chat.remembered("Please remember that I prefer tables.") == "I prefer tables."
    assert assistant_chat.remembered("Do you remember the Q3 numbers?") is None
    assert assistant_chat.remembered("remember") is None
    assert assistant_chat.remembered("Remember when we discussed the budget?") is None


# --- answers: format, recency, context ----------------------------------------------------------
def _doc(n: int, meeting: str, text: str = "Consolidated report text."):
    from app.repositories.document_repository import ChunkHit

    return ChunkHit(
        document_id=n,
        filename=f"Consolidated Report {n}.pdf",
        relative_path="",
        meeting=meeting,
        page_number=1,
        content=text,
        rank=1.0,
    )


AUG = "3rd Board Meeting August 12 2026"
NOV = "4th Board Meeting November 18 2026"


def _search_returns(monkeypatch, hits):
    def search(self, q, limit=8, meetings=None):
        return [h for h in hits if meetings is None or h.meeting in meetings][:limit]

    monkeypatch.setattr("app.services.assistant_chat.DocumentRepository.search", search)
    monkeypatch.setattr(
        "app.services.assistant_chat.DocumentRepository.meeting_names",
        lambda self: list({h.meeting for h in hits}),
    )


def test_chat_answers_may_use_headings_lists_and_tables(llm, monkeypatch) -> None:
    from app.services import assistant_service

    _search_returns(monkeypatch, [_doc(1, NOV)])
    ask("What did the consolidated report say?")
    system = llm.calls[0][0]["content"]
    assert "table" in system and "heading" in system
    assert "no bullet points" not in system
    # Release 1's /assistant/ask keeps its own prompt (CR-01).
    assert "no bullet points" in assistant_service.SYSTEM_PROMPT


def test_context_gives_each_meeting_its_date(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, NOV)])
    ask("What did the consolidated report say?")
    user = llm.calls[0][-1]["content"]
    assert "November 18, 2026" in user
    assert "Today is" in llm.calls[0][0]["content"]


def test_recent_puts_the_newest_meeting_first(llm, monkeypatch) -> None:
    # Word match ranks August higher; "most recent" must still give November first.
    _search_returns(monkeypatch, [_doc(1, AUG), _doc(2, "Misc"), _doc(3, NOV)])
    ask("Show me the most recent consolidated report")
    user = llm.calls[0][-1]["content"]
    assert user.index("[1] Consolidated Report 3.pdf") < user.index("Consolidated Report 1.pdf")


def test_without_recent_the_best_match_stays_first(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, AUG), _doc(3, NOV)])
    ask("What did the consolidated report say about cash?")
    assert "[1] Consolidated Report 1.pdf" in llm.calls[0][-1]["content"]


def test_chat_reads_more_context_than_release_one(llm, monkeypatch) -> None:
    # Two long pages: release 1's 6,000-character budget keeps one, the chat keeps both.
    _search_returns(monkeypatch, [_doc(1, AUG, "a" * 5000), _doc(3, NOV, "b" * 5000)])
    ask("What did the consolidated reports say?")
    user = llm.calls[0][-1]["content"]
    assert "Consolidated Report 1.pdf" in user and "Consolidated Report 3.pdf" in user


def test_recent_finds_the_newest_report_even_when_older_ones_match_better(llm, monkeypatch) -> None:
    # Live data: November's file is "… Board report 11.18.26", it doesn't say "consolidated".
    # 50 older pages match better: November is past even the wider 40-page pool.
    older = [_doc(n, AUG) for n in range(1, 51)]
    _search_returns(monkeypatch, [*older, _doc(99, NOV)])
    ask("What is in the latest consolidated report?")
    assert "[1] Consolidated Report 99.pdf (4th Board Meeting November 18 2026" in llm.calls[0][-1]["content"]


def test_asking_for_excel_offers_the_answer_as_a_spreadsheet(llm) -> None:
    assert ask("Give me the cash figures as an Excel sheet").json()["as_file"] == "xlsx"
    assert ask("Put it in excel").json()["as_file"] == "xlsx"


def test_an_answer_with_tables_downloads_as_excel_one_sheet_per_table() -> None:
    import openpyxl

    text = (
        "## Cash\n\n| Month | Cash [1] & [2] |\n|---|---|\n| **June** [3] | $4.1M |\n| July | 3,900 |\n\n"
        "Some words.\n\n| Who | Role |\n|---|---|\n| Joe | COO |"
    )
    r = as_(ME).post("/assistant/answer-file", json={"title": "Cash", "text": text, "format": "xlsx"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert ".xlsx" in r.headers["content-disposition"]
    book = openpyxl.load_workbook(io.BytesIO(r.content))
    first, second = book.worksheets
    assert [c.value for c in first[1]] == ["Month", "Cash"] and first["A1"].font.bold
    assert first["A2"].value == "June"  # the ** go
    assert first["B3"].value == 3900  # numbers stay numbers
    assert second["A2"].value == "Joe"


def test_an_answer_without_a_table_goes_to_excel_line_by_line() -> None:
    import openpyxl

    r = as_(ME).post(
        "/assistant/answer-file",
        json={"text": "## Summary\n\n- Cash **rose**.\n- Debt fell.", "format": "xlsx"},
    )
    sheet = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert [row[0].value for row in sheet.iter_rows()] == ["Summary", "Cash rose.", "Debt fell."]


def test_an_unknown_file_format_is_refused() -> None:
    r = as_(ME).post("/assistant/answer-file", json={"text": "x", "format": "exe"})
    assert r.status_code == 400


@pytest.mark.parametrize(
    "question", ["What did the CFO report last July?", "Latest report from May 2026", "the 08.12.26 report"]
)
def test_a_named_month_or_date_is_searched_by_word_not_by_newest(llm, monkeypatch, question) -> None:
    jul = "3rd Board Meeting July 30 2025"
    _search_returns(monkeypatch, [_doc(1, jul), *[_doc(n, NOV) for n in range(2, 30)]])
    ask(question)
    assert "[1] Consolidated Report 1.pdf (3rd Board Meeting July 30 2025" in llm.calls[0][-1]["content"]


def test_may_as_a_word_still_means_newest(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [*[_doc(n, AUG) for n in range(1, 51)], _doc(99, NOV)])
    ask("What may the latest consolidated report say?")
    assert "[1] Consolidated Report 99.pdf" in llm.calls[0][-1]["content"]


class _Scripted:
    """First reply: the follow-up as a standalone question; then the answer."""

    def __init__(self, rewrite: str | Exception):
        self.rewrite, self.calls = rewrite, []

    def complete(self, messages, schema=None):
        self.calls.append(messages)
        if len(self.calls) == 1:
            if isinstance(self.rewrite, Exception):
                raise self.rewrite
            return self.rewrite
        return "Answer."


def test_a_follow_up_is_searched_as_a_whole_question(monkeypatch) -> None:
    llm = _Scripted("What did the CFO say in the November 18 2026 consolidated report?")
    monkeypatch.setattr("app.routers.assistant.get_llm_client", lambda **_: llm)
    searched: list[str] = []
    monkeypatch.setattr(
        "app.services.assistant_chat.DocumentRepository.search",
        lambda self, q, limit=8, **kw: searched.append(q) or [],
    )
    history = [
        {"role": "user", "text": "What is in the most recent consolidated report?"},
        {"role": "assistant", "text": "The November 18, 2026 report covers revenue and backlog."},
    ]
    assert ask("and what about the CFO part?", history=history).status_code == 200
    assert "CFO say in the November 18 2026 consolidated report" in searched[0]
    assert "conversation" in llm.calls[0][0]["content"]  # the rewrite sees the earlier turns
    assert llm.calls[-1][-1]["content"].endswith("Question: and what about the CFO part?")


def test_if_the_rewrite_fails_the_follow_up_is_still_answered(monkeypatch) -> None:
    llm = _Scripted(LLMError("down"))
    monkeypatch.setattr("app.routers.assistant.get_llm_client", lambda **_: llm)
    history = [{"role": "user", "text": "Cash in 2026?"}, {"role": "assistant", "text": "$4.1M."}]
    r = ask("And in 2025?", history=history)
    assert r.status_code == 200 and r.json()["answer"] == "Answer."


def test_longer_answers_are_asked_for_in_sections(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, NOV)])
    ask("What did the consolidated report say?")
    system = llm.calls[0][0]["content"]
    assert "## " in system and "one fact per bullet" in system


def test_long_conversations_keep_more_turns(llm) -> None:
    history = [
        {"role": "user" if n % 2 == 0 else "assistant", "text": f"turn {n} " + "x" * 3000} for n in range(20)
    ]
    ask("And then?", history=history)
    sent = llm.calls[-1][1:-1]
    assert len(sent) == 12 and all(len(m["content"]) > 3000 for m in sent)


# --- talking like a colleague, and what to ask next -------------------------------------------
def test_follow_up_questions_come_apart_from_the_answer(monkeypatch) -> None:
    fake = FakeLLMClient(
        "Sure, Joe: revenue is up 12% [1].\n\n## Revenue\n- **$63.3M** [1]\n\n"
        "FOLLOW-UP QUESTIONS:\n- What drove the revenue growth?\n2. How does it compare with 2025?\n"
        "* What is the backlog now?\n- One too many?"
    )
    monkeypatch.setattr("app.routers.assistant.get_llm_client", lambda **_: fake)
    _search_returns(monkeypatch, [_doc(1, NOV)])
    body = ask("What is in the latest consolidated report?").json()
    assert body["answer"] == "Sure, Joe: revenue is up 12% [1].\n\n## Revenue\n- **$63.3M** [1]"
    assert body["suggestions"] == [
        "What drove the revenue growth?",
        "How does it compare with 2025?",
        "What is the backlog now?",
    ]
    assert body["citations"][0]["citation_index"] == 1


def test_no_follow_up_questions_is_fine(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, NOV)])
    body = ask("What is in the latest consolidated report?").json()
    assert body["suggestions"] == [] and body["answer"] == "Cash rose to $4.1M, says **cash.docx**."


def test_the_assistant_talks_to_the_person_by_name_and_offers_next_questions(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, NOV)])
    ask("What is in the latest consolidated report?", who="coo")
    system = llm.calls[0][0]["content"]
    assert "Joe" in system and "FOLLOW-UP QUESTIONS:" in system


def test_remembering_and_no_documents_offer_no_follow_ups(llm) -> None:
    assert ask("Remember that I like short answers").json()["suggestions"] == []
    assert ask("Anything about zebras?").json()["suggestions"] == []


def test_the_first_answer_greets_by_name_later_ones_do_not(llm, monkeypatch) -> None:
    _search_returns(monkeypatch, [_doc(1, NOV)])
    ask("What is in the latest consolidated report?", who="coo")
    assert "Sure, Joe" in llm.calls[-1][0]["content"]
    history = [{"role": "user", "text": "Latest report?"}, {"role": "assistant", "text": "November."}]
    ask("And the backlog?", who="coo", history=history)
    assert "don't greet again" in llm.calls[-1][0]["content"]
