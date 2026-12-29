"""Fixes from the 2 December 2026 live test (bug report numbers in brackets).

Document notes kept in the database [21, 9]; returned minutes need the notes ended again [2];
past dates refused and meetings deletable [5]; quorum is a majority of voting directors and who
votes is set per person [4]; plain account messages with the first password [6]; locked
accounts can be unlocked [11]; 100 MB uploads [1]; the assistant knows the app's meetings [7].
Needs real Postgres at head.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.document_note import DocumentNote
from app.models.meeting import Meeting
from app.models.user import User
from app.routers.demo import PERSONAS
from app.services import assistant_service, reports
from app.services.live_notes import quorum

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def flag(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)


def _clean_notes() -> None:
    db = get_sessionmaker()()
    db.execute(delete(DocumentNote).where(DocumentNote.document_key.like("TEST-%")))
    db.commit()
    db.close()


# --- [21, 9] document highlights, notes and comments -------------------------------------------
def test_notes_are_kept_and_shown_to_the_right_people() -> None:
    _clean_notes()
    try:
        r = as_("ellis").post(
            "/notes",
            json={
                "file": "TEST-doc",
                "kind": "note",
                "text": "Ask about rent",
                "paragraph": 2,
                "quote": "Rent",
            },
        )
        assert r.status_code == 200 and r.json()["kind"] == "note"
        as_("ellis").post(
            "/notes", json={"file": "TEST-doc", "kind": "comment", "text": "See last year", "paragraph": 3}
        )
        as_("ellis").post(
            "/notes", json={"file": "TEST-doc", "kind": "highlight", "paragraph": 1, "quote": "Revenue up"}
        )

        mine = as_("ellis").get("/notes", params={"file": "TEST-doc"}).json()
        assert sorted(n["kind"] for n in mine) == ["comment", "highlight", "note"]
        theirs = as_("greene").get("/notes", params={"file": "TEST-doc"}).json()
        assert [n["kind"] for n in theirs] == ["comment"]  # private notes and highlights stay private

        # tapping the highlighted paragraph again removes the highlight
        assert (
            as_("ellis")
            .post("/notes", json={"file": "TEST-doc", "kind": "highlight", "paragraph": 1})
            .json()["removed"]
        )
        assert all(
            n["kind"] != "highlight" for n in as_("ellis").get("/notes", params={"file": "TEST-doc"}).json()
        )

        note_id = next(n["id"] for n in mine if n["kind"] == "note")
        assert as_("greene").post(f"/notes/{note_id}/delete").status_code == 404  # not theirs
        assert as_("ellis").post(f"/notes/{note_id}/delete").status_code == 200
    finally:
        _clean_notes()


def test_highlight_only_the_selected_words() -> None:
    _clean_notes()
    try:
        hi = {"file": "TEST-doc", "kind": "highlight", "paragraph": 0}
        ellis = as_("ellis")
        a = ellis.post("/notes", json={**hi, "start": 0, "end": 7, "quote": "Revenue"}).json()
        assert (a["start"], a["end"], a["quote"]) == (0, 7, "Revenue")
        ellis.post("/notes", json={**hi, "start": 11, "end": 13, "quote": "up"})
        assert len(ellis.get("/notes", params={"file": "TEST-doc"}).json()) == 2  # two separate marks

        # the same words again remove only that highlight
        assert ellis.post("/notes", json={**hi, "start": 0, "end": 7}).json()["removed"]
        left = ellis.get("/notes", params={"file": "TEST-doc"}).json()
        assert [(n["start"], n["end"]) for n in left] == [(11, 13)]

        # a note keeps its words too
        n = ellis.post(
            "/notes",
            json={"file": "TEST-doc", "kind": "note", "text": "Why?", "paragraph": 0, "start": 3, "end": 5},
        ).json()
        assert (n["start"], n["end"]) == (3, 5)

        # half a selection, or an empty one, is refused
        assert ellis.post("/notes", json={**hi, "start": 3}).status_code == 400
        assert ellis.post("/notes", json={**hi, "start": 5, "end": 5}).status_code == 400
    finally:
        _clean_notes()


def test_notes_need_text_and_a_known_kind() -> None:
    assert (
        as_("ellis").post("/notes", json={"file": "TEST-doc", "kind": "note", "text": "  "}).status_code
        == 400
    )
    assert (
        as_("ellis").post("/notes", json={"file": "TEST-doc", "kind": "scribble", "text": "x"}).status_code
        == 400
    )


def test_notes_signed_out() -> None:
    client.cookies.clear()
    assert client.get("/notes").status_code == 401
    assert client.post("/notes", json={"file": "TEST-doc", "kind": "note", "text": "x"}).status_code == 401
    assert client.get("/my-notes").status_code == 401


def test_my_meeting_notes_and_home_count() -> None:
    as_("ellis")
    v = client.get(f"/meetings/{JAN}/my-notes").json()["version"]
    client.post(
        f"/meetings/{JAN}/my-notes",
        json={"version": v, "data": {"general": "TEST general note", "items": {}}},
    )
    found = [m for m in client.get("/my-notes").json() if m["meeting_id"] == JAN]
    assert found and found[0]["general"] == "TEST general note"
    assert client.get("/home").json()["my_notes_summary"]["total"] >= 1


# --- [2] returned minutes: correct the notes, end again, then send -----------------------------
def test_returned_minutes_are_not_sendable_until_the_notes_end_again(monkeypatch, test_meeting) -> None:
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    as_("chair").post(
        f"{M}/agenda/items",
        params={"title": "Trustee", "presenter": "B", "minutes": 5, "item_type": "decision"},
    )
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    as_("sec").post(f"{M}/live-notes", json={"version": 0, "data": {"attendance": ["chair"]}})
    as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True})
    approval = f"/real-meetings/{JAN}/minutes-approval"
    assert as_("sec").post(f"{approval}/send-to-chair", params={"confirmed": True}).status_code == 200
    assert as_("chair").post(f"{approval}/return", params={"reason": "Add the apologies"}).status_code == 200

    view = as_("sec").get(approval).json()
    assert (view["notes_open"], view["can_send"], view["can_correct"]) == (True, False, True)
    as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True})
    view = as_("sec").get(approval).json()
    assert (view["notes_open"], view["can_send"]) == (False, True)


# --- [5] past dates refused; delete a meeting made by mistake ----------------------------------
PAST = {"title": "TEST past", "meeting_date": "2020-01-15", "start_time": "13:00"}
FUTURE_ID = "board-meeting-jun-15-2099"


def _drop(mid: str) -> None:
    db = get_sessionmaker()()
    db.execute(delete(Meeting).where(Meeting.id == mid))
    db.commit()
    db.close()


def test_past_dates_are_refused() -> None:
    r = as_("chair").post("/scheduled-meetings", json=PAST)
    assert r.status_code == 400 and "already passed" in r.json()["detail"]


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("chair", "sec")])
def test_only_chair_and_secretary_delete(persona: str) -> None:
    _drop(FUTURE_ID)
    as_("chair").post("/scheduled-meetings", json={"title": "TEST delete", "meeting_date": "2099-06-15"})
    try:
        assert (
            as_(persona).post(f"/scheduled-meetings/{FUTURE_ID}/delete", json={"confirmed": True}).status_code
            == 403
        )
    finally:
        _drop(FUTURE_ID)


def test_delete_needs_confirmation_and_removes_everything() -> None:
    _drop(FUTURE_ID)
    as_("chair").post("/scheduled-meetings", json={"title": "TEST delete", "meeting_date": "2099-06-15"})
    assert (
        as_("sec").post(f"/scheduled-meetings/{FUTURE_ID}/delete", json={"confirmed": False}).status_code
        == 400
    )
    assert (
        as_("sec").post(f"/scheduled-meetings/{FUTURE_ID}/delete", json={"confirmed": True}).status_code
        == 200
    )
    assert all(m["id"] != FUTURE_ID for m in as_("chair").get("/scheduled-meetings").json())
    assert (
        as_("sec").post(f"/scheduled-meetings/{FUTURE_ID}/delete", json={"confirmed": True}).status_code
        == 404
    )


# --- [4] quorum is a majority of the voting directors; who votes is set per person -------------
def test_quorum_is_a_majority() -> None:
    eight = [f"d{i}" for i in range(8)]
    assert quorum(eight[:4], eight)["met"] is False
    assert quorum(eight[:5], eight)["text"] == "5 of 8 voting directors present — quorum is 5 (met)"


def test_admin_sets_who_votes() -> None:
    db = get_sessionmaker()()
    before = db.get(User, "sec").votes
    db.close()
    try:
        r = as_("chair").patch("/users/sec", json={"votes": True})
        assert r.status_code == 200 and r.json()["votes"] is True
        assert as_("ellis").patch("/users/sec", json={"votes": False}).status_code in (403, 404)
    finally:
        as_("chair").patch("/users/sec", json={"votes": before})


# --- [6, 11] account messages, first password, unlock ------------------------------------------
def test_add_member_shows_first_password_when_not_emailed() -> None:
    db = get_sessionmaker()()
    db.execute(delete(User).where(User.email == "zz.bugfix@example.com"))
    db.commit()
    db.close()
    r = as_("sec").post(
        "/users", json={"name": "ZZ Bugfix", "email": "zz.bugfix@example.com", "password": "TempPass#2026"}
    )
    try:
        body = r.json()
        assert r.status_code == 201
        assert body["first_password"] == "TempPass#2026"
        assert "SMTP" not in body["email_message"] and "cannot send emails" in body["email_message"]
    finally:
        db = get_sessionmaker()()
        db.execute(delete(User).where(User.email == "zz.bugfix@example.com"))
        db.commit()
        db.close()


def test_locked_account_shows_and_unlocks() -> None:
    client.cookies.clear()
    for _ in range(5):
        client.post("/auth/login", json={"user_id": "nair", "password": "wrong"})
    view = next(u for u in as_("sec").get("/users").json() if u["id"] == "nair")
    if view["email"]:  # people with an email sign in with it; lock them through the email instead
        client.cookies.clear()
        for _ in range(5):
            client.post("/auth/login", json={"email": view["email"], "password": "wrong"})
        view = next(u for u in as_("sec").get("/users").json() if u["id"] == "nair")
    assert view["locked_until"]
    assert as_("ellis").post("/users/nair/unlock").status_code in (403, 404)
    assert as_("sec").post("/users/nair/unlock").json()["locked_until"] is None


# --- [1] real board files up to 100 MB ---------------------------------------------------------
def test_upload_limit_fits_real_board_packs() -> None:
    assert reports.MAX_UPLOAD_BYTES >= 91 * 1024 * 1024


# --- [7] the assistant knows the app's meetings -------------------------------------------------
def test_calendar_context_for_next_meeting_questions(monkeypatch, test_meeting) -> None:
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    db = get_sessionmaker()()
    try:
        hit = assistant_service._calendar_hit(db, "When is the next board meeting?")
        assert hit and "January 2026 Board Meeting" in hit[0].content
        assert hit[0].document_id == -1
        assert assistant_service._calendar_hit(db, "What did the CFO report in July 2025?") == []
    finally:
        db.close()


def test_calendar_is_only_for_meetings_still_to_come() -> None:
    ask = assistant_service._about_coming_meetings
    assert ask("When is the next board meeting and what is on its agenda?")
    assert ask("Where is the dinner after the upcoming meeting?")
    assert not ask("What was on the agenda for the August 2026 meeting?")
    assert not ask("What did the board decide about future investments?")


def test_approved_meetings_cannot_be_changed_or_deleted(monkeypatch, test_meeting) -> None:
    from app.repositories.minutes_approval_repository import MinutesApprovalRepository

    db = get_sessionmaker()()
    MinutesApprovalRepository(db).save(JAN, "approved", None, "chair")
    db.close()
    body = {"title": "Renamed", "meeting_date": "2026-01-29", "start_time": "13:00"}
    assert as_("chair").patch(M, json=body).status_code == 409
    assert as_("chair").post(f"{M}/delete", json={"confirmed": True}).status_code == 409


def test_new_admin_endpoints_signed_out() -> None:
    client.cookies.clear()
    assert client.post("/users/nair/unlock").status_code == 401
    assert client.post(f"{M}/delete", json={"confirmed": True}).status_code == 401
