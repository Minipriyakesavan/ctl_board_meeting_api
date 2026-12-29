""" "Is this agenda okay?": once the agenda is published and the invitation sent, the invited board
members answer Yes, or No with a reason. The chair and the secretary write the agenda, so they
are not asked; they see the answers. A new version asks again. Needs Postgres at head.

Who may: invited members answer (chair, secretary and the uninvited get 403); only the chair and
the secretary see the answers; signed out 401; flag off 404."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.roster import PERSONAS

client = TestClient(app)
MEETING_ID = "board-meeting-apr-07-2099"
M = f"/scheduled-meetings/{MEETING_ID}"
A = f"{M}/agenda"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))  # votes, agenda, messages cascade
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2099-01-05")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    _clean()
    body = {"title": "April 2099 Board Meeting", "meeting_date": "2099-04-07", "start_time": "13:00"}
    assert as_("chair").post("/scheduled-meetings", json=body).status_code == 201
    yield
    _clean()


def add(title: str) -> None:
    params = {"title": title, "presenter": "C.K. Satyapriya", "minutes": 15, "item_type": "decision"}
    assert as_("chair").post(f"{A}/items", params=params).status_code == 200


def publish() -> int:
    r = as_("chair").post(f"{A}/publish", params={"confirmed": True})
    assert r.status_code == 200, r.text
    return int(r.json()["version"])


def invite(user_ids: list[str] | None = None) -> None:
    body = {"note": "", "confirmed": True}
    if user_ids is not None:
        body |= {"to": "selected", "user_ids": user_ids, "external": []}
    assert as_("chair").post(f"{M}/invite", json=body).status_code == 200


def vote(who: str, answer: str, reason: str | None = None, version: int = 1, confirmed: bool = True):
    body = {"version": version, "vote": answer, "reason": reason, "confirmed": confirmed}
    return as_(who).put(f"{A}/vote", json=body)


def asked(who: str) -> list[dict]:
    return [a for a in as_(who).get("/me/pending").json()["agendas"] if a["meeting_id"] == MEETING_ID]


def test_members_are_asked_once_published_and_invited() -> None:
    add("Approve the budget")
    publish()
    assert asked("ellis") == []  # no invitation yet: nobody is asked
    assert as_("chair").get(f"{A}/vote").json()["invitation_sent"] is False
    invite()
    item = asked("ellis")[0]
    assert item["version"] == 1 and item["items"][0]["title"] == "Approve the budget"
    assert item["items"][0]["time"]
    assert asked("chair") == [] and asked("sec") == []  # they write the agenda

    assert vote("ellis", "yes").status_code == 200
    assert asked("ellis") == []
    assert as_("ellis").get(f"{A}/vote").json()["mine"] == {"vote": "yes", "reason": None}


def test_no_needs_a_reason_and_the_chair_and_secretary_are_told() -> None:
    add("Approve the budget")
    publish()
    invite()
    assert vote("cfo", "no").status_code == 400
    assert vote("cfo", "no", "   ").status_code == 400
    assert vote("cfo", "no", "Add the ESOP item", confirmed=False).status_code == 400
    assert vote("cfo", "maybe").status_code == 400
    assert vote("cfo", "no", "Add the ESOP item").status_code == 200
    for who in ("chair", "sec"):
        notes = [m for m in as_(who).get("/messages").json() if m["meeting_id"] == MEETING_ID]
        assert any("needs a change" in m["subject"] and "Add the ESOP item" in m["body"] for m in notes)
        assert any("needs a change" in n["text"] for n in as_(who).get("/me/pending").json()["notices"])


def changes_asked(who: str) -> list[str]:
    return [n["text"] for n in as_(who).get("/me/pending").json()["notices"] if "needs a change" in n["text"]]


def test_the_bell_names_the_sender_once_and_a_new_version_clears_it() -> None:
    add("Approve the budget")
    publish()
    invite()
    vote("cfo", "no", "Add the ESOP item")
    for who in ("chair", "sec"):
        (text,) = changes_asked(who)
        ali = PERSONAS["cfo"]["name"]
        assert text.startswith(f"{ali} says") and text.count(ali) == 1
    add("ESOP update")
    publish()  # the change is made: the notices leave the bell (23 Dec 2026)
    assert changes_asked("chair") == [] and changes_asked("sec") == []


def test_only_the_chair_and_secretary_see_the_answers() -> None:
    add("Approve the budget")
    publish()
    invite()
    vote("ellis", "yes")
    vote("cfo", "no", "Add the ESOP item")
    for who in ("chair", "sec"):
        res = as_(who).get(f"{A}/vote").json()["results"]
        assert (res["yes"], res["no"]) == (1, 1)
        assert res["waiting"] == len(res["rows"]) - 2
        cfo = next(r for r in res["rows"] if r["user_id"] == "cfo")
        assert cfo["reason"] == "Add the ESOP item"
    assert "results" not in as_("ellis").get(f"{A}/vote").json()


def test_a_new_version_asks_again_and_an_old_page_cannot_answer() -> None:
    add("Approve the budget")
    publish()
    invite()
    vote("ellis", "yes")
    add("ESOP update")
    assert publish() == 2
    assert asked("ellis")[0]["version"] == 2
    assert vote("ellis", "yes", version=1).status_code == 409  # a page still showing version 1
    assert vote("ellis", "yes", version=2).status_code == 200


@pytest.mark.parametrize("who", ["chair", "sec", "greene"])
def test_who_may_not_answer(who) -> None:
    add("Approve the budget")
    publish()
    invite(["ellis"])  # greene was left out
    assert vote(who, "yes").status_code == 403
    assert asked("greene") == []


def test_not_after_the_meeting(monkeypatch) -> None:
    add("Approve the budget")
    publish()
    invite()
    monkeypatch.setenv("APP_TODAY", "2099-05-01")
    assert vote("ellis", "yes").status_code == 409
    assert asked("ellis") == []


def test_signed_out_and_flag_off(monkeypatch) -> None:
    add("Approve the budget")
    publish()
    invite()
    client.cookies.clear()
    assert client.get(f"{A}/vote").status_code == 401
    assert client.put(f"{A}/vote", json={"version": 1, "vote": "yes", "confirmed": True}).status_code == 401
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("ellis").get(f"{A}/vote").status_code == 404
    assert vote("ellis", "yes").status_code == 404
