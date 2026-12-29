"""Leave & stand-in: when the board secretary can't attend, she names a board member to take the
notes. Who may: only the secretary, for themselves (everyone else 403, the chair too); the chair and
the secretary see it, the stand-in sees their own row; only the stand-in sends notes (others 403);
signed out 401; flag off 404. Needs Postgres.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.models.personal_note import PersonalNote

client = TestClient(app)
MEETING_ID = "board-meeting-jun-08-2099"
M = f"/scheduled-meetings/{MEETING_ID}"
MEETING = {"title": "June 2099 Board Meeting", "meeting_date": "2099-06-08", "start_time": "13:00"}


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(PersonalNote).where(PersonalNote.meeting_id == MEETING_ID))  # no foreign key
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))  # stand-ins, RSVPs, messages cascade
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2099-01-05")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    _clean()
    assert as_("chair").post("/scheduled-meetings", json=MEETING).status_code == 201
    yield
    _clean()


def assign(who: str, member: str, stand_in: str, confirmed: bool = True):
    body = {"member_id": member, "stand_in_id": stand_in, "confirmed": confirmed}
    return as_(who).post(f"{M}/stand-ins", json=body)


def inbox(who: str) -> list[dict]:
    return [m for m in as_(who).get("/messages").json() if m["meeting_id"] == MEETING_ID]


def test_the_secretary_names_her_stand_in_who_is_told() -> None:
    r = assign("sec", "sec", "cfo")
    assert r.status_code == 200, r.text
    row = r.json()["stand_ins"][0]
    assert (row["member_id"], row["stand_in_id"], row["can_change"]) == ("sec", "cfo", True)
    notice = inbox("cfo")[0]
    assert notice["subject"].startswith("You are standing in for")
    assert "you do not vote" in notice["body"]
    assert notice["needs_ack"] is True  # shows in the bell until acknowledged
    assert as_("cfo").get(f"{M}/stand-ins").json()["standing_in_for"] != []
    # On leave = "can't attend" in the invitation answers, and the chair sees who stands in.
    assert as_("sec").get(f"{M}/invitation").json()["mine"]["attending"] == "no"
    answers = {a["user_id"]: a for a in as_("chair").get(f"{M}/invitation").json()["answers"]}
    assert answers["sec"]["stand_in"] == answers["cfo"]["name"]


def test_only_the_secretary_sees_the_option() -> None:
    assert as_("sec").get(f"{M}/stand-ins").json()["can_use"] is True
    for who in ("chair", "ellis", "cfo"):
        assert as_(who).get(f"{M}/stand-ins").json()["can_use"] is False


def test_who_sees_the_leave() -> None:
    assign("sec", "sec", "cfo")
    assert len(as_("chair").get(f"{M}/stand-ins").json()["stand_ins"]) == 1
    assert len(as_("cfo").get(f"{M}/stand-ins").json()["stand_ins"]) == 1  # the stand-in
    assert as_("coo").get(f"{M}/stand-ins").json()["stand_ins"] == []


@pytest.mark.parametrize("who", ["chair", "cfo", "ceo", "ellis"])
def test_nobody_else_names_a_stand_in(who) -> None:
    assert assign(who, who, "cio").status_code == 403  # not even for themselves
    assert assign(who, "sec", "cio").status_code == 403
    assign("sec", "sec", "cio")
    assert as_(who).post(f"{M}/stand-ins/sec/delete").status_code == 403


def test_the_secretary_cannot_name_one_for_someone_else() -> None:
    assert assign("sec", "ellis", "cfo").status_code == 403


def test_the_rules() -> None:
    assert assign("sec", "sec", "cfo", confirmed=False).status_code == 400
    assert assign("sec", "sec", "sec").status_code == 400
    assert assign("sec", "sec", "nobody").status_code == 400
    assert assign("sec", "sec", "cfo").status_code == 200
    assert assign("sec", "sec", "ceo").status_code == 200  # changing her stand-in
    assert any(m["subject"].startswith("You no longer stand in") for m in inbox("cfo"))  # old one told


def test_coming_after_all_removes_the_stand_in() -> None:
    assign("sec", "sec", "cfo")
    as_("sec").put(f"{M}/rsvp", json={"attending": "yes", "mode": "virtual"})
    assert as_("sec").get(f"{M}/stand-ins").json()["stand_ins"] == []


def test_removing_the_stand_in_tells_them() -> None:
    assign("sec", "sec", "cfo")
    assert as_("sec").post(f"{M}/stand-ins/sec/delete").status_code == 200
    assert as_("sec").get(f"{M}/stand-ins").json()["stand_ins"] == []
    assert inbox("cfo")[0]["subject"].startswith("You no longer stand in")
    assert as_("sec").post(f"{M}/stand-ins/sec/delete").status_code == 404


def test_past_meetings_cannot_be_changed(monkeypatch) -> None:
    assign("sec", "sec", "cfo")
    monkeypatch.setenv("APP_TODAY", "2099-07-01")
    assert assign("sec", "sec", "ceo").status_code == 409
    assert as_("sec").post(f"{M}/stand-ins/sec/delete").status_code == 409


def test_the_stand_in_sends_their_notes_to_the_secretary() -> None:
    assign("sec", "sec", "cfo")
    send = {"confirmed": True}
    assert as_("cfo").post(f"{M}/stand-in/send-notes", json=send).status_code == 400  # no notes yet
    notes = {"version": 0, "data": {"general": "Budget approved 5-0.", "items": {}}}
    assert as_("cfo").post(f"/meetings/{MEETING_ID}/my-notes", json=notes).status_code == 200
    assert as_("cfo").post(f"{M}/stand-in/send-notes", json={"confirmed": False}).status_code == 400
    r = as_("cfo").post(f"{M}/stand-in/send-notes", json=send)
    assert r.status_code == 200, r.text
    got = inbox("sec")
    assert any("Budget approved 5-0." in m["body"] and m["subject"].startswith("Notes from") for m in got)
    # In the secretary's bell until she opens it from there.
    note = next(n for n in as_("sec").get("/me/pending").json()["notices"] if n.get("message_id"))
    assert note["text"].endswith(next(m for m in got if m["subject"].startswith("Notes from"))["subject"])
    assert as_("sec").post(f"/messages/{note['message_id']}/acknowledge").status_code == 200
    assert not any(
        n.get("message_id") == note["message_id"] for n in as_("sec").get("/me/pending").json()["notices"]
    )


@pytest.mark.parametrize("who", ["ellis", "ceo", "chair", "sec"])
def test_only_the_stand_in_sends_notes(who) -> None:
    assign("sec", "sec", "cfo")
    assert as_(who).post(f"{M}/stand-in/send-notes", json={"confirmed": True}).status_code == 403


ENDPOINTS = [
    ("get", f"{M}/stand-ins", {}),
    ("post", f"{M}/stand-ins", {"json": {"member_id": "sec", "stand_in_id": "cfo", "confirmed": True}}),
    ("post", f"{M}/stand-ins/sec/delete", {}),
    ("post", f"{M}/stand-in/send-notes", {"json": {"confirmed": True}}),
]


@pytest.mark.parametrize(("method", "url", "kw"), ENDPOINTS)
def test_signed_out_is_401(method, url, kw) -> None:
    client.cookies.clear()
    assert getattr(client, method)(url, **kw).status_code == 401


@pytest.mark.parametrize(("method", "url", "kw"), ENDPOINTS)
def test_flag_off_is_404(method, url, kw, monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert getattr(as_("ellis"), method)(url, **kw).status_code == 404
