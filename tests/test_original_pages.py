"""Documents open on their original pages: GET /documents/{id}/pages gives a PDF (a PDF as it is,
an office file converted once and kept), for the same people who may open the file; marks can be
made on a page and notes edited. Needs real Postgres at head.

Who may do what: anyone signed in for a CTL-Docs document; an uploaded file only for those who may
open it (others 404); signed out 401; flag off 404."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import get_sessionmaker
from app.main import app
from app.models.document import Document
from app.models.document_note import DocumentNote
from app.models.rendition import DocumentRendition
from app.models.report_file import ReportFile
from app.routers.demo import PERSONAS
from app.services import renditions

client = TestClient(app)
PDF = b"%PDF-1.4\n% a test pdf\n"
DOCX = b"PK\x03\x04 a test docx"
OTHERS = [p for p in PERSONAS if p not in ("chair", "sec")]


def as_(persona: str) -> TestClient:
    client.cookies.set("demo_persona", persona)
    return client


@pytest.fixture()
def docs(tmp_path, monkeypatch, test_meeting):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    monkeypatch.setenv("CTL_DOCS_PATH", str(tmp_path))
    (tmp_path / "TEST").mkdir()
    (tmp_path / "TEST" / "pack.pdf").write_bytes(PDF)
    (tmp_path / "TEST" / "minutes.docx").write_bytes(DOCX)
    db = get_sessionmaker()()
    made = [
        Document(
            relative_path="TEST/pack.pdf", filename="pack.pdf", meeting="TEST", sha256="t1", status="indexed"
        ),
        Document(
            relative_path="TEST/minutes.docx",
            filename="minutes.docx",
            meeting="TEST",
            sha256="t2",
            status="indexed",
        ),
        Document(
            relative_path="TEST/gone.docx",
            filename="gone.docx",
            meeting="TEST",
            sha256="t3",
            status="indexed",
        ),
    ]
    db.add_all(made)
    # An upload only the secretary (who uploaded it), chair and COO/CEO may open.
    upload = ReportFile(
        meeting_id="board-meeting-jan-29-2026",
        uploaded_by="sec",
        filename="paper.docx",
        content_type="application/octet-stream",
        size=len(DOCX),
        data=DOCX,
    )
    db.add(upload)
    db.commit()
    ids = {d.filename: d.id for d in made} | {"upload": upload.id}
    yield ids
    db.execute(delete(Document).where(Document.id.in_([d.id for d in made])))
    db.execute(delete(DocumentRendition))
    db.execute(delete(DocumentNote).where(DocumentNote.document_key.like("TEST%")))
    db.execute(delete(DocumentNote).where(DocumentNote.document_key == f"f-{upload.id}"))
    db.execute(delete(ReportFile).where(ReportFile.id == upload.id))
    db.commit()
    db.close()


def test_a_pdf_is_shown_as_it_is(docs) -> None:
    r = as_("ellis").get(f"/documents/{docs['pack.pdf']}/pages")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"


def test_an_office_file_is_converted_once_and_kept(docs, monkeypatch) -> None:
    calls = []

    def fake(filename: str, data: bytes) -> bytes:
        calls.append(filename)
        return b"%PDF converted"

    monkeypatch.setattr(renditions, "convert", fake)
    for _ in range(2):
        r = as_("ellis").get(f"/documents/{docs['minutes.docx']}/pages")
        assert r.status_code == 200 and r.content == b"%PDF converted"
    assert calls == ["minutes.docx"]  # the second opening used the kept copy


def test_plain_messages_when_pages_cannot_be_shown(docs, monkeypatch) -> None:
    monkeypatch.setattr(renditions, "soffice", lambda: None)
    r = as_("ellis").get(f"/documents/{docs['minutes.docx']}/pages")
    assert r.status_code == 503 and "converter is not installed" in r.json()["detail"]
    r = as_("ellis").get(f"/documents/{docs['gone.docx']}/pages")
    assert r.status_code == 404 and "not on the server" in r.json()["detail"]
    assert as_("ellis").get("/documents/999999999/pages").status_code == 404
    with pytest.raises(renditions.RenditionError) as e:
        renditions.pages("photo.jpg", b"x", lambda k: None, lambda k, v: None)
    assert e.value.status_code == 415


@pytest.mark.parametrize("persona", ["ellis", "greene", "cfo"])
def test_an_upload_only_for_those_who_may_open_it(docs, monkeypatch, persona) -> None:
    monkeypatch.setattr(renditions, "convert", lambda f, d: b"%PDF up")
    assert as_("sec").get(f"/documents/f-{docs['upload']}/pages").content == b"%PDF up"
    assert as_(persona).get(f"/documents/f-{docs['upload']}/pages").status_code == 404


def test_signed_out_and_flag_off(docs, monkeypatch) -> None:
    client.cookies.clear()
    assert client.get(f"/documents/{docs['pack.pdf']}/pages").status_code == 401
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("ellis").get(f"/documents/{docs['pack.pdf']}/pages").status_code == 404


def test_marks_on_a_page_and_editing_a_note(docs, monkeypatch) -> None:
    key = "TEST-pages"
    ellis = as_("ellis")
    hi = {"file": key, "kind": "highlight", "page": 2, "start": 4, "end": 11, "quote": "Revenue"}
    made = ellis.post("/notes", json=hi).json()
    assert (made["page"], made["paragraph"], made["start"]) == (2, None, 4)
    assert ellis.post("/notes", json={**hi, "page": 3}).json()["page"] == 3  # another page: another mark
    assert ellis.post("/notes", json=hi).json()["removed"]  # the same words again: removed
    assert ellis.post("/notes", json={**hi, "paragraph": 1}).status_code == 400  # page or paragraph, not both

    note = ellis.post(
        "/notes",
        json={
            "file": key,
            "kind": "note",
            "text": "Ask why",
            "page": 0,
            "start": 0,
            "end": 3,
            "quote": "Net",
        },
    ).json()
    r = ellis.post(f"/notes/{note['id']}", json={"text": "Ask why it fell"})
    assert r.status_code == 200 and r.json()["text"] == "Ask why it fell"
    assert ellis.post(f"/notes/{note['id']}", json={"text": "  "}).status_code == 400
    high = [n for n in ellis.get("/notes", params={"file": key}).json() if n["kind"] == "highlight"][0]
    assert ellis.post(f"/notes/{high['id']}", json={"text": "x"}).status_code == 400
    assert as_("greene").post(f"/notes/{note['id']}", json={"text": "mine now"}).status_code == 404
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert as_("ellis").post(f"/notes/{note['id']}", json={"text": "off"}).status_code == 404
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")
    client.cookies.clear()
    assert client.post(f"/notes/{note['id']}", json={"text": "x"}).status_code == 401


@pytest.mark.skipif(renditions.soffice() is None, reason="LibreOffice is not installed here")
def test_a_real_word_file_becomes_pages(tmp_path) -> None:
    from docx import Document as Word

    path = tmp_path / "real.docx"
    w = Word()
    w.add_paragraph("Revenue rose 6 percent.")
    w.save(str(path))
    pdf = renditions.convert("real.docx", path.read_bytes())
    assert pdf.startswith(b"%PDF")


@pytest.mark.parametrize("persona", ["ellis", "greene", "cfo"])
def test_marks_on_an_upload_only_for_those_who_may_open_it(docs, persona) -> None:
    key = f"f-{docs['upload']}"
    mark = {
        "file": key,
        "kind": "comment",
        "text": "See page 2",
        "page": 0,
        "start": 0,
        "end": 3,
        "quote": "Net",
    }
    made = as_("sec").post("/notes", json=mark)
    assert made.status_code == 200 and made.json()["document_name"] == "paper.docx"
    assert [n["text"] for n in as_("sec").get("/notes", params={"file": key}).json()] == ["See page 2"]
    assert as_(persona).post("/notes", json=mark).status_code == 404
    assert as_(persona).get("/notes", params={"file": key}).status_code == 404
    assert all(n["file"] != key for n in as_(persona).get("/notes").json())  # not in My notes either


def test_a_sheet_keeps_its_columns_on_the_page_and_its_rows_run_on(tmp_path) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for r in range(400):
        ws.append([f"Employee {r}", "Engineer", 50000 + r])
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1  # "fit on one page": 400 rows squeezed onto one sheet of paper
    src, out = tmp_path / "one.xlsx", tmp_path / "fitted.xlsx"
    wb.save(str(src))
    renditions.fit_columns_to_width(src, out)
    import zipfile

    xml = zipfile.ZipFile(out).read("xl/worksheets/sheet1.xml").decode()
    assert xml.count("<pageSetup ") == 1 and 'scale="100"' in xml and 'fitToPage="1"' not in xml
    assert "Employee 399" in xml  # the cells are copied as they were
    if renditions.soffice() is not None:
        import pymupdf

        assert len(pymupdf.open(stream=renditions.convert("one.xlsx", src.read_bytes()))) > 1
