"""Member profiles and photos (Nov 2026). Needs real Postgres at head.

A person edits their own profile and photo; the chair and secretary edit anyone's. Everyone
signed in can view them. Every test puts the profile columns and photos back.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.database import get_sessionmaker
from app.main import app
from app.models.audit import AuditLog
from app.models.user import User, UserPhoto

client = TestClient(app)
ADMINS = ("chair", "sec")
OTHERS = ("ceo", "coo", "cfo", "cio", "cgo", "ellis", "greene", "nair", "abbott")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _reset() -> None:
    db = get_sessionmaker()()
    db.execute(delete(UserPhoto))
    db.execute(update(User).values(phone=None, company=None, committees=None, joined_board=None, about=None))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    _reset()
    yield
    _reset()
    client.cookies.clear()


def as_(persona: str) -> TestClient:
    client.cookies.clear()
    client.cookies.set("demo_persona", persona)
    return client


def _upload(who: str, target: str, data: bytes, name: str = "me.png"):
    return as_(who).post(f"/users/{target}/photo", files={"file": (name, data, "image/png")})


@pytest.mark.parametrize("persona", OTHERS)
def test_member_edits_own_profile_and_photo(persona: str) -> None:
    r = as_(persona).patch(
        f"/users/{persona}/profile",
        json={"phone": " 614-555-0100 ", "company": "CTL", "joined_board": "2024-02-11", "about": "Hi"},
    )
    assert r.status_code == 200
    body = r.json()
    assert (body["phone"], body["company"], body["joined_board"], body["about"]) == (
        "614-555-0100",
        "CTL",
        "2024-02-11",
        "Hi",
    )
    assert body["committees"] is None

    r = _upload(persona, persona, PNG)
    assert r.status_code == 200 and r.json()["photo_version"]
    got = as_("ellis" if persona != "ellis" else "ceo").get(f"/users/{persona}/photo")
    assert got.status_code == 200 and got.content == PNG
    assert got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("persona", OTHERS)
def test_member_cannot_change_someone_else(persona: str) -> None:
    target = "chair"
    assert as_(persona).patch(f"/users/{target}/profile", json={"phone": "1"}).status_code == 403
    assert _upload(persona, target, PNG).status_code == 403
    assert as_(persona).post(f"/users/{target}/photo/delete").status_code == 403


@pytest.mark.parametrize("admin", ADMINS)
def test_admin_changes_anyone(admin: str) -> None:
    assert as_(admin).patch("/users/ceo/profile", json={"committees": "Audit, Compensation"}).status_code == 200
    assert _upload(admin, "ceo", JPG, "ceo.jpg").status_code == 200
    assert as_("coo").get("/users/ceo").json()["committees"] == "Audit, Compensation"
    assert as_(admin).post("/users/ceo/photo/delete").json()["photo_version"] is None
    assert as_("coo").get("/users/ceo/photo").status_code == 404


def test_only_sent_fields_change_and_blank_clears() -> None:
    as_("ceo").patch("/users/ceo/profile", json={"phone": "1", "company": "CTL"})
    body = as_("ceo").patch("/users/ceo/profile", json={"phone": ""}).json()
    assert body["phone"] is None and body["company"] == "CTL"


@pytest.mark.parametrize(
    "data, status",
    [(b"%PDF-1.7 not a picture", 400), (b"", 400), (b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024), 413)],
)
def test_photo_must_be_a_small_jpg_or_png(data: bytes, status: int) -> None:
    # A PDF renamed to .png is still refused: the first bytes decide, not the name.
    assert _upload("ceo", "ceo", data, "sneaky.png").status_code == status
    assert as_("ceo").get("/users/ceo/photo").status_code == 404


def test_signed_out_cannot_view_or_change() -> None:
    client.cookies.clear()
    assert client.get("/users/ceo/photo").status_code == 401
    assert client.patch("/users/ceo/profile", json={"phone": "1"}).status_code == 401


def test_flag_off_hides_the_new_endpoints(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("ceo").patch("/users/ceo/profile", json={"phone": "1"}).status_code == 404
    assert _upload("ceo", "ceo", PNG).status_code == 404


def test_changes_are_audited_in_plain_sentences() -> None:
    as_("sec").patch("/users/ceo/profile", json={"phone": "1"})
    _upload("ceo", "ceo", PNG)
    db = get_sessionmaker()()
    sentences = [s for (s,) in db.execute(select(AuditLog.sentence).where(AuditLog.target == "ceo"))]
    db.close()
    assert "Jessica Donley updated Hassan Zahran's profile" in sentences
    assert "Hassan Zahran uploaded their photo" in sentences
