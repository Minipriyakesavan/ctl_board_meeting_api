"""Action items from approved minutes appear on their owner's Home (spec 06). Needs a real
Postgres at head. The meeting comes fresh from `test_meeting` (tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.demo import PERSONAS
from app.services.action_items import due_text

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def meeting_with_actions() -> None:
    as_("chair").post(
        f"{M}/agenda/items",
        params={"title": "Trustee", "presenter": "John Rose", "minutes": 5, "item_type": "decision"},
    )
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    key = str(as_("sec").get(f"{M}/live-notes").json()["items"][0]["id"])
    actions = [
        {"id": "a1", "text": "Sign the engagement letter", "owner": "chair", "due": "2026-02-05"},
        {"id": "a2", "text": "Circulate the trustee's terms", "owner": "greene", "due": None},
        {"id": "a3", "text": " ", "owner": "chair", "due": None},  # empty: ignored
    ]
    data = {"attendance": ["chair"], "items": {key: {"actions": actions}}}
    assert as_("sec").post(f"{M}/live-notes", json={"version": 0, "data": data}).status_code == 200
    as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True})
    as_("sec").post(f"/real-meetings/{JAN}/minutes-approval/send-to-chair", params={"confirmed": True})


def home_actions(persona: str) -> list[dict]:
    return [a for a in as_(persona).get("/home").json()["my_actions"] if a.get("meeting_id") == JAN]


def test_actions_appear_only_after_approval_for_their_owner() -> None:
    meeting_with_actions()
    assert home_actions("chair") == []  # minutes with the chair, not yet approved
    as_("chair").post(f"/real-meetings/{JAN}/minutes-approval/approve", params={"confirmed": True})

    chair = home_actions("chair")
    assert [(a["title"], a["meta"], a["done"]) for a in chair] == [
        (
            "Sign the engagement letter",
            "Due February 5, 2026 · From the approved January 2026 Board Meeting minutes",
            False,
        )
    ]
    assert [a["title"] for a in home_actions("greene")] == ["Circulate the trustee's terms"]
    assert home_actions("ellis") == []

    # Only the owner can mark it done.
    for persona in PERSONAS:
        if persona != "chair":
            assert as_(persona).post(f"{M}/actions/a1/done").status_code == 404
    assert as_("chair").post(f"{M}/actions/a1/done").status_code == 200
    assert as_("chair").post(f"{M}/actions/a1/done").status_code == 200  # idempotent
    assert home_actions("chair")[0]["done"] is True
    assert as_("chair").post(f"{M}/actions/nope/done").status_code == 404


def test_switch_off_hides_them(monkeypatch) -> None:
    meeting_with_actions()
    as_("chair").post(f"/real-meetings/{JAN}/minutes-approval/approve", params={"confirmed": True})
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert home_actions("chair") == []
    assert as_("chair").post(f"{M}/actions/a1/done").status_code == 404


def test_due_text() -> None:
    assert due_text(None) == "No due date"
    assert due_text("2026-02-05") == "Due February 5, 2026"


# "Action: … - owner - by date" written in the notes box (client request, 23 Dec 2026).
def test_an_action_line_in_the_notes_reaches_its_owner_after_approval() -> None:
    as_("chair").post(
        f"{M}/agenda/items",
        params={"title": "Budget", "presenter": "Ali Jamshidi", "minutes": 5, "item_type": "decision"},
    )
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    key = str(as_("sec").get(f"{M}/live-notes").json()["items"][0]["id"])
    notes = "Reviewed the budget.\nDecision: Approve it\nAction: Send the final figures - Ali - by Feb 20"
    data = {"attendance": ["chair"], "items": {key: {"notes": notes}}}
    assert as_("sec").post(f"{M}/live-notes", json={"version": 0, "data": data}).status_code == 200
    as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True})

    item = as_("chair").get(f"{M}/minutes").json()["items"][0]
    assert item["notes"] == "Reviewed the budget."
    assert item["decisions"] == ["Approve it"]
    assert item["actions"] == [
        {"text": "Send the final figures", "owner": "Ali Jamshidi", "due": "2026-02-20"}
    ]

    as_("sec").post(f"/real-meetings/{JAN}/minutes-approval/send-to-chair", params={"confirmed": True})
    assert home_actions("cfo") == []  # not before approval
    as_("chair").post(f"/real-meetings/{JAN}/minutes-approval/approve", params={"confirmed": True})
    (ali,) = home_actions("cfo")
    assert (ali["title"], ali["meta"]) == (
        "Send the final figures",
        "Due February 20, 2026 · From the approved January 2026 Board Meeting minutes",
    )
    assert as_("cfo").post(f"{M}/actions/{ali['action_id']}/done").status_code == 200
    assert home_actions("cfo")[0]["done"] is True


def notices(persona: str, words: str) -> list[str]:
    return [n["text"] for n in as_(persona).get("/me/pending").json()["notices"] if words in n["text"]]


def test_owners_hear_of_their_actions_and_the_secretary_when_one_is_done() -> None:
    # Home says "When you mark one as done, the board secretary is told" (23 Dec 2026).
    meeting_with_actions()
    assert notices("greene", "action items") == []
    as_("chair").post(f"/real-meetings/{JAN}/minutes-approval/approve", params={"confirmed": True})
    assert notices("greene", "action items") == [
        f"{PERSONAS['chair']['name']}: You have action items from the January 2026 Board Meeting minutes"
    ]
    assert notices("ellis", "action items") == []  # no action of theirs

    assert as_("chair").post(f"{M}/actions/a1/done").status_code == 200
    told = notices("sec", "finished an action item")
    assert told == [f"{PERSONAS['chair']['name']} finished an action item: Sign the engagement letter"]
    as_("chair").post(f"{M}/actions/a1/done")  # again: nobody is told twice
    assert len(notices("sec", "finished an action item")) == 1
