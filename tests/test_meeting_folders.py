"""Each meeting's one Documents folder, its uploads, file previews, and clear messages when a
preview or the original is not available. Needs real Postgres at head with CTL-Docs ingested.

Who may do what: chair and secretary make a folder again (everyone else 403); uploads show in a
folder only for the people allowed to open them; flag off 404 for the new endpoints."""

import io
from datetime import date

import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_sessionmaker
from app.main import app
from app.models.assistant_report import AssistantReport
from app.models.audit import AuditLog
from app.models.meeting import MeetingFolder
from app.repositories.document_repository import DocumentRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.routers.demo import PERSONAS
from app.services import meeting_folders
from app.services.meeting_folders import pick_name
from app.services.reports import CONSOLIDATORS
from tests.conftest import drop_meeting

client = TestClient(app)
FEB = "board-meeting-feb-17-2099"
NOV = "board-meeting-nov-18-2026"
NOV_FOLDER = "4th Board Meeting November 18 2026"  # in CTL-Docs
YEAR_2026 = [
    "1st Board Meeting February 24 2026",
    "2nd Board Meeting May 13 2026",
    "3rd Board Meeting August 12 2026",
    NOV_FOLDER,
]
OTHERS = [p for p in PERSONAS if p not in ("chair", "sec")]
PDF = b"%PDF-1.4\n% test\n"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    for m in (FEB, NOV):
        drop_meeting(m)
    yield
    for m in (FEB, NOV):
        drop_meeting(m)


def create(title="1st board meeting", day="2099-02-17"):
    r = as_("chair").post("/scheduled-meetings", json={"title": title, "meeting_date": day})
    assert r.status_code == 201, r.text
    return r.json()


def folder_rows(meeting_id: str) -> list[MeetingFolder]:
    db = get_sessionmaker()()
    try:
        return list(db.query(MeetingFolder).filter(MeetingFolder.meeting_id == meeting_id))
    finally:
        db.close()


def groups(persona: str = "chair") -> dict[str, dict]:
    return {g["group"]: g for g in as_(persona).get("/documents").json()}


def upload(meeting_id: str, who: str, name: str, data: bytes) -> int:
    db = get_sessionmaker()()
    try:
        return ReportFileRepository(db).add(meeting_id, who, name, "application/pdf", data).id
    finally:
        db.close()


# --- naming --------------------------------------------------------------------------------------
def test_folder_names_follow_ctl_docs() -> None:
    assert pick_name("1st board meeting", date(2027, 2, 17), [], []) == "1st Board Meeting February 17 2027"
    # No number in the title: its place among that year's meetings.
    other = [date(2027, 2, 17)]
    assert pick_name("May meeting", date(2027, 5, 12), other, []) == "2nd Board Meeting May 12 2027"
    assert pick_name("x", date(2026, 12, 9), [], YEAR_2026) == "5th Board Meeting December 9 2026"
    # CTL-Docs already has this date's folder: the meeting uses it.
    assert pick_name("anything", date(2026, 11, 18), [], [NOV_FOLDER]) == NOV_FOLDER
    assert meeting_folders.nth(11) == "11th" and meeting_folders.nth(22) == "22nd"


# --- one folder per meeting ----------------------------------------------------------------------
def test_a_new_meeting_gets_one_folder_on_the_documents_page() -> None:
    out = create()
    assert (out["folder"], out["folder_error"]) == ("1st Board Meeting February 17 2099", None)
    g = groups()["1st Board Meeting February 17 2099"]
    assert (g["year"], g["meeting_id"], g["docs"]) == (2099, FEB, [])
    # Trying again never makes a second folder.
    r = as_("sec").post(f"/scheduled-meetings/{FEB}/folder")
    assert r.status_code == 200 and r.json()["folder"] == out["folder"]
    assert len(folder_rows(FEB)) == 1
    # The meeting page knows its folder.
    assert as_("ellis").get(f"/real-meetings/{FEB}").json()["folder"] == out["folder"]


def test_when_the_folder_cannot_be_made_the_meeting_says_so_and_try_again_works(monkeypatch) -> None:
    def broken(*_a, **_k):
        raise SQLAlchemyError("database busy")

    monkeypatch.setattr(meeting_folders, "ensure_folder", broken)
    out = create()
    assert out["folder"] is None and "Try again" in out["folder_error"]
    assert folder_rows(FEB) == []
    assert as_("chair").post(f"/scheduled-meetings/{FEB}/folder").status_code == 503
    monkeypatch.undo()
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    r = as_("chair").post(f"/scheduled-meetings/{FEB}/folder")
    assert r.status_code == 200 and r.json()["folder"] == "1st Board Meeting February 17 2099"
    assert as_("chair").post(f"/scheduled-meetings/{FEB}/folder").json() == r.json()
    assert len(folder_rows(FEB)) == 1


def test_a_date_change_moves_the_folder_name() -> None:
    create()
    as_("chair").patch(
        f"/scheduled-meetings/{FEB}", json={"title": "1st board meeting", "meeting_date": "2099-03-03"}
    )
    assert [f.name for f in folder_rows(FEB)] == ["1st Board Meeting March 3 2099"]
    db = get_sessionmaker()()
    try:
        sentence = (
            db.query(AuditLog)
            .filter(AuditLog.action == "meeting_folder.rename")
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert sentence and "renamed to match" in sentence.sentence
    finally:
        db.close()


def test_a_meeting_on_a_ctl_docs_date_shares_that_folder_and_is_listed_once() -> None:
    out = create("4th board meeting", "2026-11-18")
    assert out["folder"] == NOV_FOLDER
    ids = [m["id"] for m in as_("chair").get("/meetings").json()]
    assert NOV in ids and "4th-board-meeting-november-18-2026" not in ids
    g = groups()[NOV_FOLDER]
    assert g["meeting_id"] == NOV and len(g["docs"]) >= 1  # the CTL-Docs papers are still there
    # The date stays: papers are filed under that name.
    as_("chair").patch(
        f"/scheduled-meetings/{NOV}", json={"title": "4th board meeting", "meeting_date": "2026-11-19"}
    )
    assert [f.name for f in folder_rows(NOV)] == [NOV_FOLDER]


@pytest.mark.parametrize("persona", OTHERS)
def test_only_chair_and_secretary_make_a_folder(persona: str) -> None:
    create()
    assert as_(persona).post(f"/scheduled-meetings/{FEB}/folder").status_code == 403


def test_folder_endpoint_flag_off(monkeypatch) -> None:
    create()
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("chair").post(f"/scheduled-meetings/{FEB}/folder").status_code == 404
    assert as_("chair").get("/report-files/1/preview").status_code == 404
    # Release 1 view: only the CTL-Docs folders.
    assert all(g["meeting_id"] is None for g in as_("chair").get("/documents").json())


def test_signed_out() -> None:
    client.cookies.clear()
    assert client.post(f"/scheduled-meetings/{FEB}/folder").status_code == 401
    assert client.get("/report-files/1/preview").status_code == 401


# --- uploads appear in the folder, for the people allowed to open them --------------------------
def test_uploads_appear_in_the_meetings_folder_for_who_may_open_them() -> None:
    create()
    name = "1st Board Meeting February 17 2099"
    agenda = upload(FEB, "chair", "Agenda Feb 2099.pdf", PDF)  # chair's supporting paper
    report = upload(FEB, "cfo", "CFO report.pdf", PDF)  # an executive's own report
    chair_sees = {d["name"]: d for d in groups("chair")[name]["docs"]}
    assert set(chair_sees) == {"Agenda Feb 2099.pdf"}  # the CFO's report is not sent yet
    row = chair_sees["Agenda Feb 2099.pdf"]
    assert (row["id"], row["file_id"], row["source"], row["type"]) == (f"f-{agenda}", agenda, "Upload", "PDF")
    assert row["note"].startswith("Uploaded by ")
    assert {d["name"] for d in groups("sec")[name]["docs"]} == {"Agenda Feb 2099.pdf"}
    assert {d["name"] for d in groups("cfo")[name]["docs"]} == {"CFO report.pdf"}
    assert groups("ellis")[name]["docs"] == []
    # Listed means it opens; not listed means 404.
    assert as_("cfo").get(f"/report-files/{report}/preview").status_code == 200
    assert as_("ellis").get(f"/report-files/{agenda}/preview").status_code == 404
    assert as_("ellis").get(f"/report-files/{agenda}").status_code == 404


# CEO and COO consolidate the reports, so they open every upload (spec 10).
@pytest.mark.parametrize("persona", [p for p in OTHERS if p not in CONSOLIDATORS])
def test_an_unshared_upload_does_not_open_for_anyone_else(persona: str) -> None:
    create()
    paper = upload(FEB, "chair", "Draft paper.pdf", PDF)  # the agenda is not published yet
    assert as_(persona).get(f"/report-files/{paper}/preview").status_code == 404
    assert as_(persona).get(f"/report-files/{paper}").status_code == 404


# --- previews ----------------------------------------------------------------------------------
def test_upload_previews_say_what_they_can_show() -> None:
    create()
    pdf = upload(FEB, "chair", "Agenda.pdf", PDF)
    d = docx.Document()
    d.add_paragraph("Approval of the minutes of November 18, 2026.")
    buf = io.BytesIO()
    d.save(buf)
    word = upload(FEB, "chair", "Agenda.docx", buf.getvalue())
    broken = upload(FEB, "chair", "Broken.pptx", b"PK\x03\x04 not really a deck")

    p = as_("chair").get(f"/report-files/{pdf}/preview").json()
    assert (p["kind"], p["heading"], p["message"]) == ("pdf", "Agenda.pdf", None)
    assert "uploaded by" in p["where"]
    p = as_("chair").get(f"/report-files/{word}/preview").json()
    assert p["kind"] == "text" and "Approval of the minutes" in p["paragraphs"][0]
    wb = openpyxl.Workbook()
    wb.active.append(["Revenue", 106])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    sheet = upload(FEB, "chair", "Budget.xlsx", xbuf.getvalue())
    p = as_("chair").get(f"/report-files/{sheet}/preview").json()
    assert p["kind"] == "text" and "Revenue | 106" in p["paragraphs"][0]
    p = as_("sec").get(f"/report-files/{broken}/preview").json()
    assert p["kind"] == "none" and "Download it" in p["message"]


def test_unreadable_ctl_docs_files_are_listed_and_say_why(monkeypatch) -> None:
    db = get_sessionmaker()()
    docs = DocumentRepository(db).list_for_library()
    readable = {(d.meeting, d.filename) for d in docs if d.status != "failed"}
    failed = next((d for d in docs if d.status == "failed" and (d.meeting, d.filename) not in readable), None)
    db.close()
    if failed is None:
        pytest.skip("no unreadable file in this database")
    listed = {d["id"]: d for g in groups().values() for d in g["docs"]}
    # A failed copy of a file that was also read is not listed.
    assert not [
        d
        for g, grp in groups().items()
        for d in grp["docs"]
        if d["status"] == "attention" and (g, d["name"]) in readable
    ]
    assert listed[str(failed.id)]["status"] == "attention"
    assert "could not be read" in listed[str(failed.id)]["attention_note"]
    monkeypatch.delenv("CTL_DOCS_PATH", raising=False)
    c = as_("ellis").get(f"/documents/{failed.id}/content").json()
    assert c["paragraphs"] == [] and c["original"] is False
    assert "not on the server" in c["message"]


def test_a_missing_original_is_a_clear_404_not_a_crash(monkeypatch, tmp_path) -> None:
    db = get_sessionmaker()()
    doc = DocumentRepository(db).list_documents()[0]
    db.close()
    monkeypatch.delenv("CTL_DOCS_PATH", raising=False)
    r = as_("ellis").get(f"/documents/{doc.id}/download")
    assert r.status_code == 404 and "not on the server" in r.json()["detail"]
    assert as_("ellis").get(f"/documents/{doc.id}/content").json()["original"] is False
    # With the file there, it is offered.
    (tmp_path / doc.relative_path).parent.mkdir(parents=True)
    (tmp_path / doc.relative_path).write_bytes(b"x")
    monkeypatch.setenv("CTL_DOCS_PATH", str(tmp_path))
    assert as_("ellis").get(f"/documents/{doc.id}/content").json()["original"] is True
    assert as_("ellis").get(f"/documents/{doc.id}/download").status_code == 200


# --- consolidated reports written in Ask the assistant ------------------------------------------
FEB_NAME = "1st Board Meeting February 17 2099"
SEES_REPORT = list(PERSONAS)  # a sent consolidated report is a board paper: the whole board


def assistant_report(kind: str | None, send: bool = True, meeting: str | None = FEB) -> int:
    rid = (
        as_("coo").post("/assistant/reports", json={"title": "TEST pack", "meeting_id": meeting}).json()["id"]
    )
    if send:
        out = as_("coo").post(
            f"/assistant/reports/{rid}/submit",
            json={
                "title": "TEST pack",
                "body": "# Pack",
                "recipients": ["chair"],
                "confirmed": True,
                "kind": kind,
                "meeting_id": meeting,
                "report_date": "2099-02-17",
            },
        )
        assert out.status_code == 200, out.text
    return rid


@pytest.fixture
def no_email(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    yield
    db = get_sessionmaker()()  # the meeting going sets meeting_id to NULL: delete this test's reports
    db.execute(delete(AssistantReport).where(AssistantReport.meeting_id == FEB))
    db.execute(delete(AssistantReport).where(AssistantReport.title.like("TEST %")))
    db.commit()
    db.close()


@pytest.mark.parametrize("persona", SEES_REPORT)
def test_reports_sent_for_a_meeting_are_in_its_folder_for_the_whole_board(persona: str, no_email) -> None:
    create()
    rid = assistant_report("consolidated")
    general = assistant_report("general")  # a general report sent for the meeting: listed too
    assistant_report("consolidated", send=False)  # a draft: not yet
    assistant_report("general", meeting=None)  # sent for no meeting: not in any folder
    rows = [d for d in groups(persona)[FEB_NAME]["docs"] if d.get("report_id")]
    assert [(d["id"], d["report_id"], d["kind"], d["name"], d["type"]) for d in rows] == [
        (f"r-{rid}", rid, "consolidated", "Consolidated Report 17 Feb 2099", "DOCX"),
        (f"r-{general}", general, "general", "TEST pack", "DOCX"),
    ]
    assert rows[0]["note"].startswith("Consolidated report sent by Joe Warino (COO) to C.K. Satyapriya")
    assert rows[1]["note"].startswith("Report sent by Joe Warino (COO) to C.K. Satyapriya")
    assert as_(persona).get(f"/assistant/reports/{general}").status_code == 200
    assert as_(persona).get(f"/assistant/reports/{rid}").status_code == 200  # listed means it opens
    # Seeing it is not changing it: a sent report stays as sent, for its writer too.
    body = {"title": "TEST x", "body": "x", "recipients": ["chair"], "confirmed": True}
    for path, data in [
        ("", {"title": "TEST x"}),
        ("/delete", None),
        ("/draft", {"instructions": "x"}),
        ("/submit", body),
    ]:
        out = as_(persona).post(f"/assistant/reports/{rid}{path}", json=data)
        assert out.status_code in (400, 403, 404, 409), path
    up = as_(persona).post(f"/assistant/reports/{rid}/files", files={"file": ("x.pdf", PDF)})
    assert up.status_code in (400, 403, 404, 409)
    assert as_("coo").get(f"/assistant/reports/{rid}").json()["title"] == "Consolidated Report 17 Feb 2099"


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("coo", "chair")])
def test_a_draft_or_a_report_for_no_meeting_is_not_opened_by_others(persona: str, no_email) -> None:
    create()
    draft = assistant_report("consolidated", send=False)
    private = assistant_report("general", meeting=None)  # sent to the chair only, for no meeting
    for rid in (draft, private):
        assert as_(persona).get(f"/assistant/reports/{rid}").status_code == 404
        assert as_(persona).post(f"/assistant/reports/{rid}/read").status_code == 404


def test_signed_out_sees_no_report(no_email) -> None:
    create()
    rid = assistant_report("consolidated")
    client.cookies.clear()
    assert client.get(f"/assistant/reports/{rid}").status_code == 401


def test_the_secretary_opening_it_does_not_count_as_the_chair_reading_it(no_email) -> None:
    create()
    rid = assistant_report("consolidated")
    db = get_sessionmaker()()
    try:
        before = db.query(AuditLog).filter(AuditLog.action == "assistant_report.read").count()
    finally:
        db.close()
    out = as_("sec").post(f"/assistant/reports/{rid}/read")
    assert out.status_code == 200 and out.json()["status"] == "submitted"
    assert out.json()["can_edit"] is False
    db = get_sessionmaker()()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "assistant_report.read").count() == before
    finally:
        db.close()
    assert as_("coo").get(f"/assistant/reports/{rid}").json()["status"] == "submitted"
