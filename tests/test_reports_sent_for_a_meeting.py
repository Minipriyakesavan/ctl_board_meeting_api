"""Reports sent for a meeting (Dec 2026 client requests): a returned report is private again; once
someone sends the consolidated report from Ask the assistant, the meeting page takes no second
one from them; "Add to supporting files" puts a file someone sent into a draft report; a dinner
place needs its time. Needs a real Postgres at head; the meeting comes from `test_meeting`."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.assistant_report import AssistantReport
from app.routers.demo import PERSONAS
from tests.conftest import drop_meeting

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
R = f"/scheduled-meetings/{JAN}/reports"
PDF = b"%PDF-1.7\n% board report\n"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    yield
    db = get_sessionmaker()()
    db.execute(delete(AssistantReport).where(AssistantReport.meeting_id == JAN))
    db.execute(delete(AssistantReport).where(AssistantReport.title.like("TEST %")))
    db.commit()
    db.close()


def upload(persona: str, name: str = "Q4.pdf") -> int:
    r = as_(persona).post(f"{R}/mine/files", files={"file": (name, PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return int(r.json()["id"])


def submit(persona: str, file_id: int):
    body = {"document_ids": [], "file_ids": [file_id], "summary": "Q4", "confirmed": True}
    return as_(persona).post(f"{R}/mine", json=body)


def assistant_report(persona: str, kind: str, meeting: str | None = JAN) -> int:
    rid = (
        as_(persona).post("/assistant/reports", json={"title": "TEST r", "meeting_id": meeting}).json()["id"]
    )
    body = {"title": "TEST r", "body": "# R\n\nCash rose.", "recipients": ["chair"], "confirmed": True}
    out = as_(persona).post(
        f"/assistant/reports/{rid}/submit", json={**body, "kind": kind, "meeting_id": meeting}
    )
    assert out.status_code == 200, out.text
    return rid


def who_opens(file_id: int) -> set[str]:
    return {p for p in PERSONAS if as_(p).get(f"/report-files/{file_id}").status_code == 200}


# --- a returned report --------------------------------------------------------------------------
def test_a_returned_report_is_with_its_writer_again() -> None:
    f = upload("cfo")
    assert submit("cfo", f).status_code == 200
    assert who_opens(f) == set(PERSONAS)  # sent: a board paper
    assert as_("coo").post(f"{R}/cfo/return", json={"reason": "Add cash flow"}).status_code == 200
    assert who_opens(f) == {"cfo", "coo"}


# --- one consolidated report per person ---------------------------------------------------------
@pytest.mark.parametrize("persona", [p for p in PERSONAS if p != "coo"])
def test_only_the_coo_sends_a_consolidated_report_from_generate_report(persona) -> None:
    rid = as_(persona).post("/assistant/reports", json={"title": "TEST r", "meeting_id": JAN}).json()["id"]
    body = {
        "title": "TEST r",
        "body": "# R",
        "recipients": ["chair"],
        "confirmed": True,
        "kind": "consolidated",
    }
    out = as_(persona).post(f"/assistant/reports/{rid}/submit", json={**body, "meeting_id": JAN})
    assert out.status_code == 403
    assert as_(persona).get("/assistant/reports").json()["can_send_consolidated"] is False


def test_the_coo_may_send_a_consolidated_report() -> None:
    assert as_("coo").get("/assistant/reports").json()["can_send_consolidated"] is True


def test_a_general_report_does_not_stop_the_upload() -> None:
    assistant_report("cfo", "general")
    assert submit("cfo", upload("cfo")).status_code == 200


def test_the_coo_who_sent_it_from_the_assistant_sends_no_pack_here() -> None:
    assistant_report("coo", "consolidated")
    files = {"file": ("Consolidated.pdf", PDF, "application/pdf")}
    assert as_("coo").post(f"{R}/consolidated/files", files=files).status_code == 409
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": 1, "confirmed": True}).status_code == 409


# --- "Add to supporting files" ------------------------------------------------------------------
def test_the_ceo_adds_an_executives_report_to_a_draft_for_the_meeting() -> None:
    f = upload("cfo", "CFO Q4.pdf")
    submit("cfo", f)
    out = as_("ceo").post("/assistant/reports/collect", json={"meeting_id": JAN, "file_id": f})
    assert out.status_code == 200, out.text
    first = out.json()
    assert first["created"] is True
    assert first["report"]["meeting_id"] == JAN and first["report"]["status"] == "draft"
    assert [x["name"] for x in first["report"]["files"]] == [f"CFO Q4 - {PERSONAS['cfo']['name']}.pdf"]
    # A second file goes into the same draft; the same file twice is refused.
    g = upload("cio", "CIO Q4.pdf")
    submit("cio", g)
    second = as_("ceo").post("/assistant/reports/collect", json={"meeting_id": JAN, "file_id": g}).json()
    assert second["created"] is False and second["report"]["id"] == first["report"]["id"]
    again = as_("ceo").post("/assistant/reports/collect", json={"meeting_id": JAN, "file_id": f})
    assert again.status_code == 409


def test_a_sent_report_is_added_as_its_word_file() -> None:
    rid = assistant_report("cfo", "general")
    out = as_("ellis").post("/assistant/reports/collect", json={"meeting_id": JAN, "report_id": rid})
    assert out.status_code == 200, out.text
    assert [x["name"] for x in out.json()["report"]["files"]] == [f"TEST r - {PERSONAS['cfo']['name']}.docx"]


def test_two_reports_with_the_same_title_both_go_in_and_each_only_once() -> None:
    # Every report written from the invitation pop-up is titled "Report for the <meeting>": the
    # COO must still get each executive's into one draft (23 Dec 2026).
    cio, cgo = assistant_report("cio", "general"), assistant_report("cgo", "general")
    one = as_("coo").post("/assistant/reports/collect", json={"meeting_id": JAN, "report_id": cio})
    two = as_("coo").post("/assistant/reports/collect", json={"meeting_id": JAN, "report_id": cgo})
    assert one.status_code == 200 and two.status_code == 200, two.text
    assert sorted(x["name"] for x in two.json()["report"]["files"]) == sorted(
        f"TEST r - {PERSONAS[p]['name']}.docx" for p in ("cio", "cgo")
    )
    again = as_("coo").post("/assistant/reports/collect", json={"meeting_id": JAN, "report_id": cgo})
    assert again.status_code == 409


def test_your_own_file_keeps_its_name() -> None:
    f = upload("cfo", "Mine.pdf")
    out = as_("cfo").post("/assistant/reports/collect", json={"meeting_id": JAN, "file_id": f})
    assert [x["name"] for x in out.json()["report"]["files"]] == ["Mine.pdf"]


def test_a_report_filed_as_its_writers_word_file_is_listed_once() -> None:
    from app.services.assistant_reports import in_library

    rid = assistant_report("cfo", "general")
    db = get_sessionmaker()()
    try:
        ids = lambda filed: [d["report_id"] for d in in_library(db, JAN, "chair", filed)]  # noqa: E731
        assert rid in ids(frozenset())
        assert rid not in ids(frozenset({("cfo", "TEST r.docx")}))
        pack = assistant_report("coo", "consolidated")  # the consolidated report always shows
        assert pack in ids(frozenset({("coo", "TEST r.docx")}))
    finally:
        db.close()


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("cio", "coo")])
def test_a_file_not_shared_with_you_cannot_be_added(persona: str) -> None:
    f = upload("cio")  # uploaded, not submitted: the CIO's and the COO's only
    out = as_(persona).post("/assistant/reports/collect", json={"meeting_id": JAN, "file_id": f})
    assert out.status_code == 404
    private = assistant_report("cio", "general", meeting=None)  # sent to the chair alone
    if persona != "chair":
        assert as_(persona).post("/assistant/reports/collect", json={"report_id": private}).status_code == 404


def test_collect_needs_exactly_one_file_signed_in_and_the_flag(monkeypatch) -> None:
    assert as_("ceo").post("/assistant/reports/collect", json={"meeting_id": JAN}).status_code == 400
    both = {"meeting_id": JAN, "file_id": 1, "report_id": 1}
    assert as_("ceo").post("/assistant/reports/collect", json=both).status_code == 400
    client.cookies.clear()
    assert client.post("/assistant/reports/collect", json={"file_id": 1}).status_code == 401
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("ceo").post("/assistant/reports/collect", json={"file_id": 1}).status_code == 404


# --- the dinner ---------------------------------------------------------------------------------
def test_a_dinner_place_needs_its_time() -> None:
    day = "board-meeting-mar-03-2099"
    drop_meeting(day)
    try:
        body = {"title": "TEST dinner", "meeting_date": "2099-03-03", "dinner_location": "The Barn"}
        out = as_("chair").post("/scheduled-meetings", json=body)
        assert out.status_code == 400 and "dinner time" in out.json()["detail"]
        out = as_("chair").post("/scheduled-meetings", json={**body, "dinner_time": "18:30"})
        assert out.status_code == 201, out.text
        # The meeting page shows the dinner under the date.
        page = as_("chair").get(f"/real-meetings/{day}").json()
        assert page["dinner"] == "Dinner: 6:30 PM at The Barn"
    finally:
        drop_meeting(day)


# --- a report sent from Generate report goes into the executive's row (Dec 16 client request) ----
def general(persona: str, to: list[str], kind: str = "general") -> int:
    rid = as_(persona).post("/assistant/reports", json={"title": "TEST cash", "meeting_id": JAN}).json()["id"]
    body = {"title": "TEST cash", "body": "# Cash\n\nCash rose.", "recipients": to, "confirmed": True}
    out = as_(persona).post(
        f"/assistant/reports/{rid}/submit", json={**body, "kind": kind, "meeting_id": JAN}
    )
    assert out.status_code == 200, out.text
    return rid


def row(executive: str) -> dict:
    return next(r for r in as_("coo").get(R).json()["requests"] if r["executive"] == executive)


def test_sent_to_the_coo_from_generate_report_can_be_accepted_or_returned() -> None:
    general("cfo", ["coo"])
    cfo = row("cfo")
    assert cfo["status"] == "submitted"
    assert [f["name"] for f in cfo["files"]] == ["TEST cash.docx"]
    file_id = cfo["files"][0]["id"]
    assert as_("coo").get(f"/report-files/{file_id}").status_code == 200

    assert as_("coo").post(f"{R}/cfo/return", json={"reason": "Add the forecast"}).status_code == 200
    assert row("cfo")["status"] == "returned"
    general("cfo", ["coo"])  # sent again after the fix
    assert row("cfo")["status"] == "submitted"
    assert len(row("cfo")["files"]) == 1  # the new one replaces the returned one

    assert as_("coo").post(f"{R}/cfo/accept").status_code == 200
    assert row("cfo")["status"] == "accepted"
    general("cfo", ["coo"])  # an accepted report is not replaced behind the COO's back
    assert row("cfo")["status"] == "accepted"


def test_only_a_general_report_to_the_ceo_or_coo_goes_into_the_row() -> None:
    general("cfo", ["chair"])
    general("cio", ["coo"])
    general("ceo", ["chair"])
    assert row("cfo")["status"] == "requested"
    assert row("cio")["status"] == "submitted"
    assert row("ceo")["status"] == "requested"  # sent to the chair, not the COO
    general("chair", ["coo"])  # no report was asked of the chair: nothing to fill
    assert {r["executive"] for r in as_("coo").get(R).json()["requests"]} == {"ceo", "cfo", "cio", "cgo"}


def test_a_linked_report_is_listed_once_in_generate_report() -> None:
    rid = general("cgo", ["coo"])
    listed = as_("coo").get("/assistant/reports").json()
    assert [r["id"] for r in listed["to_me"] if r["meeting_id"] == JAN] == [rid]
    assert all(x["meeting_id"] != JAN for x in listed["from_meeting_page"])
