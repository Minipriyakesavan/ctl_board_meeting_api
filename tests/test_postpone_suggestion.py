"""CR-01: a postponed agenda item from meeting N shows in meeting N+1's default suggestions.

This locks the str-key bug (live notes keys are str(id), not the integer ORM id).
Needs real Postgres at head. Uses two fresh test meetings so live DB state never interferes.
"""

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

# Two test meetings far in the future — never clash with seed data or live testing.
MTG_A_ID = "board-meeting-jun-10-2027"
MTG_A_BODY = {"title": "June 2027 Board Meeting", "meeting_date": "2027-06-10", "start_time": "13:00"}
MTG_B_ID = "board-meeting-sep-10-2027"
MTG_B_BODY = {"title": "September 2027 Board Meeting", "meeting_date": "2027-09-10", "start_time": "13:00"}

MTG_A_AGENDA = f"/scheduled-meetings/{MTG_A_ID}/agenda"
MTG_A_NOTES = f"/scheduled-meetings/{MTG_A_ID}/live-notes"


def _clean() -> None:
    db = get_sessionmaker()()
    LiveNotesRepository(db).delete(MTG_A_ID)
    MinutesApprovalRepository(db).delete(MTG_A_ID)
    AgendaRepository(db).reset(MTG_A_ID)
    AgendaRepository(db).reset(MTG_B_ID)
    db.execute(delete(Meeting).where(Meeting.id.in_([MTG_A_ID, MTG_B_ID])))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    _clean()
    # Create both meetings fresh for each test.
    as_("chair").post("/scheduled-meetings", json=MTG_A_BODY)
    as_("chair").post("/scheduled-meetings", json=MTG_B_BODY)
    yield
    _clean()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def _publish_item(title: str) -> str:
    """Add one item to meeting A's agenda, publish it, return the item key (str id)."""
    as_("chair").post(
        f"{MTG_A_AGENDA}/items",
        params={"title": title, "presenter": "C.K. Satyapriya", "minutes": 15, "item_type": "decision"},
    )
    r = as_("chair").post(f"{MTG_A_AGENDA}/publish", params={"confirmed": True})
    assert r.status_code == 200, r.text
    items = as_("chair").get(MTG_A_AGENDA).json()["items"]
    return str(items[0]["id"])


def test_postponed_item_appears_as_suggestion_on_next_meeting() -> None:
    item_key = _publish_item("Budget 2027")

    r = as_("sec").post(
        MTG_A_NOTES,
        json={"version": 0, "data": {"attendance": ["chair"], "items": {
            item_key: {"notes": "", "decisions": [], "actions": [], "outcome": "postponed", "ayes": []}
        }}},
    )
    assert r.status_code == 200, r.text

    sugg = as_("chair").get(f"/scheduled-meetings/{MTG_B_ID}/agenda/suggestions").json()
    postponed = [s for s in sugg if s.get("why") == "Postponed from the previous meeting."]
    assert len(postponed) == 1
    assert postponed[0]["title"] == "Budget 2027"
    assert postponed[0]["id"].startswith("p-")


def test_non_postponed_item_does_not_appear() -> None:
    item_key = _publish_item("CEO Report")

    as_("sec").post(
        MTG_A_NOTES,
        json={"version": 0, "data": {"attendance": ["chair"], "items": {
            item_key: {"notes": "", "decisions": [], "actions": [], "outcome": "approved", "ayes": ["chair"]}
        }}},
    )

    sugg = as_("chair").get(f"/scheduled-meetings/{MTG_B_ID}/agenda/suggestions").json()
    postponed = [s for s in sugg if s.get("why") == "Postponed from the previous meeting."]
    assert postponed == []


def test_already_on_agenda_is_not_suggested_again() -> None:
    item_key = _publish_item("Budget 2027")
    as_("sec").post(
        MTG_A_NOTES,
        json={"version": 0, "data": {"attendance": ["chair"], "items": {
            item_key: {"notes": "", "decisions": [], "actions": [], "outcome": "postponed", "ayes": []}
        }}},
    )

    # Add same title to meeting B's agenda before checking suggestions.
    as_("chair").post(
        f"/scheduled-meetings/{MTG_B_ID}/agenda/items",
        params={"title": "Budget 2027", "presenter": "C.K. Satyapriya", "minutes": 15, "item_type": "decision"},
    )

    sugg = as_("chair").get(f"/scheduled-meetings/{MTG_B_ID}/agenda/suggestions").json()
    postponed = [s for s in sugg if s.get("why") == "Postponed from the previous meeting."]
    assert postponed == []
