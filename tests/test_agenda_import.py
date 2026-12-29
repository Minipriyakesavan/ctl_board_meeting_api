"""The chair uploads the agenda file and its items are added after a preview.

Parser: both real agenda styles (one paragraph per item; a numbered .doc list that wraps).
Router: chair and secretary can import; everyone else 404; flag off 404; wrong type 400;
a file with no items 422; the preview adds nothing; adding writes the ticked items in order.
Needs real Postgres at head (router tests).
"""

import io
import os

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.routers.demo import PERSONAS
from app.services.agenda_import import parse_agenda

PARAGRAPHS = """Agenda for November 18, 2026 starting at 1 PM

Approval of the Agenda – 5 minutes

Status of the Company – Hassan Zahran – 15 Minutes

Presentation of Financial Status until September 30, 2025 – Ali Jamshidi 15 Minutes

Compensation Strategies – Benefits and Incentives – impact on capital strategy – 30 Mins.

------Break (2:45 – 2:55)

Executive session with Hassan

Meeting to end by 5 PM.

Dinner arranged by Jessica"""

NUMBERED = """May 13 2026 Board meeting beginning at 1:00 PM

Agenda:

     1. Approval of the Agenda - 5 minutes
     2.  Presentation by John Troyer of Ciuni & Panichi of the draft
        financial Statement for FY2025 (1 hour)
   ---- Break --- (2: 25 to 2:30)
     3. Discussion on incorporating AI into various services lines - 1.5
        hours
   Board Meeting to end by 5 PM"""


def test_paragraph_agenda() -> None:
    items = parse_agenda(PARAGRAPHS)
    assert [(i["title"], i["presenter"], i["minutes"], i["type"]) for i in items] == [
        ("Approval of the Agenda", "To be confirmed", 5, "decision"),
        ("Status of the Company", "Hassan Zahran", 15, "report"),
        ("Presentation of Financial Status until September 30, 2025", "Ali Jamshidi", 15, "report"),
        (
            "Compensation Strategies – Benefits and Incentives – impact on capital strategy",
            "To be confirmed",
            30,
            "discussion",
        ),
        ("Executive session with Hassan", "To be confirmed", 10, "discussion"),
    ]
    assert items[-1]["minutes_given"] is False  # no time on the line: the preview says so


def test_numbered_agenda_joins_wrapped_lines() -> None:
    items = parse_agenda(NUMBERED)
    assert [(i["title"], i["minutes"]) for i in items] == [
        ("Approval of the Agenda", 5),
        ("Presentation by John Troyer of Ciuni & Panichi of the draft financial Statement for FY2025", 60),
        ("Discussion on incorporating AI into various services lines", 90),
    ]


# --- router -----------------------------------------------------------------

client = TestClient(app)
MEETING_ID = "board-meeting-apr-20-2099"
AGENDA = f"/scheduled-meetings/{MEETING_ID}/agenda"


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))
    db.commit()
    db.close()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    _clean()
    as_("chair").post(
        "/scheduled-meetings",
        json={"title": "April 2099 Board Meeting", "meeting_date": "2099-04-20", "start_time": "13:00"},
    )
    yield
    _clean()


def _docx(text: str = PARAGRAPHS, name: str = "Agenda for April 20 2099.docx") -> dict:
    doc = Document()
    for line in text.split("\n\n"):
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return {"file": (name, buf.getvalue(), "application/octet-stream")}


def test_chair_imports_then_adds_ticked_items() -> None:
    r = as_("chair").post(f"{AGENDA}/import", files=_docx())
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["file"]["name"] == "Agenda for April 20 2099.docx"
    assert len(preview["items"]) == 5
    assert as_("chair").get(AGENDA).json()["items"] == []  # the preview adds nothing

    ticked = [i for i in preview["items"] if i["presenter"] != "To be confirmed"]
    r = as_("chair").post(f"{AGENDA}/import/add", json={"items": ticked, "source": preview["file"]["name"]})
    assert r.json() == {"added": 2}
    agenda = as_("chair").get(AGENDA).json()
    assert [i["title"] for i in agenda["items"]] == [i["title"] for i in ticked]
    assert any(f["name"] == "Agenda for April 20 2099.docx" for f in agenda["chair_files"])


def test_published_meeting_shows_time_once() -> None:
    item = {"title": "Status of the Company", "presenter": "Hassan Zahran", "minutes": 15, "type": "report"}
    as_("chair").post(f"{AGENDA}/import/add", json={"items": [item]})
    as_("chair").post(f"{AGENDA}/publish?confirmed=true")
    m = as_("ellis").get(f"/real-meetings/{MEETING_ID}").json()
    assert m["when"] == "Monday, April 20, 2099"
    assert m["time_range"] == "1:00 PM – 1:15 PM"


def test_secretary_can_import() -> None:
    assert as_("sec").post(f"{AGENDA}/import", files=_docx()).status_code == 200


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("chair", "sec")])
def test_others_cannot_import_or_add(persona: str) -> None:
    assert as_(persona).post(f"{AGENDA}/import", files=_docx()).status_code == 404
    item = {"title": "X", "presenter": "Y", "minutes": 5, "type": "discussion"}
    assert as_(persona).post(f"{AGENDA}/import/add", json={"items": [item]}).status_code == 404


def test_flag_off_is_404() -> None:
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert as_("chair").post(f"{AGENDA}/import", files=_docx()).status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


def test_wrong_type_and_empty_agenda() -> None:
    r = as_("chair").post(f"{AGENDA}/import", files={"file": ("agenda.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = as_("chair").post(f"{AGENDA}/import", files=_docx("Agenda for April 20\n\nMeeting to end by 5 PM."))
    assert r.status_code == 422
    assert as_("chair").get(AGENDA).json()["chair_files"] == []  # nothing kept


def test_add_checks_each_item() -> None:
    bad = {"title": "X", "presenter": "Y", "minutes": 500, "type": "discussion"}
    assert as_("chair").post(f"{AGENDA}/import/add", json={"items": [bad]}).status_code == 400
    assert as_("chair").post(f"{AGENDA}/import/add", json={"items": []}).status_code == 400
