"""Executives upload report files; the CEO/COO upload the consolidated report (spec 10, CR-01).
Needs a real Postgres at head. The meeting comes fresh from `test_meeting` (tests/conftest.py)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers.demo import PERSONAS
from app.services import reports as svc

client = TestClient(app)
JAN = "board-meeting-jan-29-2026"
M = f"/scheduled-meetings/{JAN}"
R = f"{M}/reports"
PDF = b"%PDF-1.7\n% board report\n"
DOCX = b"PK\x03\x04" + b"\x00" * 30


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture(autouse=True)
def clean(monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")


def upload(persona: str, name: str, data: bytes):
    return as_(persona).post(f"{R}/mine/files", files={"file": (name, data, "application/octet-stream")})


def upload_consolidated(persona: str = "coo", name: str = "Consolidated board report.pdf"):
    return as_(persona).post(
        f"{R}/consolidated/files", files={"file": (name, PDF, "application/octet-stream")}
    )


def cover_id() -> int:
    r = upload_consolidated()
    assert r.status_code == 200, r.text
    return int(r.json()["id"])


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("report.exe", b"MZ..", 400),
        ("report.pdf", DOCX, 400),  # extension says PDF, bytes say zip
        ("report.docx", PDF, 400),
        ("report.pdf", b"", 400),
        ("report.pdf", b"%PDF" + b"x" * svc.MAX_UPLOAD_BYTES, 413),
    ],
)
def test_bad_files_are_refused(name, data, code) -> None:
    assert upload("cfo", name, data).status_code == code


def test_upload_submit_send_attach_publish_and_who_can_download() -> None:
    r = upload("cfo", "../../etc/CFO Report Q4.pdf", PDF)
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["name"] == "CFO Report Q4.pdf"  # path stripped
    url = f"/report-files/{f['id']}"

    def who_can_download() -> set[str]:
        return {p for p in PERSONAS if as_(p).get(url).status_code == 200}

    # Uploaded, not yet submitted: the uploader and the COO only (the CEO writes reports now).
    assert who_can_download() == {"cfo", "coo"}
    body = {"document_ids": [], "file_ids": [f["id"]], "summary": "Q4 finances", "confirmed": True}
    assert as_("cio").post(f"{R}/mine", json=body).status_code == 400  # not the CIO's upload
    assert as_("cfo").post(f"{R}/mine", json=body).status_code == 200
    assert as_("coo").get(R).json()["requests"][1]["files"] == [f | {"size": len(PDF)}]
    # Submitted: a board paper for the meeting, so the whole board (the Documents folder).
    assert who_can_download() == set(PERSONAS)
    pdf = as_("cfo").get(url)
    assert pdf.content == PDF
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith('inline; filename="CFO Report Q4.pdf"')

    as_("coo").post(f"{R}/cfo/accept")
    assert (
        as_("coo").post(f"{R}/send", json={"cover_file_id": cover_id(), "confirmed": True}).status_code == 200
    )
    assert upload("cfo", "late.pdf", PDF).status_code == 409
    assert as_("cfo").post(f"{R}/mine/files/{f['id']}/delete").status_code == 409
    assert who_can_download() == set(PERSONAS)
    pack = as_("chair").get(f"{R}/pack").json()
    assert pack["cover_file"]["name"] == "Consolidated board report.pdf"
    assert [x["name"] for x in pack["files"]] == ["Consolidated board report.pdf", "CFO Report Q4.pdf"]

    item = (
        as_("chair")
        .post(
            f"{M}/agenda/items",
            params={"title": "Finance", "presenter": "Ali Jamshidi", "minutes": 15, "item_type": "report"},
        )
        .json()["id"]
    )
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": f["id"]}).status_code == 200
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    assert who_can_download() == set(PERSONAS)
    paper = as_("ellis").get(f"{M}/agenda").json()["items"][0]["papers"][0]
    assert paper == {"file_id": f["id"], "name": "CFO Report Q4.pdf"}

    # Detach by file id.
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers/{f['id']}/delete?kind=file").status_code == 200


def test_attach_needs_exactly_one_report_and_a_received_file() -> None:
    f = upload("cfo", "x.pdf", PDF).json()
    item = (
        as_("chair")
        .post(
            f"{M}/agenda/items", params={"title": "A", "presenter": "B", "minutes": 5, "item_type": "report"}
        )
        .json()["id"]
    )
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={}).status_code == 400
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": f["id"]}).status_code == 409


def test_remove_an_upload_before_acceptance() -> None:
    f = upload("cgo", "draft.docx", DOCX).json()
    assert as_("cfo").post(f"{R}/mine/files/{f['id']}/delete").status_code == 404  # not theirs
    assert as_("cgo").post(f"{R}/mine/files/{f['id']}/delete").status_code == 200
    assert as_("cgo").get(f"/report-files/{f['id']}").status_code == 404


def test_consolidated_report_is_uploaded_sent_attached_and_opened() -> None:
    cover = cover_id()
    url = f"/report-files/{cover}"
    assert {p for p in PERSONAS if as_(p).get(url).status_code == 200} == {"coo"}
    item = (
        as_("chair")
        .post(
            f"{M}/agenda/items",
            params={"title": "Reports", "presenter": "B", "minutes": 5, "item_type": "report"},
        )
        .json()["id"]
    )
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cover}).status_code == 409
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": cover, "confirmed": True}).status_code == 200
    assert upload_consolidated().status_code == 409  # sent: no more changes
    assert as_("chair").get(url).status_code == 200
    assert as_("chair").post(f"{M}/agenda/items/{item}/papers", json={"file_id": cover}).status_code == 200
    as_("chair").post(f"{M}/agenda/publish", params={"confirmed": True})
    assert as_("ellis").get(url).status_code == 200


def test_send_needs_a_consolidated_report_from_the_ceo_or_coo() -> None:
    exec_file = upload("cfo", "cfo.pdf", PDF).json()["id"]
    assert as_("coo").post(f"{R}/send", json={"confirmed": True}).status_code == 400
    assert (
        as_("coo").post(f"{R}/send", json={"cover_file_id": exec_file, "confirmed": True}).status_code == 400
    )
    assert as_("coo").post(f"{R}/send", json={"cover_file_id": 999999, "confirmed": True}).status_code == 400


@pytest.mark.parametrize("persona", list(PERSONAS))
def test_only_the_ceo_and_coo_upload_the_consolidated_report(persona) -> None:
    code = upload_consolidated(persona).status_code
    assert code == (200 if persona in svc.CONSOLIDATORS else 404)


@pytest.mark.parametrize("persona", list(PERSONAS))
def test_only_executives_upload(persona) -> None:
    code = upload(persona, "x.pdf", PDF).status_code
    assert code == (200 if persona in svc.EXECUTIVES else 404)


def test_clean_filename() -> None:
    assert svc.clean_filename("C:\\Users\\me\\Board.pdf") == "Board.pdf"
    assert svc.clean_filename("a" * 300 + ".pdf").endswith(".pdf")
    assert len(svc.clean_filename("a" * 300 + ".pdf")) == 150
    with pytest.raises(svc.ReportError):
        svc.clean_filename("  ")


def test_a_report_sent_from_the_meeting_page_is_listed_in_generate_report_too() -> None:
    f = upload("cfo", "CFO Report Q4.pdf", PDF).json()
    body = {
        "document_ids": [],
        "file_ids": [f["id"]],
        "summary": "Q4",
        "confirmed": True,
        "recipients": ["coo"],
    }
    assert as_("cfo").post(f"{R}/mine", json=body).status_code == 200

    listed = as_("coo").get("/assistant/reports").json()["from_meeting_page"]
    row = next(x for x in listed if x["meeting_id"] == JAN)
    assert row["kind"] == "report"
    assert row["sender_name"] == PERSONAS["cfo"]["name"]
    assert row["file_id"] == f["id"]
    assert row["sent_at"]  # ISO, so Generate report can list everything newest first
    # Only the people it went to: the CEO was not chosen this time.
    assert all(
        x["meeting_id"] != JAN for x in as_("chair").get("/assistant/reports").json()["from_meeting_page"]
    )
