"""The agenda editor's "From the reports" card: the assistant proposes items from this meeting's
consolidated report and the previous meeting's minutes (the previous meeting's consolidated report
is only listed, to open); "older" shows earlier meetings' real agendas. Needs a real Postgres."""

import io
from datetime import date

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.ai.llm_client import FakeLLMClient, LLMError
from app.database import get_sessionmaker
from app.main import app
from app.models.assistant_report import AssistantReport
from app.models.meeting import Meeting
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.repositories.report_repository import ReportRepository
from app.routers.demo import PERSONAS
from app.services import agenda_proposal
from tests.conftest import drop_meeting

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
URL = f"/scheduled-meetings/{JAN}/agenda/proposed"
PREVIOUS = "board-meeting-dec-01-2025"
ANSWER = """```json
[
 {"title": "Water design acquisition", "presenter": "CFO", "minutes": 15, "type": "decision",
  "why": "The board decides whether to buy the firm."},
 {"title": "Someone else's item", "presenter": "Chris Jaros", "minutes": 10, "type": "report", "why": "x"},
 {"title": "Far too long", "presenter": "Joe Warino", "minutes": 999, "type": "report", "why": "x"}
]
```"""


@pytest.fixture(autouse=True)
def setup(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    agenda_proposal._cache.clear()
    yield
    agenda_proposal._cache.clear()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def use_llm(monkeypatch, llm) -> None:
    monkeypatch.setattr("app.routers.agenda.get_llm_client", lambda **_: llm)


def send_report() -> None:
    doc = docx.Document()
    doc.add_paragraph("We propose buying a water design firm in North Carolina.")
    buf = io.BytesIO()
    doc.save(buf)
    db = get_sessionmaker()()
    cover = ReportFileRepository(db).add(
        JAN, "coo", "Consolidated Jan 2026.docx", "application/octet-stream", buf.getvalue()
    )
    ReportRepository(db).send_pack(JAN, None, cover.id, None, "coo")
    db.close()


NOV_REPORT = "CEO_COO_CFO_CGO Board report 11.19.25 Consolidated.pptx"  # the meeting before January 2026
NOV_ONLY = ("previous_report", NOV_REPORT)


def end_notes(meeting_id: str = JAN) -> None:
    """The secretary's notes for a meeting, taken and ended: its minutes."""
    db = get_sessionmaker()()
    items = [
        {"id": 902, "title": "CEO Report", "presenter": "Hassan Zahran", "minutes": 20, "type": "report"}
    ]
    AgendaRepository(db).add_version(meeting_id, items, "chair")
    notes = LiveNotesRepository(db)
    row = notes.create(meeting_id, "sec")
    notes.save(
        row,
        {
            "attendance": ["chair"],
            "items": {
                "902": {
                    "notes": "Revenue is behind plan in Ohio.",
                    "decisions": [],
                    "outcome": "postponed",
                    "ayes": [],
                    "actions": [{"text": "Bring the Ohio recovery plan", "owner": "ceo", "due": None}],
                }
            },
        },
    )
    notes.end(row, "sec")
    db.close()


def add_previous() -> None:
    """A scheduled December 2025 meeting between November 2025 and the January test meeting."""
    drop_meeting(PREVIOUS)
    db = get_sessionmaker()()
    db.add(
        Meeting(
            id=PREVIOUS,
            title="December 2025 Board Meeting",
            meeting_date=date(2025, 12, 1),
            start_time="13:00",
            created_by="chair",
        )
    )
    db.commit()
    db.close()


def prompt(llm) -> str:
    return llm.calls[-1][-1]["content"]


def kinds(group) -> list[tuple[str, str]]:
    return [(s["kind"], s["name"]) for s in group["sources"]]


NOV_MINUTES = ("minutes", "MINUTES Nov 19 2025 CTL BOARD MEETING FINAL.docx")  # its CTL-Docs folder


def test_this_meetings_report_and_the_previous_meetings_minutes_are_read(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER.replace('"type": "decision",', '"type": "decision", "source": "report",'))
    use_llm(monkeypatch, llm)
    send_report()
    [group] = as_("chair").get(URL).json()
    assert group["month"] == "January 2026"  # the meeting's month, for the card heading
    assert (group["label"], group["ai"], group["missing"]) == ("This meeting", True, [])
    assert kinds(group) == [("report", "Consolidated Jan 2026.docx"), NOV_MINUTES, NOV_ONLY]
    assert group["sources"][1]["document_id"] and group["sources"][1]["meeting_id"]
    # Unknown presenters and out-of-range minutes are dropped, not guessed at.
    assert group["items"] == [
        {
            "title": "Water design acquisition",
            "presenter": "Ali Jamshidi (CFO)",
            "minutes": 15,
            "type": "decision",
            "why": "The board decides whether to buy the firm.",
            "from": "report",
        }
    ]
    text = prompt(llm)
    assert "water design firm" in text and "Minutes of the previous board meeting (November 19, 2025)" in text
    assert NOV_REPORT not in text  # shown, not read
    assert as_("sec").get(URL).json() == [group]
    assert len(llm.calls) == 1  # read once per set of sources


def test_the_previous_scheduled_meetings_notes_are_its_minutes(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    add_previous()
    try:
        send_report()
        [group] = as_("chair").get(URL).json()  # December has no minutes yet: the report alone…
        assert kinds(group) == [("report", "Consolidated Jan 2026.docx")]
        assert group["missing"] == [
            "There are no minutes for the previous meeting (December 1, 2025) in the app or its folder, "
            "so the suggestions come from this meeting’s consolidated report alone."
        ]
        assert "Minutes" not in prompt(llm)
        end_notes(PREVIOUS)
        [group] = as_("chair").get(URL).json()  # …and its new minutes are a new read
        assert len(llm.calls) == 2
        assert kinds(group) == [
            ("report", "Consolidated Jan 2026.docx"),
            ("minutes", "Minutes of the December 1, 2025 meeting (draft, not yet approved)"),
        ]
        text = prompt(llm)
        assert "Minutes of the previous board meeting (December 1, 2025)" in text
        assert "Revenue is behind plan in Ohio." in text and "Outcome: postponed" in text
        assert "Action: Bring the Ohio recovery plan (Hassan Zahran)" in text
    finally:
        drop_meeting(PREVIOUS)


def test_minutes_uploaded_for_the_previous_meeting_are_read(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    add_previous()
    try:
        doc = docx.Document()
        doc.add_paragraph("The board asked for the Ohio recovery plan.")
        buf = io.BytesIO()
        doc.save(buf)
        db = get_sessionmaker()()
        f = ReportFileRepository(db).add(
            PREVIOUS, "sec", "MoM December 2025.docx", "application/octet-stream", buf.getvalue()
        )
        file_id = f.id
        db.close()
        [group] = as_("chair").get(URL).json()
        assert kinds(group) == [("minutes", "MoM December 2025.docx")]
        assert group["sources"][0]["file_id"] == file_id
        assert "Ohio recovery plan" in prompt(llm)
        assert group["items"][0]["from"] == "minutes"  # the only document read, whatever the model says
    finally:
        drop_meeting(PREVIOUS)


def test_minutes_alone_when_the_report_is_missing(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    [group] = as_("chair").get(URL).json()
    assert kinds(group) == [NOV_MINUTES, NOV_ONLY]
    assert group["missing"] == [
        "The consolidated report has not been sent for this meeting yet, so these suggestions are "
        "based on the previous meeting’s minutes alone."
    ]
    assert "Consolidated report" not in prompt(llm)
    assert group["items"][0]["from"] == "minutes"


def test_nothing_to_read_no_suggestions_and_no_call(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    add_previous()
    try:
        [group] = as_("chair").get(URL).json()
        assert (group["items"], kinds(group), len(group["missing"])) == ([], [], 1)
        assert "nothing to suggest from" in group["missing"][0]
        assert llm.calls == []
    finally:
        drop_meeting(PREVIOUS)


def test_minutes_file_names() -> None:
    ok = ["MINUTES Nov 19 2025 CTL BOARD MEETING FINAL.docx", "Board meeting minutes.pdf", "MoM 18.11.26.pdf"]
    bad = ["~$NUTES Nov 19 2025.docx", "Agenda for May 13 2026.doc", "Momentum report.pdf"]
    assert [agenda_proposal._is_minutes(n) for n in ok + bad] == [True] * 3 + [False] * 3


def test_previous_scheduled_meetings_report_is_the_one_sent_in_the_app(monkeypatch) -> None:
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    add_previous()
    try:
        [group] = as_("chair").get(URL).json()
        assert kinds(group) == []  # December has no consolidated report: nothing to show
        db = get_sessionmaker()()
        cover = ReportFileRepository(db).add(
            PREVIOUS, "coo", "Consolidated Dec 2025.pdf", "application/pdf", b"%PDF-1.4"
        )
        cover_id = cover.id
        ReportRepository(db).send_pack(PREVIOUS, None, cover_id, None, "coo")
        db.close()
        [group] = as_("chair").get(URL).json()
        assert kinds(group) == [("previous_report", "Consolidated Dec 2025.pdf")]
        assert group["sources"][0]["file_id"] == cover_id
        assert llm.calls == []  # shown only, never read
    finally:
        drop_meeting(PREVIOUS)


def test_an_unlisted_folders_report_is_the_board_report_not_the_cfo_statements(monkeypatch) -> None:
    class Doc:
        def __init__(self, i, name, meeting):
            self.id, self.filename, self.meeting = i, name, meeting

    folder = "1st Board Meeting March 20 2026"
    papers = [
        Doc(1, "Board report 02.01.26.pdf", "another folder"),
        Doc(2, "CTL Consolidated March 2026.pdf", folder),
        Doc(3, "CEO_COO Board report 03.20.26.pptx", folder),  # its text may not read: still listed
    ]
    monkeypatch.setattr(agenda_proposal.DocumentRepository, "list_for_library", lambda _self: papers)
    prev = {"id": "x", "folder": folder, "scheduled": False}
    assert agenda_proposal._previous_report(None, prev) == {
        "kind": "previous_report",
        "name": "CEO_COO Board report 03.20.26.pptx",
        "document_id": 3,
    }


def test_an_unreadable_answer_gives_an_empty_card_and_is_retried(monkeypatch) -> None:
    llm = FakeLLMClient("Here is a summary of the report.")
    use_llm(monkeypatch, llm)
    send_report()
    assert as_("chair").get(URL).json()[0]["items"] == []
    as_("chair").get(URL)
    assert len(llm.calls) == 2


def test_model_down_is_a_plain_503(monkeypatch) -> None:
    class Down:
        def complete(self, *_a, **_k):
            raise LLMError("down")

    use_llm(monkeypatch, Down())
    send_report()
    r = as_("chair").get(URL)
    assert r.status_code == 503
    assert "Try again" in r.json()["detail"]


def test_older_shows_earlier_meetings_real_agendas() -> None:
    drop_meeting(PREVIOUS)
    db = get_sessionmaker()()
    db.add(
        Meeting(
            id=PREVIOUS,
            title="December 2025 Board Meeting",
            meeting_date=date(2025, 12, 1),
            start_time="13:00",
            created_by="chair",
        )
    )
    db.commit()
    items = [
        {"id": 902, "title": "CEO Report", "presenter": "Hassan Zahran", "minutes": 20, "type": "report"}
    ]
    AgendaRepository(db).add_version(PREVIOUS, items, "chair")
    db.close()
    try:
        groups = as_("chair").get(URL, params={"older": True}).json()
        assert groups[0]["label"] == "December 1, 2025 meeting"
        # The key ties each group to its older suggestion card, "o-<key>".
        assert groups[0]["key"] == PREVIOUS
        assert (groups[0]["month"], groups[-1]["month"]) == ("December 2025", "February 2025")
        assert groups[-1]["key"] == "1st-board-meeting-february-11-2025"
        assert groups[0]["items"][0] == {**items[0], "start_time": "1:00 PM", "end_time": "1:20 PM"}
        # Each older meeting lists its consolidated report and its minutes (MOM) to open.
        nov = next(g for g in groups if g["label"] == "November 19, 2025 meeting")
        assert [x["kind"] for x in nov["sources"]] == ["report", "minutes"]
        assert nov["sources"][1]["name"] == NOV_MINUTES[1]
        labels = [g["label"] for g in groups[1:]]
        assert labels == [
            "November 19, 2025 meeting",
            "July 30, 2025 meeting",
            "May 1, 2025 meeting",
            "February 11, 2025 meeting",
        ]
        feb = groups[-1]
        assert feb["source"] == "COO Board report 02.11.24.pptx" and feb["ai"] is False
        assert feb["items"][0]["title"] == "Approval of Agenda"
        assert feb["items"][0]["presenter"] == "C.K. Satyapriya"
        assert feb["items"][0]["start_time"] == "1:00 PM"
    finally:
        drop_meeting(PREVIOUS)


def test_switch_off_hides_it(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("chair").get(URL).status_code == 404


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("chair", "sec")])
def test_everyone_else_gets_404(persona) -> None:
    assert as_(persona).get(URL).status_code == 404
    assert as_(persona).get(URL, params={"older": True}).status_code == 404


def test_a_consolidated_report_sent_from_ask_the_assistant_is_read(monkeypatch) -> None:
    """No pack from the CEO/COO, but a consolidated report sent for the meeting from Generate a
    report: the suggestions read it, and it opens from the source list."""
    monkeypatch.delenv("SMTP_HOST", raising=False)
    llm = FakeLLMClient(ANSWER)
    use_llm(monkeypatch, llm)
    rid = as_("coo").post("/assistant/reports", json={"title": "TEST cons", "meeting_id": JAN}).json()["id"]
    body = {
        "title": "TEST cons",
        "body": "# Pack\n\nWe propose opening an office in Phoenix.",
        "recipients": ["chair"],
        "confirmed": True,
        "kind": "consolidated",
        "meeting_id": JAN,
    }
    try:
        assert as_("coo").post(f"/assistant/reports/{rid}/submit", json=body).status_code == 200
        [group] = as_("chair").get(URL).json()
        source = next(s for s in group["sources"] if s["kind"] == "report")
        assert source == {"kind": "report", "name": "Consolidated Report 29 Jan 2026", "report_id": rid}
        assert "office in Phoenix" in prompt(llm)
        assert not any("has not been sent" in m for m in group["missing"])
    finally:
        db = get_sessionmaker()()
        db.execute(delete(AssistantReport).where(AssistantReport.id == rid))
        db.commit()
        db.close()
