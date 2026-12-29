"""Live notes + minutes from notes on a scheduled meeting (spec 06 CR-01). Needs a real Postgres
at head. The meeting comes fresh from the `test_meeting` fixture (tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import get_sessionmaker
from app.main import app
from app.models.audit import AuditLog
from app.routers.demo import PERSONAS

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"
NOTES = f"{M}/live-notes"
APPROVAL = f"/real-meetings/{JAN}/minutes-approval"


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def publish(*titles: str) -> list[str]:
    for t in titles:
        as_("chair").post(
            f"{M}/agenda/items",
            params={"title": t, "presenter": "C.K. Satyapriya", "minutes": 15, "item_type": "decision"},
        )
    assert as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True}).status_code == 200
    return [str(i["id"]) for i in as_("chair").get(f"{M}/agenda").json()["items"]]


def save(version: int, data: dict) -> int:
    r = as_("sec").post(NOTES, json={"version": version, "data": data})
    assert r.status_code == 200, r.text
    return int(r.json()["version"])


def test_notes_need_a_published_agenda() -> None:
    assert as_("sec").get(NOTES).status_code == 409


def test_full_meeting_journey() -> None:
    db = get_sessionmaker()()
    start_id = db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))
    db.close()
    trustee, budget = publish("Engagement of Transaction Trustee", "Budget 2026")

    notes = as_("sec").get(NOTES).json()
    assert [s["title"] for s in notes["items"]] == ["Engagement of Transaction Trustee", "Budget 2026"]
    assert notes["items"][0]["start_time"] == "1:00 PM"
    assert notes["version"] == 0
    as_("sec").get(NOTES)  # opening again doesn't audit "started" twice

    v = save(0, {"attendance": ["chair", "ellis", "nair"], "items": {trustee: {"notes": "Discussed."}}})
    v = save(
        v,
        {
            "attendance": ["chair", "ellis", "nair", "sec"],
            "items": {
                trustee: {
                    "notes": "Discussed the trustee.",
                    "decisions": [{"id": "d1", "text": "Retain Stephen C. James."}],
                    "actions": [
                        {"id": "a1", "text": "Sign the letter", "owner": "chair", "due": "2026-02-05"}
                    ],
                }
            },
        },
    )
    # The same notes on a second device, based on the old version: refused, nothing overwritten.
    stale = as_("sec").post(NOTES, json={"version": 1, "data": {"attendance": []}})
    assert stale.status_code == 409
    assert "changed on another device" in stale.json()["detail"]

    # Minutes don't exist yet; status for the chair shows the meeting is running.
    assert as_("chair").get(f"{M}/minutes").status_code == 404
    assert as_("chair").get(f"{NOTES}/status").json()["ended"] is False

    assert as_("sec").post(f"{NOTES}/end", params={"confirmed": False}).status_code == 400
    assert as_("sec").post(f"{NOTES}/end", params={"confirmed": True}).status_code == 200
    assert as_("sec").post(NOTES, json={"version": v, "data": {}}).status_code == 409  # locked

    minutes = as_("chair").get(f"{M}/minutes").json()
    assert minutes["apologies"] == ["John Rose", "Divya Gautam"]
    assert minutes["items"][0]["decisions"] == ["Retain Stephen C. James."]
    assert minutes["items"][0]["actions"][0]["owner"] == "C.K. Satyapriya"
    assert as_("ellis").get(f"{M}/minutes").status_code == 404  # board waits for approval
    assert as_("ellis").get(f"/real-meetings/{JAN}").json()["status"] == "Minutes awaiting approval"

    # Chair can undo "End meeting" while the minutes are still a draft.
    assert as_("chair").get(f"{NOTES}/status").json()["can_undo_end"] is True
    assert as_("chair").post(f"{NOTES}/undo-end").status_code == 200
    assert (
        as_("sec").post(NOTES, json={"version": v, "data": as_("sec").get(NOTES).json()["data"]}).status_code
        == 200
    )
    as_("sec").post(f"{NOTES}/end", params={"confirmed": True})

    # Minutes approval: send -> return (reopens notes) -> correct -> end -> send -> approve.
    assert as_("sec").post(f"{APPROVAL}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert as_("chair").post(f"{NOTES}/undo-end").status_code == 409  # already sent
    assert as_("chair").post(f"{APPROVAL}/return", params={"reason": "Add the apologies"}).status_code == 200
    assert as_("sec").get(f"{NOTES}/status").json()["ended"] is False
    current = as_("sec").get(NOTES).json()
    assert (
        as_("sec").post(f"{APPROVAL}/send-to-chair", params={"confirmed": True}).status_code == 409
    )  # end first
    save(
        current["version"],
        {**current["data"], "items": {**current["data"]["items"], budget: {"notes": "Agreed."}}},
    )
    as_("sec").post(f"{NOTES}/end", params={"confirmed": True})
    assert as_("sec").post(f"{APPROVAL}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert as_("chair").post(f"{APPROVAL}/approve", params={"confirmed": True}).status_code == 200

    approved = as_("ellis").get(f"{M}/minutes").json()  # board can read them now
    assert approved["status"] == "approved"
    assert approved["items"][1]["notes"] == "Agreed."
    assert as_("ellis").get(f"/real-meetings/{JAN}").json()["status"] == "Minutes approved"

    db = get_sessionmaker()()
    sentences = [
        r.sentence
        for r in db.query(AuditLog)
        .filter(AuditLog.target == JAN, AuditLog.id > start_id)
        .order_by(AuditLog.id)
        if not r.action.startswith("agenda.")
    ]
    db.close()
    assert sentences == [
        "Jessica Donley started taking notes for the January 2026 Board Meeting",
        "Jessica Donley marked C.K. Satyapriya present at the January 2026 Board Meeting",
        "Jessica Donley marked Bob Grote present at the January 2026 Board Meeting",
        "Jessica Donley marked Judy Huang present at the January 2026 Board Meeting",
        "Jessica Donley marked Jessica Donley present at the January 2026 Board Meeting",
        'Jessica Donley recorded a decision on "Engagement of Transaction Trustee" at the '
        "January 2026 Board Meeting",
        'Jessica Donley recorded an action item on "Engagement of Transaction Trustee" at the '
        "January 2026 Board Meeting",
        "Jessica Donley ended the January 2026 Board Meeting",
        "C.K. Satyapriya reopened the notes for the January 2026 Board Meeting",
        "Jessica Donley ended the January 2026 Board Meeting",
        "Jessica Donley sent the January 2026 Board Meeting minutes to the chair for approval",
        "C.K. Satyapriya returned the January 2026 Board Meeting minutes: Add the apologies",
        "Jessica Donley ended the January 2026 Board Meeting",
        "Jessica Donley sent the January 2026 Board Meeting minutes to the chair for approval",
        "C.K. Satyapriya approved the January 2026 Board Meeting minutes",
    ]


def test_republish_keeps_notes_on_removed_items() -> None:
    first, second = publish("Item A", "Item B")
    save(0, {"items": {second: {"notes": "Notes on B"}}})
    as_("chair").post(f"{M}/agenda/items/{second}/delete")
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    notes = as_("sec").get(NOTES).json()
    assert [s["title"] for s in notes["items"]] == ["Item A"]
    assert notes["removed"] == [{"key": second, "title": "Item B"}]
    assert notes["data"]["items"][second]["notes"] == "Notes on B"
    # Saving still works with the removed item's notes in it.
    save(1, notes["data"])


# "Go back and edit the notes" on the minutes (client request, 23 Dec 2026).
def test_the_note_taker_reopens_the_notes_until_the_minutes_go_to_the_chair() -> None:
    (item,) = publish("Item A")
    v = save(0, {"attendance": ["chair"], "items": {item: {"notes": "First go."}}})
    assert as_("sec").post(f"{NOTES}/reopen").status_code == 409  # not ended yet: already open
    assert as_("sec").get(f"{NOTES}/status").json()["can_reopen"] is False
    as_("sec").post(f"{NOTES}/end", params={"confirmed": True})
    assert as_("sec").get(f"{NOTES}/status").json()["can_reopen"] is True
    assert as_("chair").get(f"{NOTES}/status").json()["can_reopen"] is False  # the chair has Undo

    assert as_("sec").post(f"{NOTES}/reopen").status_code == 200
    assert as_("sec").get(f"{NOTES}/status").json()["ended"] is False
    save(v, {"attendance": ["chair"], "items": {item: {"notes": "Second go."}}})  # open again
    as_("sec").post(f"{NOTES}/end", params={"confirmed": True})
    assert as_("chair").get(f"{M}/minutes").json()["items"][0]["notes"] == "Second go."

    db = get_sessionmaker()()
    said = db.scalars(select(AuditLog.sentence).where(AuditLog.action == "notes.reopen")).all()
    db.close()
    assert any("reopened the notes" in x and "to make changes" in x for x in said)

    # Sent to the chair: no going back from here (the chair returns them instead).
    assert as_("sec").post(f"{APPROVAL}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert as_("sec").get(f"{NOTES}/status").json()["can_reopen"] is False
    r = as_("sec").post(f"{NOTES}/reopen")
    assert r.status_code == 409 and "Ask the chair to return them" in r.json()["detail"]


def test_reopen_is_not_found_with_the_board_cycle_off(monkeypatch) -> None:
    publish("Item A")
    save(0, {"attendance": []})
    as_("sec").post(f"{NOTES}/end", params={"confirmed": True})
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("sec").post(f"{NOTES}/reopen").status_code == 404


def test_unknown_item_in_notes_is_refused() -> None:
    publish("Item A")
    assert as_("sec").post(NOTES, json={"version": 0, "data": {"items": {"99999": {}}}}).status_code == 400


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p != "sec"])
def test_only_the_secretary_reads_or_writes_notes(persona) -> None:
    publish("Item A")
    me = as_(persona)
    assert me.get(NOTES).status_code == 404
    assert me.post(NOTES, json={"version": 0, "data": {}}).status_code == 404
    assert me.post(f"{NOTES}/end", params={"confirmed": True}).status_code == 404
    assert me.post(f"{NOTES}/reopen").status_code == 404  # only the note-taker goes back
    if persona != "chair":
        assert me.post(f"{NOTES}/undo-end").status_code == 404
        assert me.get(f"{NOTES}/status").status_code == 404


# --- "Polish with the assistant" on the notes box (client request, 17 Dec 2026) --------------------
class _Polisher:
    def __init__(self, reply: str = "The board discussed the trustee and agreed to proceed.") -> None:
        self.reply, self.seen = reply, []

    def complete(self, messages, schema=None):
        self.seen.append(messages)
        return self.reply


def test_the_note_taker_gets_polished_text_back_to_check(monkeypatch) -> None:
    publish("Budget 2026")
    llm = _Polisher()
    monkeypatch.setattr("app.routers.live_notes.get_llm_client", lambda **_: llm)
    r = as_("sec").post(f"{NOTES}/polish", json={"text": "discused trustee, agreed go ahead"})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "The board discussed the trustee and agreed to proceed."}
    assert "discused trustee, agreed go ahead" in llm.seen[0][-1]["content"]
    assert "Never add a title or heading" in llm.seen[0][0]["content"]
    # Nothing is saved: the secretary chooses "Use this" and the notes save as usual.
    assert as_("sec").get(NOTES).json()["version"] == 0


def test_describe_your_change_writes_from_the_item_and_the_notes(monkeypatch) -> None:
    (budget,) = publish("Budget 2026")
    llm = _Polisher("## Points\n- The board approved the budget of [amount].")
    monkeypatch.setattr("app.routers.live_notes.get_llm_client", lambda **_: llm)
    empty = {"text": " ", "instruction": "write up this item", "item_key": budget}
    nothing = as_("sec").post(f"{NOTES}/polish", json=empty)
    assert nothing.status_code == 400
    assert "Type a few points" in nothing.json()["detail"]
    assert llm.seen == []  # the assistant is not asked with no notes
    body = {"text": "budget approved", "instruction": "write up this item", "item_key": budget}
    r = as_("sec").post(f"{NOTES}/polish", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "## Points\n- The board approved the budget of [amount]."  # kept
    system, user = llm.seen[0]
    assert "never invent" in system["content"]
    assert "background only" in system["content"]
    assert "write up this item" in user["content"]
    assert "Budget 2026, presented by C.K. Satyapriya, type: decision, 15 minutes" in user["content"]
    too_long = {"text": "x", "instruction": "y" * 1001, "item_key": budget}
    assert as_("sec").post(f"{NOTES}/polish", json=too_long).status_code == 400


@pytest.mark.parametrize("persona", sorted(set(PERSONAS) - {"sec"}))
def test_only_the_note_taker_may_polish(monkeypatch, persona) -> None:
    publish("Budget 2026")
    monkeypatch.setattr("app.routers.live_notes.get_llm_client", lambda **_: _Polisher())
    assert as_(persona).post(f"{NOTES}/polish", json={"text": "x"}).status_code in (403, 404)


def test_polish_needs_text_and_says_when_the_assistant_is_down(monkeypatch) -> None:
    from app.ai.llm_client import LLMError

    publish("Budget 2026")

    class _Down:
        def complete(self, messages, schema=None):
            raise LLMError("down")

    monkeypatch.setattr("app.routers.live_notes.get_llm_client", lambda **_: _Down())
    assert as_("sec").post(f"{NOTES}/polish", json={"text": "   "}).status_code == 400
    down = as_("sec").post(f"{NOTES}/polish", json={"text": "notes"})
    assert down.status_code == 503
    assert "Your notes are unchanged" in down.json()["detail"]


def test_polish_is_hidden_with_the_board_cycle_off(monkeypatch) -> None:
    publish("Budget 2026")
    monkeypatch.setattr("app.routers.live_notes.get_llm_client", lambda **_: _Polisher())
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("sec").post(f"{NOTES}/polish", json={"text": "notes"}).status_code == 404


def test_na_is_an_outcome() -> None:
    (budget,) = publish("Budget 2026")
    save(0, {"attendance": [], "items": {budget: {"notes": "", "outcome": "na"}}})
    assert as_("sec").get(NOTES).json()["data"]["items"][budget]["outcome"] == "na"


def test_polish_drops_a_heading_the_notes_did_not_have() -> None:
    from app.services.live_notes import drop_added_headings

    assert drop_added_headings("agreed to wait", "## Budget\n\nThe board agreed to wait.") == (
        "The board agreed to wait."
    )
    kept = "## Budget\nThe board agreed to wait."
    assert drop_added_headings("## Budget\nagreed to wait", kept) == kept
    assert drop_added_headings("x", "**Bold** stays\n- list stays") == "**Bold** stays\n- list stays"
    # A bold title line the notes did not have (gemma3 did this) goes too.
    assert drop_added_headings("dates agreed", "**Board Meeting Notes**\n- Dates agreed.") == (
        "- Dates agreed."
    )


def test_describe_drops_only_a_repeated_item_title() -> None:
    from app.services.live_notes import drop_added_title

    assert drop_added_title("x", "## Budget 2026\n1. Agreed.", "Budget 2026") == "1. Agreed."
    assert drop_added_title("x", "## Decisions\n1. Agreed.", "Budget 2026") == "## Decisions\n1. Agreed."
