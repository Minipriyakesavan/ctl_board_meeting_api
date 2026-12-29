"""HTTP only: reports written in Ask the assistant (app/services/assistant_reports.py).

Anyone signed in may write one. A report is visible only to its writer and, once sent, its
recipient; for everyone else it does not exist (404). Only the writer changes a draft (403 for the
recipient). Behind FEATURE_BOARD_CYCLE: off means 404.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMError, get_llm_client
from app.audit import write_audit
from app.database import get_db
from app.models.assistant_report import AssistantReport
from app.repositories.assistant_report_repository import AssistantReportRepository
from app.repositories.user_repository import UserRepository
from app.routers.demo import _persona
from app.services import assistant_reports as svc
from app.services import invitations, renditions, report_export, reports
from app.services.minutes_approval import board_cycle_enabled
from app.services.reports import MAX_UPLOAD_BYTES, ReportError, check_upload, clean_filename

router = APIRouter(prefix="/assistant/reports")


class NewReport(BaseModel):
    title: str
    meeting_id: str | None = None


class SaveReport(BaseModel):
    title: str
    body: str = ""
    meeting_id: str | None = None
    recipient: str | None = None  # one person (older clients)
    recipients: list[str] | None = None  # one or more board members

    def ids(self) -> list[str]:
        if self.recipients is not None:
            return self.recipients
        return [self.recipient] if self.recipient else []


class SubmitReport(SaveReport):
    confirmed: bool = False
    kind: Literal["general", "consolidated"] | None = None
    report_date: date | None = None  # a consolidated report's date (else the meeting's)


class CollectFile(BaseModel):
    meeting_id: str | None = None
    file_id: int | None = None  # an uploaded file (an executive's report, the consolidated one)
    report_id: int | None = None  # a report sent from Ask the assistant (added as its Word file)
    document_id: int | None = None  # a board paper in CTL-Docs


class DraftRequest(BaseModel):
    instructions: str = ""
    use_documents: bool = False  # asked for in the chat: also read the matching board documents


def _signed_in(demo_persona: str | None) -> dict[str, Any]:
    persona = _persona(demo_persona)
    if not board_cycle_enabled():
        raise HTTPException(status_code=404, detail="Not found")
    return persona


def _report(db: Session, report_id: int, persona: dict[str, Any]) -> AssistantReport:
    r = AssistantReportRepository(db).get(report_id)
    if r is None or not (svc.visible(db, r, persona["id"]) or svc.library_visible(r, persona["id"])):
        raise HTTPException(
            status_code=404, detail="This report does not exist, or it is not shared with you."
        )
    return r


def _own_draft(db: Session, report_id: int, persona: dict[str, Any]) -> AssistantReport:
    r = _report(db, report_id, persona)
    if r.author != persona["id"]:
        raise HTTPException(status_code=403, detail="Only the person who wrote this report can change it.")
    if r.status != "draft":
        raise HTTPException(
            status_code=409, detail="This report has already been sent, so it can no longer change."
        )
    return r


def _fail(e: ReportError) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


@router.get("")
def list_reports(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    repo = AssistantReportRepository(db)
    return {
        "mine": [svc.summary(db, r, persona["id"]) for r in repo.mine(persona["id"])],
        "to_me": [svc.summary(db, r, persona["id"]) for r in repo.sent_to(persona["id"])],
        # Sent from a meeting page ("Upload from your computer"): listed here too.
        "from_meeting_page": reports.received_from_meeting_page(db, persona["id"]),
        "recipients": svc.recipients_for(persona["id"]),
        "meetings": svc.meetings(db),
        # Only the COO writes the consolidated report (17 Dec 2026); everyone else sends general.
        "can_send_consolidated": persona["id"] in reports.CONSOLIDATORS,
    }


@router.post("", status_code=201)
def create_report(
    body: NewReport, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    try:
        title, _ = svc.check_fields(db, persona["id"], body.title, "", body.meeting_id)
    except ReportError as e:
        raise _fail(e) from e
    r = AssistantReportRepository(db).add(persona["id"], title, body.meeting_id or None)
    write_audit(
        persona["id"], "assistant_report.create", str(r.id), f"{persona['name']} started a report, “{title}”"
    )
    return svc.full(db, r, persona["id"])


@router.post("/collect")
def collect_file(
    body: CollectFile, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """ "Add to supporting files": a file this person may open goes into their latest draft for the
    meeting (a new draft if there is none), ready for Generate a report."""
    persona = _signed_in(demo_persona)
    repo = AssistantReportRepository(db)
    try:
        filename, data = svc.collect_source(db, persona["id"], body.file_id, body.report_id, body.document_id)
        check_upload(clean_filename(filename), data)  # a type drafts can't take: refused before any draft
        r, created = svc.collect_draft(db, persona["id"], body.meeting_id or None)
        files = repo.files(r.id)
        if any(f.filename == filename for f in files):
            raise ReportError(409, f"“{filename}” is already in the draft report “{r.title}”.")
        name, content_type = svc.check_file(r, filename, data, len(files))
    except ReportError as e:
        raise _fail(e) from e
    if created:
        write_audit(
            persona["id"],
            "assistant_report.create",
            str(r.id),
            f"{persona['name']} started a report, “{r.title}”",
        )
    repo.add_file(r.id, name, content_type, data)
    write_audit(
        persona["id"],
        "assistant_report.upload",
        str(r.id),
        f"{persona['name']} added “{name}” to the draft report “{r.title}”",
    )
    return {"created": created, "report": svc.full(db, r, persona["id"])}


@router.get("/{report_id}")
def get_report(
    report_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    return svc.full(db, _report(db, report_id, persona), persona["id"])


@router.post("/{report_id}")
def save_report(
    report_id: int,
    body: SaveReport,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    try:
        title, text = svc.check_fields(db, persona["id"], body.title, body.body, body.meeting_id)
        recipients = svc.check_recipients(persona["id"], body.ids(), required=False)
    except ReportError as e:
        raise _fail(e) from e
    AssistantReportRepository(db).save(r, title, text, body.meeting_id or None, recipients)
    write_audit(
        persona["id"],
        "assistant_report.save",
        str(r.id),
        f"{persona['name']} saved the draft report “{title}”",
    )
    return svc.full(db, r, persona["id"])


@router.post("/{report_id}/delete")
def delete_report(
    report_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    title = r.title
    AssistantReportRepository(db).delete(r)
    write_audit(
        persona["id"],
        "assistant_report.delete",
        str(report_id),
        f"{persona['name']} deleted the draft report “{title}”",
    )
    return {"deleted": report_id}


@router.post("/{report_id}/files")
async def upload_file(
    report_id: int,
    file: UploadFile,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    repo = AssistantReportRepository(db)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        name, content_type = svc.check_file(r, file.filename, data, len(repo.files(r.id)))
    except ReportError as e:
        raise _fail(e) from e
    repo.add_file(r.id, name, content_type, data)
    write_audit(
        persona["id"],
        "assistant_report.upload",
        str(r.id),
        f"{persona['name']} added “{name}” to the draft report “{r.title}”",
    )
    return svc.full(db, r, persona["id"])


@router.post("/{report_id}/files/{file_id}/delete")
def delete_file(
    report_id: int,
    file_id: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    repo = AssistantReportRepository(db)
    f = repo.file(r.id, file_id)
    if f is None:
        raise HTTPException(status_code=404, detail="That file is no longer on this report.")
    name = f.filename
    repo.delete_file(f)
    write_audit(
        persona["id"],
        "assistant_report.remove_file",
        str(r.id),
        f"{persona['name']} removed “{name}” from the draft report “{r.title}”",
    )
    return svc.full(db, r, persona["id"])


@router.get("/{report_id}/files/{file_id}")
def download_file(
    report_id: int,
    file_id: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> Response:
    persona = _signed_in(demo_persona)
    r = _report(db, report_id, persona)
    f = AssistantReportRepository(db).file(r.id, file_id)
    if f is None:
        raise HTTPException(status_code=404, detail="That file is no longer on this report.")
    return Response(
        content=f.data,
        media_type=f.content_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.filename)}"},
    )


@router.post("/{report_id}/draft")
def draft_with_assistant(
    report_id: int,
    body: DraftRequest,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    try:
        notes = svc.draft(
            db, get_llm_client(timeout=180.0, max_retries=0), r, body.instructions, body.use_documents
        )
    except ReportError as e:
        raise _fail(e) from e
    except LLMError as e:
        raise HTTPException(
            status_code=503,
            detail=(
                "The assistant can't write the draft right now. "
                "Your report and files are saved — try again in a few minutes."
            ),
        ) from e
    write_audit(
        persona["id"],
        "assistant_report.draft",
        str(r.id),
        f"{persona['name']} asked the assistant to draft the report “{r.title}”",
    )
    return {**svc.full(db, r, persona["id"]), "notes": notes}


@router.post("/{report_id}/submit")
def submit_report(
    report_id: int,
    body: SubmitReport,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    r = _own_draft(db, report_id, persona)
    if not body.confirmed:
        raise HTTPException(
            status_code=400, detail="Tick the box to confirm you have read the report and want to send it."
        )
    if body.kind == "consolidated" and persona["id"] not in reports.CONSOLIDATORS:
        raise HTTPException(
            status_code=403,
            detail="Only the COO sends the consolidated report. Send this one as a general report.",
        )
    try:
        title, text = svc.check_fields(db, persona["id"], body.title, body.body, body.meeting_id)
        recipients = svc.check_recipients(persona["id"], body.ids(), required=True)
    except ReportError as e:
        raise _fail(e) from e
    if not text.strip():
        raise HTTPException(
            status_code=400, detail="The report is empty. Write it, or ask the assistant for a draft."
        )
    try:
        final_title = svc.sent_title(db, body.kind, title, body.meeting_id, body.report_date)
    except ReportError as e:
        raise _fail(e) from e
    repo = AssistantReportRepository(db)
    # Keep the latest wording first, so a failed send never loses it.
    repo.save(r, title, text, body.meeting_id or None, recipients)
    try:
        repo.submit(r, final_title, text, body.meeting_id or None, recipients, body.kind)
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="The report could not be sent. Your draft is saved — choose “Send” again in a moment.",
        ) from e
    # Sent (and committed) first; the email only follows the confirmed send and never undoes it.
    email = _email(db, r, persona["name"], recipients)
    names = ", ".join(svc.name(i) for i in recipients)
    filed = reports.file_from_generate_report(
        db, r.meeting_id, persona["id"], body.kind, recipients, final_title, text
    )
    in_row = " It is now their report on the meeting page, for the COO to accept or return." if filed else ""
    write_audit(
        persona["id"],
        "assistant_report.submit",
        str(r.id),
        f"{persona['name']} sent the report “{final_title}” to {names}. {email}{in_row}",
    )
    return {**svc.full(db, r, persona["id"]), "email": email}


def _email(db: Session, r: AssistantReport, author: str, recipients: list[str]) -> str:
    """The file is made once and the email goes to everyone in one go; one sentence per outcome
    ("It was emailed to A and B with ..."), not one per person."""
    users = UserRepository(db)
    people = [u for i in recipients if (u := users.get(i)) is not None]
    files, _ = report_export.files(r.title, r.body)
    subject, text = report_export.email(author, r.title, f"{invitations.app_url()}/chat?report={r.id}")
    status = invitations.deliver(people, subject, text, files=files) if people else {}
    by_outcome: dict[str, list[str]] = {}
    for i in recipients:
        by_outcome.setdefault(status.get(i, "no_email"), []).append(svc.name(i))
    return " ".join(report_export.outcome(o, " and ".join(n)) for o, n in by_outcome.items())


@router.get("/{report_id}/export")
def export_report(
    report_id: int,
    format: str = Query("docx", pattern="^(docx|pdf)$"),
    inline: bool = False,  # open in the browser instead of downloading
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """The report as a Word file or PDF — for its writer, and its recipient once sent."""
    persona = _signed_in(demo_persona)
    r = _report(db, report_id, persona)
    if not r.body.strip():
        raise HTTPException(status_code=400, detail="The report is empty, so there is no file to make yet.")
    word = report_export.docx_bytes(r.title, r.body)
    if format == "pdf":
        try:
            data, media = report_export.pdf_bytes(word), "application/pdf"
        except renditions.RenditionError as e:
            raise HTTPException(
                status_code=503, detail="The PDF could not be made just now. Download the Word file instead."
            ) from e
    else:
        data, media = word, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    name = report_export.file_name(r.title, format)
    return Response(
        content=data,
        media_type=media,
        headers={
            "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(name)}"
        },
    )


@router.post("/{report_id}/read")
def mark_read(
    report_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """A recipient opened it: the writer sees who has read it, and "Read" once everyone has.
    Only each person's first opening counts."""
    persona = _signed_in(demo_persona)
    r = _report(db, report_id, persona)
    if r.status != "draft" and AssistantReportRepository(db).mark_read(r, persona["id"]):
        write_audit(
            persona["id"],
            "assistant_report.read",
            str(r.id),
            f"{persona['name']} read the report “{r.title}” from {svc.name(r.author)}",
        )
    return svc.full(db, r, persona["id"])
