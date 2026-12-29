"""Sign-in and user management (client request, Nov 2026). Needs real Postgres at head.

Chair and secretary add, edit, reset and disable users; everyone else only views people and
changes their own email/password. Every test puts the 11 seeded users back the way it found them.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.database import get_sessionmaker
from app.main import app
from app.models.user import User, UserSession
from app.roster import DIRECTORS, PERSONAS
from app.services import mailer
from app.services import users as svc

client = TestClient(app)
DEFAULT = "CTL@4312"
ADMINS = ("chair", "sec")
SEEDED = ("ceo", "coo", "cfo", "cio", "cgo", "chair", "sec", "ellis", "greene", "nair", "abbott")
OTHERS = [p for p in SEEDED if p not in ADMINS]


def _reset_db() -> None:
    db = get_sessionmaker()()
    keep = [svc.hash_token(p) for p in SEEDED]
    db.execute(delete(UserSession).where(UserSession.token_hash.not_in(keep)))
    db.execute(delete(UserSession).where(UserSession.user_id.not_in(SEEDED)))
    db.execute(delete(User).where(User.id.not_in(SEEDED)))
    db.execute(
        update(User).values(
            email=None,
            password_hash=None,
            must_change_password=True,
            active=True,
            failed_attempts=0,
            locked_until=None,
        )
    )
    names = {"ellis": "Bob Grote", "greene": "John Rose"}
    for uid, name in names.items():
        db.execute(update(User).where(User.id == uid).values(name=name))
    # A password change or disable signs the person out everywhere, including conftest's
    # `demo_persona=<id>` sessions — put those back.
    db.execute(delete(UserSession).where(UserSession.token_hash.in_(keep)))
    t = datetime.now(UTC) + timedelta(hours=6)
    for uid in SEEDED:
        db.add(UserSession(token_hash=svc.hash_token(uid), user_id=uid, created_at=t, last_seen_at=t))
    db.commit()
    db.close()
    PERSONAS.invalidate()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("DEFAULT_USER_PASSWORD", DEFAULT)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    _reset_db()
    yield
    _reset_db()
    client.cookies.clear()


def as_(persona: str) -> TestClient:
    client.cookies.clear()
    client.cookies.set("demo_persona", persona)
    return client


def sign_in(**body: str):
    client.cookies.clear()
    return client.post("/auth/login", json=body)


# --- the old shortcut is gone --------------------------------------------------------


def test_persona_id_login_and_public_roster_are_gone() -> None:
    client.cookies.clear()
    assert client.post("/login", params={"persona_id": "chair"}).status_code in (404, 405)
    assert client.get("/personas").status_code == 404
    client.cookies.set("demo_persona", "not-a-real-session-token")
    assert client.get("/me").status_code == 401


# --- sign-in -------------------------------------------------------------------------


def test_sign_in_by_name_until_email_is_set() -> None:
    names = client.get("/auth/sign-in-names").json()
    assert {"id": "ellis", "name": "Bob Grote"} in names
    r = sign_in(user_id="ellis", password=DEFAULT)
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True
    assert client.get("/me").json()["id"] == "ellis"  # the cookie from sign-in works

    as_("sec").patch("/users/ellis", json={"email": "Bob@Example.com"})
    assert sign_in(user_id="ellis", password=DEFAULT).status_code == 401  # must use email now
    assert sign_in(email="bob@example.com", password=DEFAULT).status_code == 200
    assert all(n["id"] != "ellis" for n in client.get("/auth/sign-in-names").json())


def test_wrong_password_and_lockout() -> None:
    r = sign_in(user_id="greene", password="nope")
    assert r.status_code == 401
    assert r.json()["detail"] == svc.WRONG
    for _ in range(3):
        sign_in(user_id="greene", password="nope")
    r = sign_in(user_id="greene", password="nope")  # 5th
    assert r.status_code == 423
    assert r.json()["detail"] == "Too many attempts. Try again in 15 minutes or ask the secretary."
    assert sign_in(user_id="greene", password=DEFAULT).status_code == 423  # even the right one


def test_change_own_password() -> None:
    sign_in(user_id="nair", password=DEFAULT)
    assert (
        client.post("/me/password", json={"current_password": "x", "new_password": "longenough"}).status_code
        == 400
    )
    assert (
        client.post("/me/password", json={"current_password": DEFAULT, "new_password": "short"}).status_code
        == 400
    )
    r = client.post("/me/password", json={"current_password": DEFAULT, "new_password": "Judy-new-1"})
    assert r.status_code == 200, r.text
    assert client.get("/me").json()["must_change_password"] is False  # still signed in here
    assert sign_in(user_id="nair", password=DEFAULT).status_code == 401
    assert sign_in(user_id="nair", password="Judy-new-1").status_code == 200


def test_change_own_email_needs_password() -> None:
    assert (
        as_("cfo").post("/me/email", json={"email": "ali@example.com", "current_password": "x"}).status_code
        == 400
    )
    r = as_("cfo").post("/me/email", json={"email": "ali@example.com", "current_password": DEFAULT})
    assert r.status_code == 200
    assert r.json()["email"] == "ali@example.com"
    assert (
        as_("coo")
        .post("/me/email", json={"email": "ALI@example.com", "current_password": DEFAULT})
        .status_code
        == 409
    )


def test_session_expires_when_idle() -> None:
    sign_in(user_id="abbott", password=DEFAULT)
    db = get_sessionmaker()()
    old = datetime.now(UTC) - timedelta(minutes=31)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == "abbott", UserSession.token_hash != svc.hash_token("abbott"))
        .values(last_seen_at=old)
    )
    db.commit()
    db.close()
    assert client.get("/me").status_code == 401


# --- viewing people: everyone ----------------------------------------------------------


@pytest.mark.parametrize("persona", SEEDED)
def test_everyone_can_view_people(persona: str) -> None:
    people = as_(persona).get("/users").json()
    assert {p["id"] for p in people} >= set(SEEDED)
    assert as_(persona).get("/users/chair").json()["name"] == "C.K. Satyapriya"


# --- managing people: chair and secretary only -------------------------------------------


@pytest.mark.parametrize("persona", OTHERS)
def test_others_cannot_manage_users(persona: str) -> None:
    c = as_(persona)
    assert c.post("/users", json={"name": "X", "email": "x@example.com"}).status_code == 403
    assert c.patch("/users/greene", json={"name": "Hacked"}).status_code == 403
    assert c.post("/users/greene/reset-password", json={}).status_code == 403
    assert c.post("/users/greene/disable", json={"confirmed": True}).status_code == 403
    assert c.post("/users/greene/enable", json={"confirmed": True}).status_code == 403


@pytest.mark.parametrize("admin", ADMINS)
def test_admin_adds_a_board_member(admin: str) -> None:
    r = as_(admin).post("/users", json={"name": "Mark Lee", "email": "mark@example.com"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["role"] == "Board member"
    assert body["email_sent"] is False  # SMTP not set up in tests
    new_id = body["user"]["id"]
    assert new_id in DIRECTORS  # votes
    assert sign_in(email="mark@example.com", password=DEFAULT).json()["must_change_password"] is True
    assert as_(admin).post("/users", json={"name": "Other", "email": "MARK@example.com"}).status_code == 409


def test_new_member_gets_an_email(monkeypatch) -> None:
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    r = as_("sec").post(
        "/users", json={"name": "Ann Ray", "email": "ann@example.com", "password": "Welcome-99"}
    )
    assert r.json()["email_sent"] is True
    to, subject, body = sent[0]
    assert to == "ann@example.com"
    assert "Welcome-99" in body and "ann@example.com" in body
    assert sign_in(email="ann@example.com", password="Welcome-99").status_code == 200


def test_admin_edits_resets_and_disables() -> None:
    sec = as_("sec")
    assert sec.patch("/users/greene", json={"name": "John A. Rose"}).json()["name"] == "John A. Rose"
    assert PERSONAS["greene"]["name"] == "John A. Rose"

    sign_in(user_id="greene", password=DEFAULT)
    client.post("/me/password", json={"current_password": DEFAULT, "new_password": "Johns-own-1"})
    assert (
        as_("chair").post("/users/greene/reset-password", json={"password": "Reset-pass-1"}).status_code
        == 200
    )
    assert sign_in(user_id="greene", password="Johns-own-1").status_code == 401
    assert sign_in(user_id="greene", password="Reset-pass-1").json()["must_change_password"] is True

    assert as_("sec").post("/users/greene/disable", json={}).status_code == 400  # not confirmed
    assert as_("sec").post("/users/greene/disable", json={"confirmed": True}).json()["active"] is False
    assert as_("greene").get("/me").status_code == 401  # signed out at once
    r = sign_in(user_id="greene", password="Reset-pass-1")
    assert (r.status_code, r.json()["detail"]) == (403, svc.DISABLED)
    assert all(n["id"] != "greene" for n in client.get("/auth/sign-in-names").json())
    assert "greene" not in DIRECTORS
    assert PERSONAS["greene"]["name"] == "John A. Rose"  # old records keep the name
    assert all(p["id"] != "greene" for p in as_("ellis").get("/users").json())
    assert any(p["id"] == "greene" and not p["active"] for p in as_("chair").get("/users").json())

    assert as_("chair").post("/users/greene/enable", json={"confirmed": True}).json()["active"] is True
    assert "greene" in DIRECTORS


def test_disabled_user_with_email_gets_a_clear_message() -> None:
    as_("sec").patch("/users/ellis", json={"email": "bob@example.com"})
    as_("sec").post("/users/ellis/disable", json={"confirmed": True})
    r = sign_in(email="bob@example.com", password=DEFAULT)
    assert r.status_code == 403
    assert r.json()["detail"] == svc.DISABLED


@pytest.mark.parametrize("admin", ADMINS)
def test_admin_cannot_disable_themselves(admin: str) -> None:
    assert as_(admin).post(f"/users/{admin}/disable", json={"confirmed": True}).status_code == 400


def test_passwords_never_reach_the_audit_log(monkeypatch) -> None:
    from app.models.audit import AuditLog

    monkeypatch.setattr(mailer, "send", lambda *a: None)
    as_("sec").post(
        "/users", json={"name": "Zed Audit", "email": "zed@example.com", "password": "Secret-xyz-1"}
    )
    db = get_sessionmaker()()
    sentences = [s for (s,) in db.execute(select(AuditLog.sentence).where(AuditLog.target.like("bm-zed%")))]
    everything = [s for (s,) in db.execute(select(AuditLog.sentence))]
    db.close()
    assert "Jessica Donley added Zed Audit as a board member" in sentences  # audit log is append-only
    assert not any("Secret-xyz-1" in s or DEFAULT in s for s in everything)
