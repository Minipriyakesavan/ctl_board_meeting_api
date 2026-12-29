"""CR-01: personal notes — per-persona isolation, version conflict, flag guard. Needs real Postgres."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.personal_note import PersonalNote

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
URL = f"/meetings/{JAN}/my-notes"
DATA = {"general": "My notes", "items": {}}


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(PersonalNote).where(PersonalNote.meeting_id == JAN))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    _clean()
    yield
    _clean()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


# --- flag guard -----------------------------------------------------------

def test_flag_off_get_is_404() -> None:
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert as_("sec").get(URL).status_code == 404
        assert as_("sec").post(URL, json={"version": 0, "data": DATA}).status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


# --- first GET returns empty notes at version 0 ---------------------------

def test_get_returns_empty_on_first_call() -> None:
    r = as_("chair").get(URL)
    assert r.status_code == 200
    assert r.json() == {"version": 0, "data": {"general": "", "items": {}}}


# --- save and reload ------------------------------------------------------

def test_save_and_reload() -> None:
    r = as_("chair").post(URL, json={"version": 0, "data": DATA})
    assert r.status_code == 200
    assert r.json()["version"] == 1

    r2 = as_("chair").get(URL)
    assert r2.json()["data"]["general"] == "My notes"
    assert r2.json()["version"] == 1


# --- version conflict returns 409 ----------------------------------------

def test_stale_version_is_409() -> None:
    as_("chair").post(URL, json={"version": 0, "data": DATA})
    r = as_("chair").post(URL, json={"version": 0, "data": {"general": "stale", "items": {}}})
    assert r.status_code == 409
    assert "Conflict" in r.json()["detail"]


# --- persona isolation: B cannot see A's notes ---------------------------

def test_personas_cannot_see_each_others_notes() -> None:
    as_("chair").post(URL, json={"version": 0, "data": {"general": "Chair private", "items": {}}})
    r = as_("ellis").get(URL)
    assert r.json()["data"]["general"] == ""  # Ellis starts empty
    assert r.json()["version"] == 0


def test_personas_save_independently() -> None:
    as_("chair").post(URL, json={"version": 0, "data": {"general": "Chair note", "items": {}}})
    as_("ellis").post(URL, json={"version": 0, "data": {"general": "Ellis note", "items": {}}})

    chair = as_("chair").get(URL).json()
    ellis = as_("ellis").get(URL).json()
    assert chair["data"]["general"] == "Chair note"
    assert ellis["data"]["general"] == "Ellis note"
    assert chair["version"] == 1
    assert ellis["version"] == 1
