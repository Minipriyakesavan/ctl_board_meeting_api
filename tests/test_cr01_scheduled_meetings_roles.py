"""CR-01: chair and secretary create/edit meeting dates — role matrix + flag guard. Needs real Postgres."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.routers.demo import PERSONAS

client = TestClient(app)
BASE = "/scheduled-meetings"

# A date far in the future so the auto-generated ID never collides with the seed data.
BODY = {"title": "Test Board Meeting", "meeting_date": "2099-06-15", "start_time": "14:00"}
MEETING_ID = "board-meeting-jun-15-2099"


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    _clean()
    yield
    _clean()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


# --- flag guard -----------------------------------------------------------

def test_flag_off_returns_404() -> None:
    client.app.dependency_overrides = {}  # type: ignore[attr-defined]
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert as_("chair").post(BASE, json=BODY).status_code == 404
        assert as_("chair").patch(f"{BASE}/{MEETING_ID}", json=BODY).status_code == 404
        assert as_("chair").get(BASE).status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


# --- POST: chair and secretary get 201, everyone else gets 403 ------------

MANAGERS = ("chair", "sec")


@pytest.mark.parametrize("persona", MANAGERS)
def test_manager_creates_meeting(persona: str) -> None:
    r = as_(persona).post(BASE, json=BODY)
    assert r.status_code == 201
    assert r.json()["id"] == MEETING_ID
    assert r.json()["created_by"] == persona


def test_duplicate_date_is_409() -> None:
    as_("chair").post(BASE, json=BODY)
    r = as_("sec").post(BASE, json=BODY)
    assert r.status_code == 409


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in MANAGERS])
def test_others_create_is_403(persona: str) -> None:
    r = as_(persona).post(BASE, json=BODY)
    assert r.status_code == 403


# --- PATCH: chair and secretary get 200, everyone else gets 403 -----------

@pytest.fixture()
def created_meeting():
    as_("chair").post(BASE, json=BODY)


@pytest.mark.parametrize("persona", MANAGERS)
def test_manager_edits_meeting(persona: str, created_meeting) -> None:  # noqa: ARG001
    r = as_(persona).patch(f"{BASE}/{MEETING_ID}", json={**BODY, "title": "Renamed Meeting"})
    assert r.status_code == 200
    assert r.json()["title"] == "Renamed Meeting"


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in MANAGERS])
def test_others_edit_is_403(persona: str, created_meeting) -> None:  # noqa: ARG001
    r = as_(persona).patch(f"{BASE}/{MEETING_ID}", json=BODY)
    assert r.status_code == 403


def test_edit_nonexistent_meeting_is_404() -> None:
    r = as_("chair").patch(f"{BASE}/board-meeting-nonexistent", json=BODY)
    assert r.status_code == 404


# --- GET: all logged-in personas can list ---------------------------------

@pytest.mark.parametrize("persona", list(PERSONAS))
def test_all_personas_can_list(persona: str) -> None:
    assert as_(persona).get(BASE).status_code == 200
