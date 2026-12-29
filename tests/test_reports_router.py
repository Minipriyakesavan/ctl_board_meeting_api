"""Executive reports on a scheduled meeting (spec 10, CR-01): request, submit, return, accept,
send the pack, attach to the agenda. Needs a real Postgres at head. The meeting comes fresh from
`test_meeting` (tests/conftest.py), with CFO/CIO/CGO reports requested.
"""

import pytest
from fastapi.testclient import TestClient

from app.database import get_sessionmaker
from app.main import app
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.routers.demo import PERSONAS
from app.services import reports as svc

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"
R = f"{M}/reports"
PDF = b"%PDF-1.7\n% board report\n"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def upload(persona: str, name: str) -> int:
    path = "consolidated/files" if persona in svc.CONSOLIDATORS else "mine/files"
    r = as_(persona).post(f"{R}/{path}", files={"file": (name, PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return int(r.json()["id"])


def submit(persona: str, file_id: int, confirmed: bool = True) -> int:
    body = {"file_ids": [file_id], "summary": f"{persona} update", "confirmed": confirmed}
    return as_(persona).post(f"{R}/mine", json=body).status_code


def test_a_new_meeting_starts_with_every_report_requested() -> None:
    coo = as_("coo").get(R).json()
    assert coo["due"] == "January 8, 2026"
    # The CEO writes one too (17 Dec 2026): Joe reviews Hassan's report like the others'.
    assert [(r["executive"], r["status"]) for r in coo["requests"]] == [
        ("ceo", "requested"),
        ("cfo", "requested"),
        ("cio", "requested"),
        ("cgo", "requested"),
    ]
    assert (coo["received"], coo["total"], coo["pack"]) == (0, 4, None)
    assert "suggested_cover" not in coo
    assert as_("ceo").get(R).status_code == 404  # the CEO no longer reviews
    assert as_("ceo").get(f"{R}/mine").json()["status"] == "requested"


def bell(who: str) -> list[str]:
    """What is listed under this person's bell."""
    return [n["text"] for n in as_(who).get("/me/pending").json()["notices"]]


def test_full_journey_to_a_published_agenda() -> None:
    # The CFO's Home says the report is due.
    assert "Your January 2026 Board Meeting report is due on January 8, 2026" in [
        a["text"] for a in as_("cfo").get("/home").json()["attention"]
    ]
    cfo_file = upload("cfo", "CFO Report.pdf")
    assert submit("cfo", cfo_file, confirmed=False) == 400
    assert submit("cfo", cfo_file) == 200
    assert bell("coo") != []  # the CFO's report reached the COO
    assert as_("ceo").post(f"{R}/cfo/return", json={"reason": "x"}).status_code == 404  # not a reviewer

    # COO returns it; the CFO sees why and resubmits.
    assert as_("coo").post(f"{R}/cfo/return", json={"reason": " "}).status_code == 400
    assert (
        as_("coo").post(f"{R}/cfo/return", json={"reason": "Please add the Q4 cash flow"}).status_code == 200
    )
    mine = as_("cfo").get(f"{R}/mine").json()
    assert (mine["status"], mine["return_reason"]) == ("returned", "Please add the Q4 cash flow")
    assert "Your report was returned: Please add the Q4 cash flow" in [
        a["text"] for a in as_("cfo").get("/home").json()["attention"]
    ]
    assert "Your report was returned: Please add the Q4 cash flow" in bell("cfo")
    assert submit("cfo", cfo_file) == 200
    assert submit("cio", upload("cio", "CIO Report.pdf")) == 200

    # COO accepts two; the CFO can no longer replace an accepted report.
    for exec_ in ("cfo", "cio"):
        assert as_("coo").post(f"{R}/{exec_}/accept").status_code == 200
    assert submit("cfo", cfo_file) == 409

    # Chair can't see or attach anything before the pack is sent.
    assert as_("chair").get(f"{R}/pack").status_code == 404
    item = (
        as_("chair")
        .post(
            f"{M}/agenda/items",
            params={
                "title": "Status of the Company",
                "presenter": "Hassan Zahran",
                "minutes": 15,
                "item_type": "report",
            },
        )
        .json()["id"]
    )
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cfo_file}).status_code == 409

    # COO uploads the consolidated report and sends; the CGO report wasn't accepted.
    cover = upload("coo", "Consolidated board report.pdf")
    assert as_("ceo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code == 404
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": False}).status_code == 400
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code == 200
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code == 409
    assert submit("cgo", cfo_file) == 409  # too late: the pack is sent
    pack = as_("chair").get(f"{R}/pack").json()
    assert pack["sent_by"] == "Joe Warino"
    assert bell("chair") != []  # the consolidated report reached the chair
    assert pack["not_included"] == ["CEO", "CGO"]
    assert pack["cover_file"]["id"] == cover
    assert [f["id"] for f in pack["files"]][0] == cover
    assert "Reports received from Joe Warino" in str(as_("chair").get("/home").json()["attention"])

    # Chair attaches the consolidated report and publishes; a director sees the paper.
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cover}).status_code == 200
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cover}).status_code == 409
    assert as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True}).status_code == 200
    published = as_("ellis").get(f"{M}/agenda").json()["items"][0]
    assert published["papers"] == [{"file_id": cover, "name": "Consolidated board report.pdf"}]
    assert as_("ellis").get(f"/real-meetings/{JAN}").json()["agenda"][0]["papers"][0]["file_id"] == cover
    assert "Reports received" not in str(as_("chair").get("/home").json()["attention"])

    # Detach, and the change shows as unpublished; then the lock stops attaching.
    assert as_("sec").post(f"{M}/agenda/items/{item}/papers/{cover}/delete?kind=file").status_code == 200
    assert as_("chair").get(f"{M}/agenda").json()["has_unpublished_changes"] is True
    db = get_sessionmaker()()
    MinutesApprovalRepository(db).save(JAN, "approved", None, "chair")
    db.close()
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cover}).status_code == 409


def test_publishing_without_papers_does_not_look_changed() -> None:
    as_("chair").post(
        f"{M}/agenda/items", params={"title": "A", "presenter": "B", "minutes": 5, "item_type": "decision"}
    )
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    agenda = as_("chair").get(f"{M}/agenda").json()
    assert "papers" not in agenda["items"][0]
    assert agenda["has_unpublished_changes"] is False


@pytest.mark.parametrize("persona", list(PERSONAS))
def test_every_role(persona) -> None:
    """Executives: own report only. CEO/COO: review and send. Chair/secretary: the pack once
    sent, plus attaching. Everyone else: 404 on all of it."""
    me = as_(persona)
    expect_exec = 200 if persona in svc.EXECUTIVES else 404
    assert me.get(f"{R}/mine").status_code == expect_exec
    if persona in svc.EXECUTIVES:
        assert submit(persona, upload(persona, "mine.pdf")) == 200
    else:
        assert me.post(f"{R}/mine", json={"file_ids": [], "confirmed": True}).status_code == 404
    expect_cons = 200 if persona in svc.CONSOLIDATORS else 404
    assert as_(persona).get(R).status_code == expect_cons
    assert as_(persona).post(f"{R}/cgo/return", json={"reason": "Fix"}).status_code in (
        (200, 409) if persona in svc.CONSOLIDATORS else (404,)
    )
    cover = upload("coo", "c.pdf")
    assert (
        as_(persona).post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code
        == expect_cons
    )
    pack_code = as_(persona).get(f"{R}/pack").status_code
    assert pack_code == (200 if persona in svc.CONSOLIDATORS else 404)
    assert as_(persona).post(f"{R}/reset").status_code in (404, 405)  # no reset any more


def test_the_received_consolidated_report_is_the_first_suggestion() -> None:
    assert as_("chair").get(f"{M}/agenda/suggestions").json() == []  # nothing sent yet
    cover = upload("coo", "CTL Consolidated Feb 2027.pdf")
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code == 200
    first = as_("chair").get(f"{M}/agenda/suggestions").json()[0]
    assert first["title"] == "Consolidated executive report"
    assert first["paper"] == {"file_id": cover, "name": "CTL Consolidated Feb 2027.pdf"}
    assert first["presenter"] == "Joe Warino" and "Joe Warino" in first["why"]

    item = as_("chair").post(f"{M}/agenda/suggestions/{first['id']}/accept").json()
    assert item["papers"] == [{"file_id": cover, "name": "CTL Consolidated Feb 2027.pdf"}]
    assert first["on_agenda"] is False
    # Still listed while it's in the executives' reports, but marked and can't be added twice.
    [again] = as_("chair").get(f"{M}/agenda/suggestions").json()
    assert (again["id"], again["on_agenda"]) == ("c-pack", True)
    assert as_("chair").post(f"{M}/agenda/suggestions/c-pack/accept").status_code == 409
