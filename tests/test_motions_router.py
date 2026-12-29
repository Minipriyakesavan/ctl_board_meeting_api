"""Permission and lifecycle checks for real voting (W5). Needs a real Postgres — run via
`make test` (inside the api container, where DATABASE_URL resolves). Cleans up the rows it
creates, same pattern as test_ingest_documents.py.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database import get_sessionmaker
from app.main import app
from app.models.motion import Motion

client = TestClient(app)


def _future_iso() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()


@pytest.fixture
def open_motion():
    db = get_sessionmaker()()
    motion = Motion(
        title="Test motion",
        text="Approve the test budget.",
        proposer="chair",
        seconder="nair",
        closes_at=datetime.now(timezone.utc) + timedelta(days=1),
        created_by="chair",
    )
    db.add(motion)
    db.commit()
    db.refresh(motion)
    motion_id = motion.id
    try:
        yield motion_id
    finally:
        db.delete(db.get(Motion, motion_id))
        db.commit()
        db.close()


def test_list_motions_without_a_session_is_denied() -> None:
    response = client.get("/motions")
    assert response.status_code == 401


def test_create_motion_denied_for_non_chair_sec() -> None:
    response = client.post(
        "/motions",
        json={
            "title": "Test",
            "text": "Test",
            "proposer": "chair",
            "closes_at": _future_iso(),
            "confirmed": True,
        },
        cookies={"demo_persona": "ceo"},
    )
    assert response.status_code == 403


def test_create_motion_requires_confirmation() -> None:
    response = client.post(
        "/motions",
        json={
            "title": "Test",
            "text": "Test",
            "proposer": "chair",
            "closes_at": _future_iso(),
            "confirmed": False,
        },
        cookies={"demo_persona": "chair"},
    )
    assert response.status_code == 400


def test_non_director_cannot_vote(open_motion: int) -> None:
    response = client.post(
        f"/motions/{open_motion}/vote",
        params={"choice": "for", "confirmed": "true"},
        cookies={"demo_persona": "ceo"},
    )
    assert response.status_code == 403


def test_director_can_cast_and_recast_a_vote(open_motion: int) -> None:
    first = client.post(
        f"/motions/{open_motion}/vote",
        params={"choice": "against", "confirmed": "true"},
        cookies={"demo_persona": "ellis"},
    )
    assert first.status_code == 200
    assert first.json()["tally"] == {"for": 0, "against": 1, "abstain": 0}

    second = client.post(
        f"/motions/{open_motion}/vote",
        params={"choice": "for", "confirmed": "true"},
        cookies={"demo_persona": "ellis"},
    )
    assert second.status_code == 200
    # recast updates the same row, not a duplicate
    assert second.json()["tally"] == {"for": 1, "against": 0, "abstain": 0}


def test_close_vote_denied_for_non_chair_sec(open_motion: int) -> None:
    response = client.post(
        f"/motions/{open_motion}/close",
        params={"confirmed": "true"},
        cookies={"demo_persona": "ellis"},
    )
    assert response.status_code == 403


def test_vote_after_close_is_rejected(open_motion: int) -> None:
    closed = client.post(
        f"/motions/{open_motion}/close",
        params={"confirmed": "true"},
        cookies={"demo_persona": "chair"},
    )
    assert closed.status_code == 200

    response = client.post(
        f"/motions/{open_motion}/vote",
        params={"choice": "for", "confirmed": "true"},
        cookies={"demo_persona": "ellis"},
    )
    assert response.status_code == 409
