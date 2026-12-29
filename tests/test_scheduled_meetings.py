"""CR-01: a scheduled meeting is the next meeting on the Meetings page and Home. Needs a real
Postgres at head. The meeting comes fresh from `test_meeting` (tests/conftest.py).
"""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import real_meetings

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"


@pytest.fixture(autouse=True)
def setup(monkeypatch, test_meeting):
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    client.cookies.set("demo_persona", "sec")


def test_switch_is_on_by_default(monkeypatch) -> None:
    monkeypatch.delenv("FEATURE_BOARD_CYCLE", raising=False)
    ids = [m["id"] for m in client.get("/meetings").json()]
    assert ids[-1] == JAN


def test_the_meeting_is_coming_up(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    jan = next(m for m in client.get("/meetings").json() if m["id"] == JAN)
    assert jan["upcoming"] is True
    assert jan["when"] == "Thursday, January 29, 2026 · 1:00 PM"
    assert jan["publish_by"] == "January 15, 2026"
    assert jan["pills"][0]["label"] == "Agenda in draft"

    page = client.get(f"/real-meetings/{JAN}").json()
    assert (page["status"], page["agenda"]) == ("Agenda in draft", [])
    assert client.get(f"/real-meetings/{JAN}/decisions").json() == []


def test_home_counts_down_to_the_meeting(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    home = client.get("/home").json()
    assert home["today_label"] == "Today is Monday, January 5, 2026."
    assert home["has_upcoming_meeting"] is True
    assert home["next_meeting"]["id"] == JAN
    assert home["days_until_next"] == 24
    assert home["next_meeting"]["published"] is False


def test_meeting_day_has_passed(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-30")
    jan = next(m for m in client.get("/meetings").json() if m["id"] == JAN)
    assert jan["upcoming"] is False


def test_switch_off_hides_it(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert JAN not in [m["id"] for m in client.get("/meetings").json()]
    assert client.get(f"/real-meetings/{JAN}").status_code == 404
    assert client.get("/home").json()["has_upcoming_meeting"] is False


# --- go live (CTL, 19 Nov 2026): meetings before November 2026 are not shown -------------------


def test_meetings_before_the_cutoff_are_only_in_the_older_dropdown(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setattr(real_meetings, "SHOW_FROM", date(2026, 11, 1))
    assert all(m["date"] >= "2026-11-01" for m in client.get("/meetings").json())
    # "Choose a meeting": every past meeting, newest first, and each one opens.
    older = client.get("/meetings", params={"older": True}).json()
    assert all(not m["upcoming"] for m in older)
    assert [m["date"] for m in older] == sorted((m["date"] for m in older), reverse=True)
    nov = "4th-board-meeting-nov-19-2025"
    if nov in [m["id"] for m in older]:  # when the 2025 documents are indexed here
        assert client.get(f"/real-meetings/{nov}").status_code == 200
        assert client.get(f"/real-meetings/{nov}/decisions").status_code == 200


def test_home_without_a_meeting_has_no_sample_data(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setattr(real_meetings, "SHOW_FROM", date(2099, 12, 31))
    home = client.get("/home").json()
    assert (home["next_meeting"], home["has_upcoming_meeting"]) == (None, False)
    assert (home["open_motion"], home["tiles"], home["total_items"]) == (None, [], 0)
    assert home["followed_items"] == []
    assert all("meeting_id" in a for a in home["my_actions"])  # only from approved minutes


def test_chair_is_asked_to_set_the_next_meeting(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2099-12-30")  # after every scheduled meeting
    client.cookies.set("demo_persona", "chair")
    first = client.get("/home").json()["attention"][0]
    assert first["text"] == "No board meeting is scheduled — set the date of the next meeting"
    assert first["link"] == "/?new=meeting"  # opens the New meeting form on Home
    monkeypatch.setenv("APP_TODAY", "2026-01-05")  # the test meeting is coming up
    assert "No board meeting is scheduled" not in str(client.get("/home").json()["attention"])
    client.cookies.set("demo_persona", "sec")


def test_secretary_is_asked_to_set_the_next_meeting(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2099-12-30")
    client.cookies.set("demo_persona", "sec")
    texts = [a["text"] for a in client.get("/home").json()["attention"]]
    assert "No board meeting is scheduled — set the date of the next meeting" in texts
    client.cookies.set("demo_persona", "ellis")
    assert "No board meeting is scheduled" not in str(client.get("/home").json()["attention"])
    client.cookies.set("demo_persona", "sec")
