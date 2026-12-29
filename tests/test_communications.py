"""Invitations, save the date, RSVPs, change notices and the board message log.

Who may do what: chair and secretary send invitations and messages (everyone else 403);
everyone signed in downloads the calendar, answers, reads and acknowledges their own messages;
signed out 401; flag off 404. Email is a copy: with no mail server, everything still lands in
the app and each copy is recorded as not emailed. Needs real Postgres at head.
"""

import json
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.models.message import Message
from app.models.user import User
from app.routers.demo import PERSONAS
from app.services import invitations as svc

client = TestClient(app)
MEETING_ID = "board-meeting-may-18-2099"
M = f"/scheduled-meetings/{MEETING_ID}"
MEMBERS = [p for p in PERSONAS if p not in ("chair", "sec")]


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(Message).where(Message.meeting_id.is_(None), Message.subject.like("TEST %")))
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))
    db.commit()
    db.close()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


MEETING = {
    "title": "May 2099 Board Meeting",
    "meeting_date": "2099-05-18",
    "start_time": "13:00",
    "location": "New Albany office",
    "dinner_location": "The Barn",
    "dinner_time": "18:30",
}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2099-01-05")
    monkeypatch.delenv("SMTP_HOST", raising=False)  # no mail server: copies are "not emailed yet"
    _clean()
    assert as_("chair").post("/scheduled-meetings", json=MEETING).status_code == 201
    yield
    _clean()


def _invite() -> dict:
    r = as_("chair").post(f"{M}/invite", json={"note": "Lunch at noon.", "confirmed": True})
    assert r.status_code == 200, r.text
    return r.json()


# --- calendar file ----------------------------------------------------------------------------
def test_calendar_file_has_meeting_and_dinner_in_utc() -> None:
    r = as_("ellis").get(f"{M}/calendar.ics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    text = r.text
    assert "METHOD:PUBLISH" in text
    assert f"UID:{MEETING_ID}@ctl-board" in text
    assert "DTSTART:20990518T170000Z" in text  # 1 PM New York (daylight time) = 17:00 UTC
    assert "DTEND:20990518T210000Z" in text  # no agenda yet: 4 hours
    assert f"UID:{MEETING_ID}-dinner@ctl-board" in text
    assert "DTSTART:20990518T223000Z" in text  # dinner 6:30 PM
    assert "LOCATION:New Albany office" in text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", f"{M}/invitation"),
        ("put", f"{M}/rsvp"),
        ("post", f"{M}/invite"),
        ("get", "/messages"),
        ("post", "/messages"),
        ("post", "/messages/1/acknowledge"),
        ("post", "/messages/1/email-me"),
        ("get", "/messages/1/attachments/1"),
        ("get", "/me/pending"),
        ("get", "/governance/protocol"),
    ],
)
def test_signed_out_gets_401(method: str, path: str) -> None:
    client.cookies.clear()
    body = {"attending": "yes", "confirmed": True, "subject": "TEST x", "body": "y"}
    r = client.request(method.upper(), path, json=body if method != "get" else None)
    assert r.status_code == 401


def test_email_copy_only_of_your_own_messages() -> None:
    as_("chair").post("/messages", json={"subject": "TEST private", "body": "b", "confirmed": True})
    msg_id = as_("ellis").get("/messages").json()[0]["id"]
    as_("ellis").put(f"{M}/rsvp", json={"attending": "yes", "mode": "virtual"})
    own = as_("ellis").get("/messages").json()[0]  # ellis's answer confirmation
    assert own["kind"] == "rsvp"
    assert as_("greene").post(f"/messages/{own['id']}/email-me").status_code == 404
    assert msg_id != own["id"]


def test_no_answers_after_the_meeting(monkeypatch) -> None:
    monkeypatch.setenv("APP_TODAY", "2099-06-01")
    assert as_("ellis").put(f"{M}/rsvp", json={"attending": "yes"}).status_code == 409
    assert as_("chair").post(f"{M}/invite", json={"confirmed": True}).status_code == 409


def test_editing_without_dinner_fields_keeps_the_dinner() -> None:
    _invite()
    old_form = {k: v for k, v in MEETING.items() if not k.startswith("dinner")}
    as_("chair").patch(M, json=old_form)
    assert as_("ellis").get("/me/pending").json()["acknowledge"] == []
    assert as_("ellis").get(f"{M}/invitation").json()["dinner"] == "Dinner: 6:30 PM at The Barn"


def test_calendar_signed_out_and_flag_off() -> None:
    client.cookies.clear()
    assert client.get(f"{M}/calendar.ics").status_code == 401
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert as_("ellis").get(f"{M}/calendar.ics").status_code == 404
        assert as_("chair").post(f"{M}/invite", json={"confirmed": True}).status_code == 404
        assert as_("ellis").get("/messages").status_code == 404
        assert as_("ellis").get("/me/pending").status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


def test_long_lines_are_folded() -> None:
    line = "DESCRIPTION:" + "é" * 60
    folded = svc._fold(line)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line


# --- invitation, pop-up and answers -----------------------------------------------------------
def test_invitation_goes_to_everyone_else_and_shows_in_the_popup() -> None:
    assert as_("ellis").get("/me/pending").json()["invitations"] == []
    out = _invite()
    assert out["sent_to"] == len(PERSONAS) - 1
    assert "not set up" in out["summary"]

    assert len(as_("sec").get("/me/pending").json()["invitations"]) == 1  # the secretary is asked too
    pending = as_("ellis").get("/me/pending").json()["invitations"]
    assert [p["meeting_id"] for p in pending] == [MEETING_ID]
    assert pending[0]["dinner"] == "Dinner: 6:30 PM at The Barn"

    msgs = as_("ellis").get("/messages").json()
    assert msgs[0]["kind"] == "invitation"
    assert "Lunch at noon." in msgs[0]["body"]
    assert msgs[0]["mine"]["email_status"] == "not_set_up"


@pytest.mark.parametrize("persona", MEMBERS)
def test_only_chair_and_secretary_send(persona: str) -> None:
    assert as_(persona).post(f"{M}/invite", json={"confirmed": True}).status_code == 403
    r = as_(persona).post("/messages", json={"subject": "TEST x", "body": "y", "confirmed": True})
    assert r.status_code == 403


def test_secretary_can_invite_and_must_confirm() -> None:
    assert as_("sec").post(f"{M}/invite", json={"confirmed": False}).status_code == 400
    assert as_("sec").post(f"{M}/invite", json={"confirmed": True}).status_code == 200


def test_answer_meeting_and_dinner() -> None:
    _invite()
    r = as_("ellis").put(f"{M}/rsvp", json={"attending": "yes", "dinner": "no", "mode": "in_person"})
    assert r.json() == {"attending": "yes", "dinner": "no", "mode": "in_person"}
    assert as_("ellis").get("/me/pending").json()["invitations"] == []  # answered: no more pop-up

    mine = as_("ellis").get(f"{M}/invitation").json()
    assert mine["mine"]["attending"] == "yes" and "answers" not in mine
    # the member gets a confirmation in their messages; the chair's list doesn't fill with them
    assert as_("ellis").get("/messages").json()[0]["subject"] == "Your answer: May 2099 Board Meeting"
    assert all(m["kind"] != "rsvp" for m in as_("chair").get("/messages").json())

    answers = {a["user_id"]: a for a in as_("chair").get(f"{M}/invitation").json()["answers"]}
    assert (answers["ellis"]["attending"], answers["ellis"]["dinner"]) == ("yes", "no")
    assert answers["greene"]["attending"] is None


def test_answer_must_be_yes_no_or_maybe() -> None:
    assert as_("ellis").put(f"{M}/rsvp", json={"attending": "perhaps"}).status_code == 400
    assert as_("ellis").put(f"{M}/rsvp", json={"attending": "yes", "dinner": "later"}).status_code == 400


# --- changes need acknowledging ----------------------------------------------------------------
def test_date_change_after_invitation_asks_everyone_to_acknowledge() -> None:
    _invite()
    as_("chair").patch(M, json={**MEETING, "start_time": "14:00"})

    ack = as_("ellis").get("/me/pending").json()["acknowledge"]
    assert len(ack) == 1 and ack[0]["kind"] == "change"
    assert "1:00 PM" in ack[0]["body"] and "2:00 PM" in ack[0]["body"]
    assert "SEQUENCE:1" in as_("ellis").get(f"{M}/calendar.ics").text  # calendars replace the event

    assert as_("ellis").post(f"/messages/{ack[0]['id']}/acknowledge").status_code == 200
    assert as_("ellis").get("/me/pending").json()["acknowledge"] == []
    seen = next(m for m in as_("chair").get("/messages").json() if m["id"] == ack[0]["id"])
    acked = [r["name"] for r in seen["recipients"] if r["acknowledged_at"]]
    assert acked == ["Bob Grote"]


def test_dinner_change_is_a_change_but_a_title_change_is_not() -> None:
    _invite()
    as_("chair").patch(M, json={**MEETING, "title": "May 2099 Board Meeting (renamed)"})
    assert as_("ellis").get("/me/pending").json()["acknowledge"] == []
    as_("chair").patch(M, json={**MEETING, "dinner_location": "Jack Ruby's"})
    body = as_("ellis").get("/me/pending").json()["acknowledge"][0]["body"]
    assert "Dinner: 6:30 PM at Jack Ruby's" in body


def test_no_change_notice_before_the_invitation() -> None:
    as_("chair").patch(M, json={**MEETING, "start_time": "14:00"})
    assert as_("ellis").get("/me/pending").json()["acknowledge"] == []


def test_bad_dinner_time() -> None:
    assert as_("chair").patch(M, json={**MEETING, "dinner_time": "7pm"}).status_code == 400


# --- messages -----------------------------------------------------------------------------------
def test_chair_message_with_acknowledgement() -> None:
    r = as_("chair").post(
        "/messages",
        json={
            "subject": "TEST Dinner place",
            "body": "Dinner is at The Barn.",
            "needs_ack": True,
            "confirmed": True,
        },
    )
    assert r.status_code == 201
    msg = as_("greene").get("/messages").json()[0]
    assert msg["subject"] == "TEST Dinner place" and msg["needs_ack"] and "recipients" not in msg
    assert as_("greene").get("/me/pending").json()["acknowledge"][0]["id"] == msg["id"]


def test_cannot_acknowledge_a_message_not_sent_to_you() -> None:
    as_("chair").post(
        "/messages", json={"subject": "TEST a", "body": "b", "needs_ack": True, "confirmed": True}
    )
    msg_id = as_("ellis").get("/messages").json()[0]["id"]
    assert as_("chair").post(f"/messages/{msg_id}/acknowledge").status_code == 404  # the sender
    assert as_("ellis").post("/messages/999999/acknowledge").status_code == 404


def test_email_me_a_copy_says_what_is_wrong(monkeypatch) -> None:
    as_("chair").post("/messages", json={"subject": "TEST copy", "body": "b", "confirmed": True})
    msg_id = as_("ellis").get("/messages").json()[0]["id"]
    db = get_sessionmaker()()
    user = db.get(User, "ellis")
    old = user.email
    try:
        user.email = None
        db.commit()
        assert as_("ellis").post(f"/messages/{msg_id}/email-me").status_code == 400
        user.email = "bob.test@example.com"
        db.commit()
        r = as_("ellis").post(f"/messages/{msg_id}/email-me")
        assert r.status_code == 503 and "still here in the app" in r.json()["detail"]
        sent = []
        monkeypatch.setenv("SMTP_HOST", "mail.test")
        monkeypatch.setenv("SMTP_FROM", "board@test")
        monkeypatch.setattr(svc.mailer, "send", lambda *a: sent.append(a))
        assert as_("ellis").post(f"/messages/{msg_id}/email-me").json() == {"sent_to": "bob.test@example.com"}
        assert sent[0][0] == "bob.test@example.com"
    finally:
        user.email = old
        db.commit()
        db.close()


def test_deliver_records_each_person(monkeypatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "mail.test")
    monkeypatch.setenv("SMTP_FROM", "board@test")

    def fake_send(to, subject, body, calendar=None, files=()):
        if to == "bad@x":
            raise svc.mailer.MailError("down")

    monkeypatch.setattr(svc.mailer, "send", fake_send)
    people = [User(id="a", email="a@x"), User(id="b", email=None), User(id="c", email="bad@x")]
    assert svc.deliver(people, "s", "b") == {"a": "sent", "b": "no_email", "c": "failed"}


# --- in person or virtual -----------------------------------------------------------------------
def test_yes_asks_in_person_or_virtual_and_the_organizer_sees_it() -> None:
    _invite()
    r = as_("ellis").put(f"{M}/rsvp", json={"attending": "yes"})
    assert r.status_code == 400 and r.json()["detail"] == "Choose In person or Virtual."
    assert as_("ellis").put(f"{M}/rsvp", json={"attending": "yes", "mode": "zoom"}).status_code == 400
    assert as_("ellis").put(f"{M}/rsvp", json={"attending": "yes", "mode": "virtual"}).status_code == 200
    assert as_("ellis").get(f"{M}/invitation").json()["mine"]["mode"] == "virtual"
    confirmation = as_("ellis").get("/messages").json()[0]
    assert "Meeting: Yes, I will attend (Virtual)" in confirmation["body"]
    # No or maybe: nothing to ask, and an earlier choice is not kept.
    as_("greene").put(f"{M}/rsvp", json={"attending": "maybe", "mode": "in_person"})
    as_("sec").put(f"{M}/rsvp", json={"attending": "yes", "mode": "in_person"})
    answers = {a["user_id"]: a for a in as_("chair").get(f"{M}/invitation").json()["answers"]}
    modes = (answers["ellis"]["mode"], answers["sec"]["mode"], answers["greene"]["mode"])
    assert modes == ("virtual", "in_person", None)
    as_("ellis").put(f"{M}/rsvp", json={"attending": "no", "mode": "virtual"})
    assert as_("ellis").get(f"{M}/invitation").json()["mine"]["mode"] is None


# --- who it goes to: all, selected, guests; attached files ---------------------------------------
class Outbox:
    """Stands in for the SMTP server and keeps every email exactly as it would be delivered."""

    def __init__(self, monkeypatch) -> None:
        self.mail: list = []
        monkeypatch.setenv("SMTP_HOST", "mail.test")
        monkeypatch.setenv("SMTP_FROM", "board@test")
        monkeypatch.setenv("SMTP_STARTTLS", "false")
        box = self

        class Smtp:
            def __init__(self, *_a, **_k) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_a) -> None:
                pass

            def send_message(self, msg) -> None:
                box.mail.append(msg)

        monkeypatch.setattr(svc.mailer.smtplib, "SMTP", Smtp)

    def to(self, address: str):
        return next(m for m in self.mail if m["To"] == address)

    @staticmethod
    def files(msg) -> list[tuple[str, bytes]]:
        return [(a.get_filename(), a.get_payload(decode=True)) for a in msg.iter_attachments()]


PDF = b"%PDF-1.4\n% agenda\n"
DOCX = b"PK\x03\x04 board pack"


def _form(payload: dict, files: list[tuple[str, bytes]]) -> dict:
    return {
        "data": {"payload": json.dumps(payload)},
        "files": [("files", (name, data, "application/octet-stream")) for name, data in files],
    }


def db_email(user_id: str) -> str:
    return f"{user_id}.test@example.com"


@pytest.fixture
def emails():
    """Give ellis, sec and greene an address for these tests; put the real ones back after."""
    db = get_sessionmaker()()
    old = {u: db.get(User, u).email for u in ("ellis", "sec", "greene")}
    for u in old:
        db.get(User, u).email = db_email(u)
    db.commit()
    yield
    for u, e in old.items():
        db.get(User, u).email = e
    db.commit()
    db.close()


def test_invite_selected_members_and_guests_with_files(monkeypatch, emails) -> None:
    box = Outbox(monkeypatch)
    payload = {
        "to": "selected",
        "user_ids": ["ellis", "sec"],
        "external": [" Guest.One@Example.org ", "guest.one@example.org", "auditor@example.org"],
        "note": "Lunch at noon.",
        "confirmed": True,
    }
    r = as_("chair").post(f"{M}/invite", **_form(payload, [("Agenda.pdf", PDF), ("Pack.docx", DOCX)]))
    assert r.status_code == 200, r.text
    assert r.json()["sent_to"] == 4
    assert r.json()["summary"] == (
        "Everyone can read it in the app, and it was emailed to all 2. "
        "It was emailed to the 2 guests as well."
    )
    # A member's email: the invitation, the calendar file and both chosen files.
    ellis = box.to(db_email("ellis"))
    assert [n for n, _ in box.files(ellis)] == ["meeting.ics", "Agenda.pdf", "Pack.docx"]
    assert dict(box.files(ellis))["Agenda.pdf"] == PDF
    assert "Please open the board app" in ellis.get_body().get_content()
    # A guest: the same invitation and files, but asked to reply (no app account).
    guest = box.to("guest.one@example.org")
    assert [n for n, _ in box.files(guest)] == ["meeting.ics", "Agenda.pdf", "Pack.docx"]
    text = guest.get_body().get_content()
    assert "Lunch at noon." in text and "reply to this email" in text and "board app" not in text
    assert len(box.mail) == 4  # greene and the rest were not invited

    # Only the invited are asked; the organizer sees who was invited, the guests and the answers.
    assert as_("greene").get("/me/pending").json()["invitations"] == []
    assert len(as_("ellis").get("/me/pending").json()["invitations"]) == 1
    assert len(as_("chair").get("/me/pending").json()["invitations"]) == 1  # the sender is counted
    view = as_("chair").get(f"{M}/invitation").json()
    assert {a["user_id"] for a in view["answers"] if a["invited"]} == {"chair", "ellis", "sec"}
    assert view["guests"] == ["auditor@example.org", "guest.one@example.org"]
    assert as_("greene").get(f"{M}/invitation").json()["invited"] is False

    # The message page: files listed for everyone it went to; guests listed for the organizer.
    msg = next(m for m in as_("ellis").get("/messages").json() if m["kind"] == "invitation")
    assert [(a["name"], a["size"]) for a in msg["attachments"]] == [
        ("Agenda.pdf", len(PDF)),
        ("Pack.docx", len(DOCX)),
    ]
    url = f"/messages/{msg['id']}/attachments/{msg['attachments'][0]['id']}"
    got = as_("ellis").get(url)
    assert got.status_code == 200 and got.content == PDF
    assert got.headers["content-type"] == "application/pdf"
    assert as_("greene").get(url).status_code == 404  # not sent to greene
    assert as_("ellis").get(f"/messages/{msg['id']}/attachments/999999").status_code == 404
    seen = next(m for m in as_("chair").get("/messages").json() if m["id"] == msg["id"])
    guests = [(r["name"], r["email_status"]) for r in seen["recipients"] if r.get("guest")]
    assert guests == [("auditor@example.org", "sent"), ("guest.one@example.org", "sent")]

    # A change goes to the invited members and guests only.
    box.mail.clear()
    as_("chair").patch(M, json={**MEETING, "start_time": "14:00"})
    assert sorted(m["To"] for m in box.mail) == sorted(
        [db_email("ellis"), db_email("sec"), "auditor@example.org", "guest.one@example.org"]
    )
    assert as_("greene").get("/me/pending").json()["acknowledge"] == []
    # The guest's copy: no app to open, the calendar file updates their calendar.
    change = box.to("guest.one@example.org")
    text = change.get_body().get_content()
    assert "2:00 PM" in text and "board app" not in text and "calendar file updates" in text
    assert [n for n, _ in box.files(change)] == ["meeting.ics"]
    assert "open the board app to acknowledge" in box.to(db_email("ellis")).get_body().get_content()


def test_a_guest_address_that_belongs_to_a_member_sends_to_the_member(monkeypatch, emails) -> None:
    Outbox(monkeypatch)
    payload = {"to": "selected", "external": [db_email("greene").upper()], "confirmed": True}
    r = as_("chair").post(f"{M}/invite", json=payload)
    assert r.status_code == 200 and r.json()["sent_to"] == 1
    view = as_("chair").get(f"{M}/invitation").json()
    assert view["guests"] == []
    assert [a["user_id"] for a in view["answers"] if a["invited"]] == ["chair", "greene"]


def test_recipients_must_make_sense() -> None:
    bad = as_("chair").post(f"{M}/invite", json={"to": "selected", "confirmed": True})
    assert bad.status_code == 400 and "at least one" in bad.json()["detail"]
    bad = as_("chair").post(f"{M}/invite", json={"external": ["not-an-email"], "confirmed": True})
    assert bad.status_code == 400 and "“not-an-email” is not an email address" in bad.json()["detail"]
    bad = {"to": "selected", "user_ids": ["nobody"], "confirmed": True}
    assert as_("chair").post(f"{M}/invite", json=bad).status_code == 400
    assert as_("chair").post(f"{M}/invite", json={"to": "some", "confirmed": True}).status_code == 422
    assert as_("chair").get(f"{M}/invitation").json()["invited_at"] is None  # nothing was sent


def test_message_to_selected_members_with_files_and_email_me(monkeypatch, emails) -> None:
    box = Outbox(monkeypatch)
    payload = {
        "subject": "TEST papers",
        "body": "Please read before Monday.",
        "to": "selected",
        "user_ids": ["greene"],
        "external": ["counsel@example.org"],
        "confirmed": True,
    }
    r = as_("sec").post("/messages", **_form(payload, [("Notes.pdf", PDF)]))
    assert r.status_code == 201, r.text
    assert [m["To"] for m in box.mail] == [db_email("greene"), "counsel@example.org"]
    counsel = box.to("counsel@example.org")
    assert [n for n, _ in box.files(counsel)] == ["Notes.pdf"]
    assert "Read this in the board app" not in counsel.get_body().get_content()
    assert "Please read before Monday." in counsel.get_body().get_content()
    assert all(m["subject"] != "TEST papers" for m in as_("ellis").get("/messages").json())
    msg = as_("greene").get("/messages").json()[0]
    assert msg["subject"] == "TEST papers" and msg["attachments"][0]["name"] == "Notes.pdf"
    # "Email me a copy" carries the files too.
    box.mail.clear()
    assert as_("greene").post(f"/messages/{msg['id']}/email-me").status_code == 200
    assert [n for n, _ in box.files(box.mail[0])] == ["Notes.pdf"]
    assert as_("ellis").post(f"/messages/{msg['id']}/email-me").status_code == 404


def test_attachments_are_checked() -> None:
    payload = {"subject": "TEST f", "body": "b", "confirmed": True}
    r = as_("chair").post("/messages", **_form(payload, [("run.exe", b"MZ")]))
    assert r.status_code == 400 and "PDF" in r.json()["detail"]
    assert as_("chair").post("/messages", **_form(payload, [("fake.pdf", b"hello")])).status_code == 400
    big = PDF + b"x" * svc.MAX_ATTACH_BYTES
    r = as_("chair").post("/messages", **_form(payload, [("big.pdf", big)]))
    assert r.status_code == 413 and "Remove a file" in r.json()["detail"]
    many = [(f"f{i}.pdf", PDF) for i in range(svc.MAX_FILES + 1)]
    assert as_("chair").post("/messages", **_form(payload, many)).status_code == 400
    assert as_("chair").post("/messages", data={"payload": "{not json"}).status_code in (400, 422)
    assert all(m["subject"] != "TEST f" for m in as_("chair").get("/messages").json())


@pytest.mark.parametrize("persona", MEMBERS)
def test_members_cannot_send_with_files(persona: str) -> None:
    payload = {"subject": "TEST x", "body": "y", "confirmed": True}
    assert as_(persona).post("/messages", **_form(payload, [("a.pdf", PDF)])).status_code == 403
    r = as_(persona).post(f"{M}/invite", **_form({"confirmed": True}, [("a.pdf", PDF)]))
    assert r.status_code == 403


def test_attachment_download_flag_off() -> None:
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert as_("chair").get("/messages/1/attachments/1").status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"
