"""'Send to' on the meeting page (client request, Dec 2026): a report uploaded there goes to the
people its sender chooses. They get a notice until they open the file; a returned report's
notices go. Needs a real Postgres at head; the meeting comes from `test_meeting`."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
R = f"/scheduled-meetings/{JAN}/reports"
PDF = b"%PDF-1.7\n% board report\n"


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def setup(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    monkeypatch.delenv("SMTP_HOST", raising=False)


def upload(persona: str, path: str = "mine/files") -> int:
    r = as_(persona).post(f"{R}/{path}", files={"file": ("Q4.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return int(r.json()["id"])


def submit(persona: str, file_id: int, to: list[str] | None):
    body = {"document_ids": [], "file_ids": [file_id], "summary": "Q4", "confirmed": True}
    if to is not None:
        body["recipients"] = to
    return as_(persona).post(f"{R}/mine", json=body)


def notices(persona: str) -> list[str]:
    return [n["text"] for n in as_(persona).get("/me/pending").json()["notices"] if "sent you" in n["text"]]


def test_the_people_chosen_get_a_notice_until_they_open_the_file() -> None:
    f = upload("cfo")
    out = submit("cfo", f, ["chair", "ellis", "cfo", "chair"])  # self and repeats dropped
    assert out.status_code == 200, out.text
    assert out.json()["sent_to"] == "C.K. Satyapriya, Bob Grote"
    assert as_("cfo").get(f"{R}/mine").json()["sent_to"] == "C.K. Satyapriya, Bob Grote"
    text = "Ali Jamshidi sent you a report for the"
    assert any(text in n for n in notices("chair"))
    assert any(text in n for n in notices("ellis"))
    assert not notices("ceo") and not notices("greene")  # not chosen
    link = next(n["link"] for n in as_("chair").get("/me/pending").json()["notices"] if text in n["text"])
    assert link == f"/documents?file={f}"
    assert as_("chair").get(f"/report-files/{f}/preview").status_code == 200
    assert not notices("chair")  # opened
    assert any(text in n for n in notices("ellis"))  # still waiting for Bob


def test_nobody_chosen_or_someone_unknown_is_refused() -> None:
    f = upload("cfo")
    assert submit("cfo", f, []).status_code == 400
    assert submit("cfo", f, ["cfo"]).status_code == 400  # only yourself
    assert submit("cfo", f, ["nobody"]).status_code == 400
    assert as_("cfo").get(f"{R}/mine").json()["status"] == "requested"  # nothing was sent


def test_without_a_choice_it_goes_to_the_coo() -> None:
    assert submit("cio", upload("cio"), None).json()["sent_to"] == "Joe Warino"
    assert notices("coo") and not notices("ceo")


def test_a_returned_report_takes_its_notices_back() -> None:
    submit("cgo", upload("cgo"), ["ellis"])
    assert notices("ellis")
    assert as_("coo").post(f"{R}/cgo/return", json={"reason": "Add cash flow"}).status_code == 200
    assert not notices("ellis")


def test_the_consolidated_report_goes_to_the_people_chosen() -> None:
    cover = upload("coo", "consolidated/files")
    body = {"cover_file_id": cover, "confirmed": True, "recipients": ["sec", "greene"]}
    out = as_("coo").post(f"{R}/send", json=body)
    assert out.status_code == 200, out.text
    assert out.json()["sent_to"] == "Jessica Donley, John Rose"
    text = "Joe Warino sent you the consolidated report for the"
    assert any(text in n for n in notices("sec")) and any(text in n for n in notices("greene"))
    assert as_("coo").get(R).json()["pack"]["sent_to"] == "Jessica Donley, John Rose"
    assert as_("greene").get(f"/report-files/{cover}").status_code == 200
    assert not notices("greene")


def test_flag_off_the_send_endpoints_are_gone(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert submit("cfo", 1, ["chair"]).status_code == 404
