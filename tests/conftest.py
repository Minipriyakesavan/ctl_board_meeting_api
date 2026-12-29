"""Shared test setup. Integration tests need real Postgres at head.

The UAT sample meeting is gone from the database, so tests that need a scheduled meeting get a
fresh one with the same shape (January 29, 2026, 14-day lead time, CFO/CIO/CGO reports requested)
from `test_meeting`, deleted again afterwards.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.models.action_item import ActionItemDone
from app.models.agenda import AgendaItem, AgendaVersion
from app.models.live_notes import LiveNotes
from app.models.meeting import Meeting
from app.models.minutes_approval import MinutesApproval
from app.models.personal_note import PersonalNote
from app.models.report import ReportPack, ReportRequest
from app.models.report_file import ReportFile
from app.models.user import UserSession
from app.repositories.report_repository import ReportRepository
from app.repositories.user_repository import UserRepository
from app.services import real_meetings
from app.services.reports import EXECUTIVES
from app.services.users import hash_token

TEST_MEETING = "board-meeting-jan-29-2026"
_CHILDREN = (
    ActionItemDone,
    PersonalNote,
    MinutesApproval,
    LiveNotes,
    ReportFile,
    ReportPack,
    ReportRequest,
    AgendaVersion,
    AgendaItem,
)


def drop_meeting(meeting_id: str) -> None:
    db = get_sessionmaker()()
    for model in _CHILDREN:
        db.execute(delete(model).where(model.meeting_id == meeting_id))
    db.execute(delete(Meeting).where(Meeting.id == meeting_id))
    db.commit()
    db.close()


@pytest.fixture(autouse=True, scope="session")
def signed_in_personas():
    """Tests sign in with cookie `demo_persona=<persona id>`. Give each user a real session row
    whose token is their id (test database only) — the app itself has no shortcut for this."""
    db = get_sessionmaker()()
    repo = UserRepository(db)
    keys = [hash_token(u.id) for u in repo.list_all()]
    db.execute(delete(UserSession).where(UserSession.token_hash.in_(keys)))
    db.commit()
    t = datetime.now(UTC) + timedelta(hours=6)  # far enough ahead that a long test run never idles out
    for u in repo.list_all():
        db.add(UserSession(token_hash=hash_token(u.id), user_id=u.id, created_at=t, last_seen_at=t))
    db.commit()
    yield
    db.execute(delete(UserSession).where(UserSession.token_hash.in_(keys)))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def show_every_meeting(monkeypatch):
    """Tests were written against every meeting being listed; test_go_live checks the real cutoff."""
    monkeypatch.setattr(real_meetings, "SHOW_FROM", date(2000, 1, 1))


@pytest.fixture
def test_meeting():
    drop_meeting(TEST_MEETING)
    db = get_sessionmaker()()
    db.add(
        Meeting(
            id=TEST_MEETING,
            title="January 2026 Board Meeting",
            meeting_date=date(2026, 1, 29),
            start_time="13:00",
            agenda_lead_days=14,
            created_by="sec",
        )
    )
    db.commit()
    ReportRepository(db).create_requests(TEST_MEETING, EXECUTIVES)
    db.close()
    yield TEST_MEETING
    drop_meeting(TEST_MEETING)
