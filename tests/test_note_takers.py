"""The secretary (or chair) hands a meeting's note-taking to someone else, e.g. while on leave.
Needs real Postgres at head; the meeting comes fresh from the `test_meeting` fixture.

Who may do what: only the secretary and chair assign (everyone else 403); only the current
note-taker reads, saves and ends the notes; the previous taker is told who has them (403); flag
off 404; signed out 401."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import get_sessionmaker
from app.main import app
from app.models.audit import AuditLog
from app.models.message import Message, MessageRecipient
from app.routers.demo import PERSONAS
from app.services import attention

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"
NOTES = f"{M}/live-notes"
TAKER = f"{M}/note-taker"
OTHERS = [p for p in PERSONAS if p not in ("chair", "sec")]


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def publish() -> str:
    as_("chair").post(
        f"{M}/agenda/items",
        params={
            "title": "Budget 2026",
            "presenter": "C.K. Satyapriya",
            "minutes": 15,
            "item_type": "decision",
        },
    )
    assert as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True}).status_code == 200
    return str(as_("chair").get(f"{M}/agenda").json()["items"][0]["id"])


def assign(user_id: str | None, by: str = "sec"):
    return as_(by).post(TAKER, json={"user_id": user_id})


def notices_to(user_id: str) -> list[str]:
    db = get_sessionmaker()()
    try:
        q = (
            select(Message.subject)
            .join(MessageRecipient, MessageRecipient.message_id == Message.id)
            .where(MessageRecipient.user_id == user_id, Message.meeting_id == JAN)
        )
        return list(db.execute(q).scalars())
    finally:
        db.close()


def home(user_id: str) -> list[str]:
    db = get_sessionmaker()()
    try:
        return [c["text"] for c in attention.collect(db, user_id)]
    finally:
        db.close()


def test_the_secretary_hands_the_notes_to_a_member_who_takes_them_and_submits() -> None:
    item = publish()
    # Before: the secretary takes the notes; everyone sees who.
    assert as_("greene").get(TAKER).json()["note_taker"]["id"] == "sec"
    out = assign("ellis").json()
    assert (out["note_taker"]["name"], out["assigned"], out["assigned_by"]) == (
        "Bob Grote",
        True,
        "Jessica Donley",
    )
    assert as_("greene").get(TAKER).json()["note_taker"]["id"] == "ellis"  # shown on the meeting page
    assert any("You are taking the notes" in s for s in notices_to("ellis"))
    assert any("You are taking the notes" in t for t in home("ellis"))
    assert not any("Take live notes" in t for t in home("sec"))  # it is Bob's job now

    # Bob takes the notes; the secretary no longer can (and is told why).
    status = as_("ellis").get(f"{NOTES}/status").json()
    assert status["can_take_notes"] and not status["can_assign"]
    notes = as_("ellis").get(NOTES).json()
    r = as_("ellis").post(
        NOTES,
        json={
            "version": notes["version"],
            "data": {"attendance": ["chair"], "items": {item: {"notes": "Bob's notes."}}},
        },
    )
    assert r.status_code == 200, r.text
    r = as_("sec").get(NOTES)
    assert r.status_code == 403 and "takes the notes again" in r.json()["detail"]
    assert as_("greene").get(NOTES).status_code == 403

    # Ending the meeting sends the draft minutes to the secretary.
    assert as_("ellis").post(f"{NOTES}/end", params={"confirmed": True}).status_code == 200
    assert any("Draft minutes ready" in s for s in notices_to("sec"))
    assert (
        as_("ellis").get(f"{M}/minutes").json()["items"][0]["notes"] == "Bob's notes."
    )  # can read his draft
    assert as_("greene").get(f"{M}/minutes").status_code == 404
    assert as_("sec").get(f"{M}/minutes").status_code == 200
    assert not any("You are taking the notes" in t for t in home("ellis"))
    # Locked now: no more handing over (until the chair reopens the notes).
    assert assign("nair").status_code == 409
    assert as_("chair").post(f"{NOTES}/undo-end").status_code == 200
    assert assign("nair").status_code == 200


def test_reassigning_keeps_the_notes_and_tells_both() -> None:
    db = get_sessionmaker()()
    start = db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))
    db.close()
    item = publish()
    assign("ellis")
    v = as_("ellis").get(NOTES).json()["version"]
    as_("ellis").post(
        NOTES, json={"version": v, "data": {"attendance": [], "items": {item: {"notes": "Kept."}}}}
    )

    assert assign("nair", by="chair").status_code == 200  # the chair can do it while the secretary is away
    assert any("handed over" in s for s in notices_to("ellis"))
    assert any("You are taking the notes" in s for s in notices_to("nair"))
    # Nothing lost: the new taker carries on from the same notes and version.
    notes = as_("nair").get(NOTES).json()
    assert notes["data"]["items"][item]["notes"] == "Kept." and notes["version"] == v + 1
    # The previous taker's open page: a clear sentence, and no overwriting.
    r = as_("ellis").post(NOTES, json={"version": v + 1, "data": {"attendance": [], "items": {}}})
    assert r.status_code == 403 and "Judy Huang" in r.json()["detail"]
    assert as_("ellis").post(f"{NOTES}/end", params={"confirmed": True}).status_code == 403
    assert as_("nair").get(NOTES).json()["data"]["items"][item]["notes"] == "Kept."

    # The secretary takes it back herself.
    out = assign(None).json()
    assert (out["note_taker"]["id"], out["assigned"]) == ("sec", False)
    assert as_("sec").get(NOTES).json()["data"]["items"][item]["notes"] == "Kept."
    assert as_("nair").get(NOTES).status_code == 404

    db = get_sessionmaker()()
    try:
        said = list(
            db.execute(
                select(AuditLog.sentence)
                .where(AuditLog.action == "notes.assign", AuditLog.target == JAN, AuditLog.id > start)
                .order_by(AuditLog.id)
            ).scalars()
        )
    finally:
        db.close()
    assert (
        "Jessica Donley gave the note-taking for the" in said[0]
        and "to Bob Grote (it was Jessica Donley)" in said[0]
    )
    assert len(said) == 3 and said[2].endswith(
        "took the note-taking for the January 2026 Board Meeting back from Judy Huang"
    )


def test_only_active_people_can_be_given_the_notes(monkeypatch) -> None:
    publish()
    assert assign("nobody").status_code == 400
    people = {k: dict(v) for k, v in PERSONAS.items()}
    people["abbott"]["active"] = False
    monkeypatch.setattr("app.routers.live_notes.PERSONAS", people)
    assert assign("abbott").status_code == 400
    assert assign("sec").json()["assigned"] is False  # no change, no error


@pytest.mark.parametrize("persona", OTHERS)
def test_only_the_secretary_or_chair_assign(persona: str) -> None:
    publish()
    assert assign("ellis", by=persona).status_code == 403
    assert as_(persona).get(f"{NOTES}/status").status_code == 404  # not their notes either


def test_signed_out_and_flag_off(monkeypatch) -> None:
    client.cookies.clear()
    assert client.get(TAKER).status_code == 401
    assert client.post(TAKER, json={"user_id": "ellis"}).status_code == 401
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("sec").get(TAKER).status_code == 404
    assert assign("ellis").status_code == 404


APPROVAL = f"/real-meetings/{JAN}/minutes-approval"


def hand_over_and_end() -> None:
    publish()
    assign("ellis")
    v = as_("ellis").get(NOTES).json()["version"]
    as_("ellis").post(NOTES, json={"version": v, "data": {"attendance": ["chair"], "items": {}}})
    assert as_("ellis").post(f"{NOTES}/end", params={"confirmed": True}).status_code == 200


def test_the_chair_is_told_and_can_approve_directly_when_someone_else_took_the_notes() -> None:
    hand_over_and_end()
    assert any("Draft minutes ready" in s for s in notices_to("chair"))
    view = as_("chair").get(APPROVAL).json()
    assert view["status"] == "draft" and view["can_approve"] and not view["can_return"]
    assert view["note_taker_name"] == "Bob Grote"
    assert as_("sec").get(APPROVAL).json()["can_send"]  # the secretary's normal route still works
    assert as_("chair").post(f"{APPROVAL}/approve", params={"confirmed": False}).status_code == 400
    assert as_("chair").post(f"{APPROVAL}/approve", params={"confirmed": True}).json()["status"] == "approved"
    db = get_sessionmaker()()
    try:
        said = db.scalar(
            select(AuditLog.sentence)
            .where(AuditLog.action == "minutes.approve", AuditLog.target == JAN)
            .order_by(AuditLog.id.desc())
        )
    finally:
        db.close()
    assert said and "directly (Bob Grote took the notes" in said


def test_without_a_handover_the_chair_still_waits_for_the_secretary() -> None:
    publish()
    v = as_("sec").get(NOTES).json()["version"]
    as_("sec").post(NOTES, json={"version": v, "data": {"attendance": ["chair"], "items": {}}})
    assert as_("sec").post(f"{NOTES}/end", params={"confirmed": True}).status_code == 200
    assert not as_("chair").get(APPROVAL).json()["can_approve"]
    assert as_("chair").post(f"{APPROVAL}/approve", params={"confirmed": True}).status_code == 409


@pytest.mark.parametrize("persona", OTHERS)
def test_only_the_chair_approves_directly(persona: str) -> None:
    hand_over_and_end()
    r = as_(persona).post(f"{APPROVAL}/approve", params={"confirmed": False})
    assert r.status_code == 404  # not 400: the action isn't revealed


def test_a_return_goes_to_the_person_who_took_the_notes() -> None:
    hand_over_and_end()
    assert as_("sec").post(f"{APPROVAL}/send-to-chair", params={"confirmed": True}).status_code == 200
    r = as_("chair").post(f"{APPROVAL}/return", params={"reason": "Add the apologies"})
    assert r.status_code == 200
    assert any("Minutes returned" in s for s in notices_to("ellis"))
    assert as_("ellis").get(APPROVAL).json()["can_correct"]
    assert not as_("sec").get(APPROVAL).json()["can_correct"]


def test_confirmation_is_required_with_a_real_session(monkeypatch) -> None:
    """The old check compared the session cookie to "sec"/"chair", so with a real sign-in token
    it never ran. Sign in for real and leave the box unticked."""
    hand_over_and_end()
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", "TestPass#1")  # people with no stored password
    for uid, path in (("sec", "send-to-chair"), ("chair", "approve")):
        client.cookies.clear()
        r = client.post("/auth/login", json={"user_id": uid, "password": "TestPass#1"})
        assert r.status_code == 200, r.text
        assert client.post(f"{APPROVAL}/{path}", params={"confirmed": False}).status_code == 400
