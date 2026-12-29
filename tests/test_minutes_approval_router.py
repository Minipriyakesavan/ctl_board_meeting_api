"""CR-01 chair approval endpoints on a scheduled meeting whose live notes have ended. Needs a real
Postgres at head. The meeting comes fresh from `test_meeting` (tests/conftest.py). Audit rows are
append-only, so they are left in place.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import get_sessionmaker
from app.main import app
from app.models.audit import AuditLog
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.routers.demo import PERSONAS

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"
BASE = f"/real-meetings/{JAN}/minutes-approval"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def flag(monkeypatch, on: bool) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true" if on else "false")


def end_meeting() -> None:
    """Publish a one-item agenda, take notes and end the meeting: the minutes now exist."""
    as_("chair").post(
        f"{M}/agenda/items",
        params={"title": "Trustee", "presenter": "B", "minutes": 5, "item_type": "decision"},
    )
    assert as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True}).status_code == 200
    assert (
        as_("sec").post(f"{M}/live-notes", json={"version": 0, "data": {"attendance": ["chair"]}}).status_code
        == 200
    )
    assert as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True}).status_code == 200


@pytest.fixture(autouse=True)
def setup(monkeypatch, test_meeting):
    flag(monkeypatch, True)
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def test_no_minutes_until_the_meeting_has_ended(monkeypatch) -> None:
    assert as_("sec").get(BASE).status_code == 404
    end_meeting()
    assert as_("sec").get(BASE).status_code == 200
    flag(monkeypatch, False)
    assert as_("sec").get(BASE).status_code == 404
    assert as_("sec").post(f"{BASE}/send-to-chair?confirmed=true").status_code == 404


def test_full_journey_persists_and_audits() -> None:
    end_meeting()
    db = get_sessionmaker()()
    start_id = db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))
    db.close()
    assert as_("sec").get(BASE).json()["can_send"] is True
    assert as_("sec").post(f"{BASE}/send-to-chair?confirmed=false").status_code == 400
    assert as_("sec").post(f"{BASE}/send-to-chair?confirmed=true").status_code == 200
    assert as_("sec").get(f"/real-meetings/{JAN}").json()["status"] == "Minutes with the chair"
    assert "The January 2026 Board Meeting minutes are ready for your approval" in [
        a["text"] for a in as_("chair").get("/home").json()["attention"]
    ]
    assert "The January 2026 Board Meeting minutes are ready for your approval" in [
        n["text"] for n in as_("chair").get("/me/pending").json()["notices"]
    ]  # and under the chair's bell

    assert as_("chair").post(f"{BASE}/return?reason=Add%20the%20apologies").status_code == 200
    m = as_("sec").get(BASE).json()
    assert (m["status"], m["return_reason"]) == ("draft", "Add the apologies")
    assert as_("sec").get("/home").json()["attention"][0]["text"].endswith("Add the apologies")

    # A return reopens the notes: end the meeting again, then resend.
    assert as_("sec").post(f"{BASE}/send-to-chair?confirmed=true").status_code == 409
    assert as_("sec").post(f"{M}/live-notes/end", params={"confirmed": True}).status_code == 200
    assert as_("sec").post(f"{BASE}/send-to-chair?confirmed=true").status_code == 200
    assert as_("chair").post(f"{BASE}/approve?confirmed=false").status_code == 400
    assert as_("chair").post(f"{BASE}/approve?confirmed=true").status_code == 200
    assert as_("sec").get(f"/real-meetings/{JAN}").json()["status"] == "Minutes approved"
    assert any("approved" in n["text"] for n in as_("ellis").get("/me/pending").json()["notices"])
    assert as_("sec").post(f"{BASE}/reset").status_code in (404, 405)  # no reset any more

    db = get_sessionmaker()()
    sentences = [
        r.sentence
        for r in db.query(AuditLog)
        .filter(AuditLog.target == JAN, AuditLog.id > start_id, AuditLog.action.like("minutes.%"))
        .order_by(AuditLog.id)
    ]
    db.close()
    assert sentences == [
        "Jessica Donley sent the January 2026 Board Meeting minutes to the chair for approval",
        "C.K. Satyapriya returned the January 2026 Board Meeting minutes: Add the apologies",
        "Jessica Donley sent the January 2026 Board Meeting minutes to the chair for approval",
        "C.K. Satyapriya approved the January 2026 Board Meeting minutes",
    ]


@pytest.mark.parametrize("persona", list(PERSONAS))
@pytest.mark.parametrize(
    ("path", "allowed", "start"),
    [
        ("send-to-chair?confirmed=true", "sec", "draft"),
        ("return?reason=Fix%20item%202", "chair", "with_chair"),
        ("approve?confirmed=true", "chair", "with_chair"),
    ],
)
def test_every_denied_role(persona, path, allowed, start) -> None:
    """Allowed role passes; the other minutes editor gets 403; everyone else 404."""
    end_meeting()
    if start != "draft":
        db = get_sessionmaker()()
        MinutesApprovalRepository(db).save(JAN, start, None, "sec")
        db.close()
    code = as_(persona).post(f"{BASE}/{path}").status_code
    if persona == allowed:
        assert code == 200
    elif persona in ("chair", "sec"):
        assert code == 403
    else:
        assert code == 404
