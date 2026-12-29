"""Agenda endpoints for a scheduled meeting (spec 03 + CR-01). Needs a real Postgres at head.
The meeting comes fresh from the `test_meeting` fixture (tests/conftest.py)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import get_sessionmaker
from app.main import app
from app.models.audit import AuditLog
from app.models.meeting import Meeting
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.repositories.report_repository import ReportRepository
from app.routers.demo import PERSONAS
from tests.conftest import drop_meeting

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
BASE = f"/scheduled-meetings/{JAN}/agenda"
OTHERS = [p for p in PERSONAS if p not in ("chair", "sec")]


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def add(title: str, minutes: int = 10, persona: str = "chair") -> int:
    r = as_(persona).post(
        f"{BASE}/items",
        params={"title": title, "presenter": "C.K. Satyapriya", "minutes": minutes, "item_type": "decision"},
    )
    assert r.status_code == 200, r.text
    return int(r.json()["id"])


def titles(persona: str = "chair") -> list[str]:
    return [i["title"] for i in as_(persona).get(BASE).json()["items"]]


def test_build_reorder_publish_edit_republish(monkeypatch) -> None:
    db = get_sessionmaker()()
    start_id = db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))
    db.close()

    add("Approval of the Agenda", 5)
    add("Strategic Plan Update", 30, persona="sec")
    third = add("Status of the Company", 15)
    editor = as_("chair").get(BASE).json()
    assert [i["start_time"] for i in editor["items"]] == ["1:00 PM", "1:05 PM", "1:35 PM"]
    assert editor["publish"]["text"] == "Publish by January 15, 2026 so the board has two weeks to prepare."
    assert editor["published_version"] is None

    # Before the first publish everyone else gets 404, and the meeting page shows no agenda.
    assert as_("ellis").get(BASE).status_code == 404
    assert as_("ellis").get(f"/real-meetings/{JAN}").json()["agenda"] == []
    assert any(
        "Publish the January 2026 Board Meeting agenda" in a["text"]
        for a in as_("chair").get("/home").json()["attention"]
    )

    # Move up / move down: start times follow.
    assert as_("chair").post(f"{BASE}/move", params={"from_index": 2, "to_index": 0}).status_code == 200
    assert titles() == ["Status of the Company", "Approval of the Agenda", "Strategic Plan Update"]
    assert as_("chair").get(BASE).json()["items"][1]["start_time"] == "1:15 PM"

    assert as_("chair").post(f"{BASE}/publish", params={"confirmed": False}).status_code == 400
    assert as_("chair").post(f"{BASE}/publish", params={"confirmed": True}).json() == {"version": 1}
    assert as_("chair").post(f"{BASE}/publish", params={"confirmed": True}).status_code == 409  # no change

    director = as_("ellis").get(BASE).json()
    assert (director["can_edit"], director["published_version"]) == (False, 1)
    page = as_("ellis").get(f"/real-meetings/{JAN}").json()
    assert page["status"] == "Agenda published"
    assert page["time_range"] == "1:00 PM – 1:50 PM"
    assert as_("ellis").get("/home").json()["next_meeting"]["published"] is True
    assert not any("Publish the" in a["text"] for a in as_("chair").get("/home").json()["attention"])

    # Editing after publishing stays private until the chair republishes.
    as_("chair").post(
        f"{BASE}/items/{third}",
        params={
            "title": "Status of the Company (CEO)",
            "presenter": "Hassan Zahran",
            "minutes": 20,
            "item_type": "report",
        },
    )
    assert as_("chair").get(BASE).json()["has_unpublished_changes"] is True
    assert "Status of the Company" in [i["title"] for i in as_("ellis").get(BASE).json()["items"]]

    assert as_("sec").post(f"{BASE}/publish", params={"confirmed": True}).json() == {"version": 2}
    assert "Status of the Company (CEO)" in [i["title"] for i in as_("ellis").get(BASE).json()["items"]]
    as_("chair").post(f"{BASE}/items/{third}/delete")
    assert as_("chair").post(f"{BASE}/publish", params={"confirmed": True}).json() == {"version": 3}

    # Two republishes leave three viewable versions, for everyone.
    assert [v["version"] for v in as_("ellis").get(BASE).json()["versions"]] == [1, 2, 3]
    v1 = as_("cfo").get(f"{BASE}/versions/1").json()
    assert [i["title"] for i in v1["items"]] == [
        "Status of the Company",
        "Approval of the Agenda",
        "Strategic Plan Update",
    ]
    assert as_("cfo").get(f"{BASE}/versions/9").status_code == 404

    db = get_sessionmaker()()
    sentences = [
        r.sentence
        for r in db.query(AuditLog)
        .filter(AuditLog.target == JAN, AuditLog.id > start_id)
        .order_by(AuditLog.id)
    ]
    db.close()
    assert sentences == [
        'C.K. Satyapriya added "Approval of the Agenda" to the January 2026 Board Meeting agenda',
        'Jessica Donley added "Strategic Plan Update" to the January 2026 Board Meeting agenda',
        'C.K. Satyapriya added "Status of the Company" to the January 2026 Board Meeting agenda',
        'C.K. Satyapriya moved "Status of the Company" to position 1 on '
        "the January 2026 Board Meeting agenda",
        "C.K. Satyapriya published the January 2026 Board Meeting agenda (version 1)",
        'C.K. Satyapriya changed "Status of the Company (CEO)" on the January 2026 Board Meeting agenda',
        "Jessica Donley republished the January 2026 Board Meeting agenda (version 2)",
        'C.K. Satyapriya removed "Status of the Company (CEO)" from the January 2026 Board Meeting agenda',
        "C.K. Satyapriya republished the January 2026 Board Meeting agenda (version 3)",
    ]


PREVIOUS = "board-meeting-dec-01-2025"


@pytest.fixture
def previous_meeting():
    """An earlier scheduled meeting whose published agenda feeds the suggestions."""
    drop_meeting(PREVIOUS)
    db = get_sessionmaker()()
    db.add(
        Meeting(
            id=PREVIOUS,
            title="December 2025 Board Meeting",
            meeting_date=date(2025, 12, 1),
            start_time="13:00",
            created_by="chair",
        )
    )
    db.commit()
    items = [
        {
            "id": 901,
            "title": "Approval of the Agenda",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {"id": 902, "title": "CEO Report", "presenter": "Hassan Zahran", "minutes": 20, "type": "report"},
    ]
    AgendaRepository(db).add_version(PREVIOUS, items, "chair")
    db.close()
    yield
    drop_meeting(PREVIOUS)


def test_no_suggestions_without_a_previous_meeting() -> None:
    assert as_("chair").get(f"{BASE}/suggestions").json() == []


def test_suggestions_and_lead_time(previous_meeting) -> None:  # noqa: ARG001
    # Default: this meeting and the one before it — the previous meeting's items.
    sugs = as_("chair").get(f"{BASE}/suggestions").json()
    assert [s["title"] for s in sugs] == ["Approval of the Agenda", "CEO Report"]
    assert sugs[0]["why"] == "On the December 1, 2025 agenda."
    older = as_("chair").get(f"{BASE}/suggestions", params={"older": True}).json()
    assert "CEO Report" not in [s["title"] for s in older]  # not shown twice
    assert as_("chair").post(f"{BASE}/suggestions/{sugs[0]['id']}/accept").status_code == 200
    assert titles() == ["Approval of the Agenda"]
    assert sugs[0]["id"] not in [s["id"] for s in as_("chair").get(f"{BASE}/suggestions").json()]

    assert as_("sec").post(f"{BASE}/lead-days", params={"days": 21}).status_code == 200
    line = as_("chair").get(BASE).json()["publish"]
    assert line == {
        "publish_by": "January 8, 2026",
        "late": False,
        "text": "Publish by January 8, 2026 so the board has three weeks to prepare.",
    }
    assert as_("sec").post(f"{BASE}/lead-days", params={"days": 0}).status_code == 400


OLDER = "board-meeting-oct-01-2025"


def test_older_meetings_suggest_their_consolidated_reports_and_mom(previous_meeting) -> None:  # noqa: ARG001
    """Default: the previous meeting's items. "Older": per meeting before that (newest first) its
    consolidated report, then its minutes (MOM), never their whole agendas; adding one attaches it."""
    drop_meeting(OLDER)
    db = get_sessionmaker()()
    db.add(
        Meeting(
            id=OLDER,
            title="October 2025 Board Meeting",
            meeting_date=date(2025, 10, 1),
            start_time="13:00",
            created_by="chair",
        )
    )
    db.commit()
    AgendaRepository(db).add_version(
        OLDER,
        [{"id": 801, "title": "Office lease renewal", "presenter": "B", "minutes": 10, "type": "decision"}],
        "chair",
    )
    cover = ReportFileRepository(db).add(OLDER, "coo", "October pack.pdf", "application/pdf", b"%PDF-1.7")
    ReportRepository(db).send_pack(OLDER, None, cover.id, None, "coo")
    mom = ReportFileRepository(db).add(OLDER, "sec", "October 2025 minutes.docx", "application/pdf", b"PK")
    december = ReportFileRepository(db).add(
        PREVIOUS, "coo", "December pack.pdf", "application/pdf", b"%PDF-1.7"
    )
    ReportRepository(db).send_pack(PREVIOUS, None, december.id, None, "coo")
    db.close()
    try:
        current = as_("chair").get(f"{BASE}/suggestions").json()
        assert [s["title"] for s in current] == ["Approval of the Agenda", "CEO Report"]
        older = as_("chair").get(f"{BASE}/suggestions", params={"older": True}).json()
        assert all(
            s["title"].startswith(("Consolidated report from the ", "MOM report from the ")) for s in older
        )
        # The previous (December) meeting is in the default list, so its report isn't repeated here.
        assert "December pack.pdf" not in [s.get("paper", {}).get("name") for s in older]
        assert "Office lease renewal" not in [s["title"] for s in current + older]  # no 2-back agendas
        assert older[0]["title"] == "Consolidated report from the October 1, 2025 meeting"
        assert older[0]["paper"] == {"file_id": cover.id, "name": "October pack.pdf"}
        assert older[1]["title"] == "MOM report from the October 1, 2025 meeting"
        assert older[1]["from"] == "minutes" and older[1]["id"] == f"om-{OLDER}"
        assert older[1]["paper"] == {"file_id": mom.id, "name": "October 2025 minutes.docx"}
        assert len(older) <= 2 + 8  # plus the four 2025 meetings' report and MOM, if ingested here

        added = as_("chair").post(f"{BASE}/suggestions/{older[1]['id']}/accept").json()
        assert added["title"] == older[1]["title"] and added["papers"] == [older[1]["paper"]]

        added = as_("chair").post(f"{BASE}/suggestions/{older[0]['id']}/accept").json()
        assert added["papers"] == [{"file_id": cover.id, "name": "October pack.pdf"}]
        assert older[0]["id"] not in [
            s["id"] for s in as_("chair").get(f"{BASE}/suggestions", params={"older": True}).json()
        ]
        assert as_("ellis").get(f"{BASE}/suggestions", params={"older": True}).status_code == 404
    finally:
        drop_meeting(OLDER)


def test_late_line_and_empty_publish(monkeypatch) -> None:
    monkeypatch.setenv("APP_TODAY", "2026-01-17")
    assert as_("chair").get(BASE).json()["publish"]["late"] is True
    assert as_("chair").post(f"{BASE}/publish", params={"confirmed": True}).status_code == 400  # no items


def test_switch_off_hides_the_agenda(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("chair").get(BASE).status_code == 404


@pytest.mark.parametrize("persona", OTHERS)
def test_everyone_else_gets_404_on_every_change(persona) -> None:
    item = add("Approval of the Agenda")
    me = as_(persona)
    params = {"title": "X", "presenter": "Y", "minutes": 5, "item_type": "decision"}
    assert me.post(f"{BASE}/items", params=params).status_code == 404
    assert me.post(f"{BASE}/items/{item}", params=params).status_code == 404
    assert me.post(f"{BASE}/items/{item}/delete").status_code == 404
    assert me.post(f"{BASE}/move", params={"from_index": 0, "to_index": 0}).status_code == 404
    assert me.post(f"{BASE}/publish", params={"confirmed": True}).status_code == 404
    assert me.post(f"{BASE}/lead-days", params={"days": 10}).status_code == 404
    assert me.get(f"{BASE}/suggestions").status_code == 404
    assert me.post(f"{BASE}/suggestions/s-a1/accept").status_code == 404
    assert me.post(f"{BASE}/items/{item}/papers", json={"document_id": 1}).status_code == 404
    assert me.post(f"{BASE}/items/{item}/papers/1/delete").status_code == 404
    assert me.get(BASE).status_code == 404  # draft is hidden
    assert titles() == ["Approval of the Agenda"]  # nothing changed


def test_agenda_locks_once_the_minutes_are_approved() -> None:
    item = add("Approval of the Agenda")
    as_("chair").post(f"{BASE}/publish", params={"confirmed": True})
    db = get_sessionmaker()()
    MinutesApprovalRepository(db).save(JAN, "approved", None, "chair")
    db.close()
    try:
        assert as_("chair").get(BASE).json()["locked"] is True
        params = {"title": "X", "presenter": "Y", "minutes": 5, "item_type": "decision"}
        for persona in ("chair", "sec"):
            me = as_(persona)
            assert me.post(f"{BASE}/items", params=params).status_code == 409
            assert me.post(f"{BASE}/items/{item}", params=params).status_code == 409
            assert me.post(f"{BASE}/items/{item}/delete").status_code == 409
            assert me.post(f"{BASE}/move", params={"from_index": 0, "to_index": 0}).status_code == 409
            assert me.post(f"{BASE}/publish", params={"confirmed": True}).status_code == 409
            assert me.post(f"{BASE}/lead-days", params={"days": 10}).status_code == 409
            assert me.post(f"{BASE}/suggestions/s-a2/accept").status_code == 409
        detail = as_("chair").post(f"{BASE}/items", params=params).json()["detail"]
        assert detail == "The minutes are approved, so this agenda is locked as part of the record."
        assert titles() == ["Approval of the Agenda"]
        assert as_("chair").post(f"{BASE}/reset").status_code in (404, 405)  # no reset any more
    finally:
        db = get_sessionmaker()()
        MinutesApprovalRepository(db).delete(JAN)
        db.close()
