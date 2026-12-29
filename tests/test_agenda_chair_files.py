"""CR-01: chair and secretary upload supporting documents to an agenda; role matrix + flag guard.

Tests:
- Flag off: upload and delete both return 404.
- Chair and secretary share the files: either uploads, lists, opens, attaches and deletes.
- Everyone else gets 404 on upload and delete.
- Uploading a .txt file returns 400, not 500 (ReportError forwarded correctly).
- Chair upload returns 200; that file can be attached to an item.
- A random file_id (not from pack, not from chair) still returns 409 on attach.
- Deleting a file while it is attached to an item returns 409.
- Board member downloading the file before publish gets 403; after publish gets 200.
Needs real Postgres at head. Uses a fresh future meeting to avoid live-DB collisions.
"""

import io
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.meeting import Meeting
from app.routers.demo import PERSONAS

client = TestClient(app)

MEETING_ID = "board-meeting-mar-15-2099"
BASE_MTG = "/scheduled-meetings"
AGENDA = f"{BASE_MTG}/{MEETING_ID}/agenda"
FILES = f"{AGENDA}/files"


def _clean() -> None:
    db = get_sessionmaker()()
    db.execute(delete(Meeting).where(Meeting.id == MEETING_ID))
    db.commit()
    db.close()


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("APP_TODAY", "2026-01-05")
    _clean()
    as_("chair").post(
        BASE_MTG,
        json={"title": "March 2099 Board Meeting", "meeting_date": "2099-03-15", "start_time": "14:00"},
    )
    yield
    _clean()


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


def _pdf(name: str = "test.pdf") -> dict:
    data = b"%PDF-1.4 test"
    return {"file": (name, io.BytesIO(data), "application/pdf")}


# --- flag guard -----------------------------------------------------------

def test_flag_off_upload_is_404() -> None:
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        r = as_("chair").post(FILES, files=_pdf())
        assert r.status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


def test_flag_off_delete_is_404() -> None:
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        r = as_("chair").post(f"{FILES}/999/delete")
        assert r.status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


# --- role matrix ----------------------------------------------------------

def test_sec_upload_succeeds() -> None:
    r = as_("sec").post(FILES, files=_pdf("sec_notes.pdf"))
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "sec_notes.pdf"


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("chair", "sec")])
def test_non_editor_upload_is_404(persona: str) -> None:
    # Non-editors: spec says return 404 (don't reveal the draft exists).
    r = as_(persona).post(FILES, files=_pdf())
    assert r.status_code == 404, f"{persona}: {r.status_code}"


def test_sec_deletes_a_chair_file() -> None:
    # Supporting documents belong to the agenda, so either editor can remove an unattached one.
    up = as_("chair").post(FILES, files=_pdf()).json()
    r = as_("sec").post(f"{FILES}/{up['id']}/delete")
    assert r.status_code == 200


@pytest.mark.parametrize("persona", [p for p in PERSONAS if p not in ("chair", "sec")])
def test_non_editor_delete_is_404(persona: str) -> None:
    up = as_("chair").post(FILES, files=_pdf()).json()
    r = as_(persona).post(f"{FILES}/{up['id']}/delete")
    assert r.status_code == 404, f"{persona}: {r.status_code}"


# --- validation -----------------------------------------------------------

def test_upload_txt_returns_400() -> None:
    r = as_("chair").post(FILES, files={"file": ("bad.txt", io.BytesIO(b"hello"), "text/plain")})
    assert r.status_code == 400


# --- happy path -----------------------------------------------------------

def test_chair_upload_and_attach() -> None:
    # Add an item to the agenda first.
    item_r = as_("chair").post(
        f"{AGENDA}/items",
        params={"title": "Budget Review", "presenter": "Chair", "minutes": 20, "item_type": "decision"},
    )
    assert item_r.status_code == 200, item_r.text
    item_id = item_r.json()["id"]

    # Upload a file.
    up = as_("chair").post(FILES, files=_pdf("budget_summary.pdf"))
    assert up.status_code == 200, up.text
    file_id = up.json()["id"]
    assert up.json()["name"] == "budget_summary.pdf"

    # GET agenda now includes the file in chair_files.
    agenda = as_("chair").get(AGENDA).json()
    assert any(f["id"] == file_id for f in agenda.get("chair_files", []))

    # Attach the file to the item.
    attach_r = as_("chair").post(
        f"{AGENDA}/items/{item_id}/papers",
        json={"file_id": file_id},
    )
    assert attach_r.status_code == 200, attach_r.text
    papers = attach_r.json().get("papers", [])
    assert any(p.get("file_id") == file_id for p in papers)


def test_random_file_id_returns_409_on_attach() -> None:
    item_r = as_("chair").post(
        f"{AGENDA}/items",
        params={"title": "Any Item", "presenter": "Chair", "minutes": 10, "item_type": "discussion"},
    )
    item_id = item_r.json()["id"]

    r = as_("chair").post(
        f"{AGENDA}/items/{item_id}/papers",
        json={"file_id": 999999},
    )
    assert r.status_code == 409


# --- delete guards --------------------------------------------------------

def test_delete_attached_file_is_409() -> None:
    item_r = as_("chair").post(
        f"{AGENDA}/items",
        params={"title": "Attached Item", "presenter": "Chair", "minutes": 10, "item_type": "discussion"},
    )
    item_id = item_r.json()["id"]

    up = as_("chair").post(FILES, files=_pdf("attached.pdf"))
    file_id = up.json()["id"]

    as_("chair").post(f"{AGENDA}/items/{item_id}/papers", json={"file_id": file_id})

    r = as_("chair").post(f"{FILES}/{file_id}/delete")
    assert r.status_code == 409


def test_delete_unattached_file_succeeds() -> None:
    up = as_("chair").post(FILES, files=_pdf("loose.pdf"))
    file_id = up.json()["id"]

    r = as_("chair").post(f"{FILES}/{file_id}/delete")
    assert r.status_code == 200

    # File gone from chair_files.
    agenda = as_("chair").get(AGENDA).json()
    assert not any(f["id"] == file_id for f in agenda.get("chair_files", []))


# --- shared between chair and secretary -----------------------------------

def test_editors_share_supporting_documents() -> None:
    item_id = as_("sec").post(
        f"{AGENDA}/items",
        params={"title": "Shared Item", "presenter": "Chair", "minutes": 10, "item_type": "discussion"},
    ).json()["id"]
    sec_file = as_("sec").post(FILES, files=_pdf("from_sec.pdf")).json()["id"]
    chair_file = as_("chair").post(FILES, files=_pdf("from_chair.pdf")).json()["id"]

    for persona in ("chair", "sec"):
        listed = {f["id"] for f in as_(persona).get(AGENDA).json()["chair_files"]}
        assert {sec_file, chair_file} <= listed, persona

    # Each editor opens the other's draft file before the agenda is published.
    assert as_("chair").get(f"/report-files/{sec_file}").status_code == 200
    assert as_("sec").get(f"/report-files/{chair_file}").status_code == 200
    assert as_("ellis").get(f"/report-files/{sec_file}").status_code == 404

    r = as_("sec").post(f"{AGENDA}/items/{item_id}/papers", json={"file_id": sec_file})
    assert r.status_code == 200, r.text
    r = as_("sec").post(f"{AGENDA}/items/{item_id}/papers", json={"file_id": chair_file})
    assert r.status_code == 200, r.text


# --- download access before/after publish ---------------------------------

def test_board_member_cannot_download_before_publish() -> None:
    # The download endpoint returns 404 for denied access by design (spec 10).
    up = as_("chair").post(FILES, files=_pdf("pre_publish.pdf"))
    file_id = up.json()["id"]

    r = as_("ellis").get(f"/report-files/{file_id}")
    assert r.status_code == 404


def test_board_member_can_download_after_publish() -> None:
    item_r = as_("chair").post(
        f"{AGENDA}/items",
        params={"title": "Publish Item", "presenter": "Chair", "minutes": 10, "item_type": "discussion"},
    )
    item_id = item_r.json()["id"]

    up = as_("chair").post(FILES, files=_pdf("post_publish.pdf"))
    file_id = up.json()["id"]

    as_("chair").post(f"{AGENDA}/items/{item_id}/papers", json={"file_id": file_id})
    as_("chair").post(f"{AGENDA}/publish", params={"confirmed": True})

    r = as_("ellis").get(f"/report-files/{file_id}")
    assert r.status_code == 200
