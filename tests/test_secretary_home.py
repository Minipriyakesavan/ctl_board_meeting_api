"""CR-01: the secretary's Home items follow the meeting through each stage (spec 07/09).
Needs real Postgres at head. Uses a fresh future meeting so live data never interferes."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.live_notes_repository import LiveNotesRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository

client = TestClient(app)
MEETING_ID = "board-meeting-apr-20-2099"
TITLE = "Secretary Home Test 2099"
BODY = {"title": TITLE, "meeting_date": "2099-04-20", "start_time": "13:00"}
BASE = f"/scheduled-meetings/{MEETING_ID}"


def _clean() -> None:
    db = get_sessionmaker()()
    LiveNotesRepository(db).delete(MEETING_ID)
    MinutesApprovalRepository(db).delete(MEETING_ID)
    AgendaRepository(db).reset(MEETING_ID)
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    _clean()
    as_("chair").post("/scheduled-meetings", json=BODY)
    yield
    _clean()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def mine(persona: str) -> list[str]:
    """This meeting's Home items for one persona (other meetings in the DB are ignored)."""
    return [a["text"] for a in as_(persona).get("/home").json()["attention"] if TITLE in a["text"]]


def test_secretary_follows_the_meeting_through_each_stage() -> None:
    # 1. Agenda still a draft: chair and secretary both get the publish-by reminder.
    assert any(t.startswith(f"Publish the {TITLE} agenda by") for t in mine("sec"))
    assert any(t.startswith(f"Publish the {TITLE} agenda by") for t in mine("chair"))
    assert not any("Publish the" in t for t in mine("ellis"))

    # 2. Published: reminder goes, "take live notes" appears.
    as_("chair").post(
        f"{BASE}/agenda/items",
        params={"title": "Budget", "presenter": "Chair", "minutes": 15, "item_type": "decision"},
    )
    assert as_("chair").post(f"{BASE}/agenda/publish", params={"confirmed": True}).status_code == 200
    items = mine("sec")
    assert not any("Publish the" in t for t in items)
    assert any(t.startswith(f"Take live notes for the {TITLE}") for t in items)

    # 3. Notes started: "carry on, and end the meeting" replaces "take live notes".
    r = as_("sec").post(f"{BASE}/live-notes", json={"version": 0, "data": {"attendance": [], "items": {}}})
    assert r.status_code == 200, r.text
    items = mine("sec")
    assert not any(t.startswith("Take live notes") for t in items)
    assert any(t.startswith(f"Live notes for the {TITLE} are open") for t in items)

    # 4. Meeting ended: "send the minutes to the chair" replaces the in-progress item.
    assert as_("sec").post(f"{BASE}/live-notes/end", params={"confirmed": True}).status_code == 200
    items = mine("sec")
    assert not any("are open" in t for t in items)
    assert f"Send the {TITLE} minutes to the chair for approval" in items

    # 5. Sent to the chair: nothing left for the secretary on this meeting.
    approval = f"/real-meetings/{MEETING_ID}/minutes-approval"
    assert as_("sec").post(f"{approval}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert mine("sec") == []

    # 6. Chair returns it: only the "returned" item, not "notes are open".
    assert as_("chair").post(f"{approval}/return", params={"reason": "Add the apologies"}).status_code == 200
    items = mine("sec")
    assert any(t.endswith("Add the apologies") for t in items)
    assert not any("are open" in t for t in items)

    # 7. A return reopens the notes: secretary ends again, then re-sends; approved = nothing left.
    assert as_("sec").post(f"{BASE}/live-notes/end", params={"confirmed": True}).status_code == 200
    assert f"Send the {TITLE} minutes to the chair for approval" in mine("sec")
    assert as_("sec").post(f"{approval}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert mine("sec") == []
    assert as_("chair").post(f"{approval}/approve", params={"confirmed": True}).status_code == 200
    assert mine("sec") == []

    # Other personas never see the secretary's items.
    for persona in ("chair", "ellis", "coo", "cfo"):
        assert not any("live notes" in t.lower() or "Send the" in t for t in mine(persona))


def test_flag_off_secretary_home_is_empty(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("sec").get("/home").json()["attention"] == []
