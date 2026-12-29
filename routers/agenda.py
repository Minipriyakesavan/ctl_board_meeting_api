"""HTTP only (CLAUDE.md): the chair's agenda for a scheduled meeting (spec 03 + CR-01).
Rules in app/services/agenda.py; database access in the repositories.
"""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, TypeVar

from fastapi import APIRouter, Cookie, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMError, get_llm_client
from app.audit import write_audit
from app.clock import today
from app.database import get_db
from app.models.meeting import Meeting
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.agenda_vote_repository import AgendaVoteRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.minutes_approval_repository import MinutesApprovalRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.repositories.report_repository import ReportRepository
from app.roster import PERSONAS
from app.routers.communications import notify
from app.routers.demo import _persona
from app.schemas.reports import AttachPaper, ImportedItems
from app.services import agenda as svc
from app.services import agenda_import
from app.services import agenda_proposal as proposal
from app.services import agenda_votes as votes_svc
from app.services import reports as reports_svc
from app.services.minutes_approval import board_cycle_enabled
from app.services.real_meetings import DEFAULT_AGENDA_LEAD_DAYS, publish_by

router = APIRouter()
# The subject ending of the notice a "No" answer sends; a new version closes those notices.
CHANGE_ASKED = "agenda needs a change"
T = TypeVar("T")
BASE = "/scheduled-meetings/{meeting_id}/agenda"


def _meeting(db: Session, meeting_id: str) -> Meeting:
    meeting = MeetingRepository(db).get(meeting_id) if board_cycle_enabled() else None
    if meeting is None:
        raise HTTPException(status_code=404, detail="Not found")
    return meeting


def _run(fn: Callable[[], T]) -> T:  # noqa: UP047 — server Python version unconfirmed; avoid 3.12-only syntax
    try:
        return fn()
    except svc.AgendaError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e


LOCKED = "The minutes are approved, so this agenda is locked as part of the record."


def _locked(db: Session, meeting_id: str) -> bool:
    """The agenda is part of the record once the meeting's minutes are approved."""
    approval = MinutesApprovalRepository(db).get(meeting_id)
    return approval is not None and approval.status == "approved"


def _editor(
    db: Session, meeting_id: str, persona_id: str | None, allow_locked: bool = False
) -> tuple[dict[str, Any], Meeting]:
    persona = _persona(persona_id)
    meeting = _meeting(db, meeting_id)
    _run(lambda: svc.require_editor(persona["id"]))
    if not allow_locked and _locked(db, meeting_id):
        raise HTTPException(status_code=409, detail=LOCKED)
    return persona, meeting


def _audit(persona: dict[str, Any], action: str, meeting: Meeting, **kw: Any) -> None:
    write_audit(
        persona["id"],
        f"agenda.{action}",
        meeting.id,
        svc.sentence(persona["name"], action, meeting.title, **kw),
    )


def _versions(repo: AgendaRepository, meeting_id: str) -> list[dict[str, Any]]:
    return [
        {
            "version": v.version,
            "published_at": v.published_at.isoformat(),
            "published_by": PERSONAS.get(v.published_by, {}).get("name", v.published_by),
        }
        for v in repo.list_versions(meeting_id)
    ]


@router.get(BASE)
def get_agenda(
    meeting_id: str, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _persona(demo_persona)
    meeting = _meeting(db, meeting_id)
    repo = AgendaRepository(db)
    latest = repo.latest_version(meeting_id)
    if persona["id"] not in svc.EDITORS:
        if latest is None:
            raise HTTPException(status_code=404, detail="The agenda has not been published yet.")
        return {
            "can_edit": False,
            "items": svc.with_times(latest.items, meeting.start_time),
            "published_version": latest.version,
            "versions": _versions(repo, meeting_id),
        }
    items = [svc.as_dict(i) for i in repo.list_items(meeting_id)]
    lead = meeting.agenda_lead_days or DEFAULT_AGENDA_LEAD_DAYS
    # Supporting documents are shared by the chair and secretary (both edit the agenda).
    chair_files = [
        {"id": f.id, "name": f.filename, "size": f.size}
        for f in ReportFileRepository(db).list_for_uploaders(meeting_id, svc.EDITORS)
    ]
    return {
        "can_edit": True,
        "locked": _locked(db, meeting_id),
        "items": svc.with_times(items, meeting.start_time),
        "published_version": latest.version if latest else None,
        "has_unpublished_changes": latest is None or latest.items != items,
        "versions": _versions(repo, meeting_id),
        "publish": svc.publish_line(publish_by(meeting), lead, today()),
        "lead_days": lead,
        "meeting_length": svc.MEETING_LENGTH_MINUTES,
        "chair_files": chair_files,
    }


@router.get(BASE + "/versions/{version}")
def get_version(
    meeting_id: str,
    version: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _persona(demo_persona)
    meeting = _meeting(db, meeting_id)
    found = AgendaRepository(db).get_version(meeting_id, version)
    if found is None:
        raise HTTPException(status_code=404, detail="That version does not exist.")
    return {"version": found.version, "items": svc.with_times(found.items, meeting.start_time)}


@router.post(BASE + "/items")
def add_item(
    meeting_id: str,
    title: str,
    presenter: str,
    minutes: int,
    item_type: str,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    t, p, m, ty = _run(lambda: svc.clean_item(title, presenter, minutes, item_type))
    item = AgendaRepository(db).add_item(meeting_id, t, p, m, ty)
    _audit(persona, "add", meeting, title=t)
    return svc.as_dict(item)


@router.post(BASE + "/items/{item_id}")
def update_item(
    meeting_id: str,
    item_id: int,
    title: str,
    presenter: str,
    minutes: int,
    item_type: str,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    item = repo.get_item(meeting_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Agenda item not found")
    t, p, m, ty = _run(lambda: svc.clean_item(title, presenter, minutes, item_type))
    repo.update_item(item, t, p, m, ty)
    _audit(persona, "update", meeting, title=t)
    return svc.as_dict(item)


@router.post(BASE + "/items/{item_id}/delete")
def delete_item(
    meeting_id: str,
    item_id: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    item = repo.get_item(meeting_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Agenda item not found")
    title = item.title
    repo.delete_item(item)
    _audit(persona, "remove", meeting, title=title)
    return {"ok": True}


@router.post(BASE + "/move")
def move_item(
    meeting_id: str,
    from_index: int,
    to_index: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    items = repo.list_items(meeting_id)
    _run(lambda: svc.check_move(len(items), from_index, to_index))
    item = items.pop(from_index)
    items.insert(to_index, item)
    repo.save_order(items)
    _audit(persona, "move", meeting, title=item.title, position=to_index + 1)
    return {"ok": True}


@router.post(BASE + "/publish")
def publish(
    meeting_id: str,
    confirmed: bool,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    if not confirmed:
        raise HTTPException(status_code=400, detail="Tick the box to confirm the agenda is ready to send.")
    repo = AgendaRepository(db)
    items = [svc.as_dict(i) for i in repo.list_items(meeting_id)]
    if not items:
        raise HTTPException(status_code=400, detail="Add at least one item before publishing.")
    latest = repo.latest_version(meeting_id)
    if latest is not None and latest.items == items:
        raise HTTPException(status_code=409, detail=f"Nothing has changed since version {latest.version}.")
    version = repo.add_version(meeting_id, items, persona["id"])
    if latest is not None:  # a new version answers "the agenda needs a change": those notices go
        MessageRepository(db).close_notes(meeting_id, CHANGE_ASKED, datetime.now(timezone.utc))  # noqa: UP017
    # Emails to the board (spec 03/09) come with the email step (CR-13); Home shows it meanwhile.
    _audit(persona, "republish" if latest else "publish", meeting, version=version.version)
    return {"version": version.version}


@router.post(BASE + "/items/{item_id}/papers")
def attach_paper(
    meeting_id: str,
    item_id: int,
    body: AttachPaper,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Attach a document from the executive report pack (spec 03 CR-01). Only documents in a pack
    the CEO/COO have sent to the chair; anything else is "not yet received" (409)."""
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    item = repo.get_item(meeting_id, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Agenda item not found")
    if (body.document_id is None) == (body.file_id is None):
        raise HTTPException(status_code=400, detail="Choose one report to attach.")
    reports = ReportRepository(db)
    pack = reports.get_pack(meeting_id)
    requests = reports.list_requests(meeting_id)
    not_received = HTTPException(
        status_code=409, detail="That report has not been received from the COO yet."
    )
    if body.document_id is not None:
        if not pack or body.document_id not in reports_svc.pack_document_ids(pack, requests):
            raise not_received
        key, value = "document_id", body.document_id
        name = reports.documents([value])[value].filename
    else:
        file_id_int = int(body.file_id or 0)
        file_meta = ReportFileRepository(db).describe([file_id_int]).get(file_id_int)
        is_pack = pack and body.file_id in reports_svc.pack_file_ids(requests, pack)
        is_supporting = (
            file_meta is not None
            and file_meta.uploaded_by in svc.EDITORS
            and file_meta.meeting_id == meeting_id
        )
        if not is_pack and not is_supporting:
            raise not_received
        key, value = "file_id", file_id_int
        name = file_meta.filename if file_meta else ""
    papers = list(item.papers or [])
    if any(p.get(key) == value for p in papers):
        raise HTTPException(status_code=409, detail="That report is already attached to this item.")
    repo.set_papers(item, [*papers, {key: value, "name": name}])
    _audit(persona, "attach", meeting, doc=name, item=item.title)
    return svc.as_dict(item)


@router.post(BASE + "/items/{item_id}/papers/{document_id}/delete")
def detach_paper(
    meeting_id: str,
    item_id: int,
    document_id: int,
    kind: str = "document",  # "file" for an uploaded report file
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    item = repo.get_item(meeting_id, item_id)
    key = "file_id" if kind == "file" else "document_id"
    paper = next((p for p in (item.papers or []) if p.get(key) == document_id), None) if item else None
    if item is None or paper is None:
        raise HTTPException(status_code=404, detail="Not found")
    repo.set_papers(item, [p for p in item.papers or [] if p.get(key) != document_id])
    _audit(persona, "detach", meeting, doc=paper["name"], item=item.title)
    return svc.as_dict(item)


@router.post(BASE + "/lead-days")
def set_lead_days(
    meeting_id: str, days: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    _run(lambda: svc.check_lead_days(days))
    MeetingRepository(db).set_agenda_lead_days(meeting, days)
    _audit(persona, "lead", meeting, days=days)
    return {"lead_days": days}


@router.get(BASE + "/suggestions")
def list_suggestions(
    meeting_id: str,
    older: bool = False,  # the chair asked for items from older meetings too
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    _editor(db, meeting_id, demo_persona)
    titles = [i.title for i in AgendaRepository(db).list_items(meeting_id)]
    if older:
        return svc.older_suggestions(titles, db, meeting_id)
    return svc.suggestions(titles, db, meeting_id)


@router.get(BASE + "/proposed")
def proposed_agenda(
    meeting_id: str,
    older: bool = False,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Current: items the assistant proposes from this meeting's consolidated report and this
    meeting's minutes, with the sources used (and the previous meeting's consolidated report, to
    open). Older: earlier meetings' real agendas.
    The chair adds items one by one."""
    _editor(db, meeting_id, demo_persona)
    if older:
        return proposal.older_proposals(db, meeting_id)
    try:
        # One long read, no retries: the documents take the model a while.
        return proposal.current_proposal(db, get_llm_client(timeout=180, max_retries=0), meeting_id)
    except LLMError as e:
        raise HTTPException(
            status_code=503,
            detail="The assistant could not read the minutes and report just now. Try again in a minute.",
        ) from e


@router.post(BASE + "/suggestions/{suggestion_id}/accept")
def accept_suggestion(
    meeting_id: str,
    suggestion_id: str,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona, meeting = _editor(db, meeting_id, demo_persona)
    repo = AgendaRepository(db)
    s = _run(
        lambda: svc.find_suggestion(
            suggestion_id, [i.title for i in repo.list_items(meeting_id)], db, meeting_id
        )
    )
    item = repo.add_item(meeting_id, s["title"], s["presenter"], s["minutes"], s["type"])
    _audit(persona, "add", meeting, title=s["title"])
    if paper := s.get("paper"):  # a consolidated report: the item comes with its paper attached
        repo.set_papers(item, [paper])
        _audit(persona, "attach", meeting, doc=paper["name"], item=item.title)
    return svc.as_dict(item)


@router.post(BASE + "/files")
async def upload_agenda_file(
    meeting_id: str,
    file: UploadFile,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Chair or secretary uploads a supporting document directly to the agenda (spec 03 CR-01)."""
    persona, meeting = _editor(db, meeting_id, demo_persona)
    try:
        name = reports_svc.clean_filename(file.filename)
        data = await file.read(reports_svc.MAX_UPLOAD_BYTES + 1)
        content_type = reports_svc.check_upload(name, data)
    except reports_svc.ReportError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    saved = ReportFileRepository(db).add(meeting_id, persona["id"], name, content_type, data)
    _audit(persona, "upload", meeting, doc=name)
    return {"id": saved.id, "name": saved.filename, "size": saved.size}


@router.post(BASE + "/import")
async def import_agenda_file(
    meeting_id: str,
    file: UploadFile,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """The chair uploads the agenda (Word or PDF). The file is kept with the meeting and the
    items found in it come back as a preview; nothing is added until the chair confirms."""
    persona, meeting = _editor(db, meeting_id, demo_persona)
    try:
        name = reports_svc.clean_filename(file.filename)
        data = await file.read(reports_svc.MAX_UPLOAD_BYTES + 1)
        content_type = agenda_import.check_agenda_file(name, data, reports_svc.MAX_UPLOAD_BYTES)
    except reports_svc.ReportError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    try:
        items = agenda_import.parse_file(name, data)
    except Exception:  # a damaged file or one we can't read: say so, keep nothing
        items = []
    if not items:
        raise HTTPException(
            status_code=422,
            detail="No agenda items could be read from this file. "
            "Check it is the agenda, or add the items by hand.",
        )
    saved = ReportFileRepository(db).add(meeting_id, persona["id"], name, content_type, data)
    _audit(persona, "upload", meeting, doc=name)
    return {"file": {"id": saved.id, "name": saved.filename, "size": saved.size}, "items": items}


@router.post(BASE + "/import/add")
def add_items(
    meeting_id: str,
    body: ImportedItems,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Adds the items the chair ticked in the upload preview, in order, in one go."""
    persona, meeting = _editor(db, meeting_id, demo_persona)
    if not body.items:
        raise HTTPException(status_code=400, detail="Tick at least one item to add.")
    try:
        cleaned = [svc.clean_item(i.title, i.presenter, i.minutes, i.type) for i in body.items]
    except svc.AgendaError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    repo = AgendaRepository(db)
    for t, p, m, ty in cleaned:
        repo.add_item(meeting_id, t, p, m, ty)
    _audit(persona, "import", meeting, count=len(cleaned), doc=body.source or "the uploaded file")
    return {"added": len(cleaned)}


@router.post(BASE + "/files/{file_id}/delete")
def delete_agenda_file(
    meeting_id: str,
    file_id: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Chair or secretary deletes an unattached supporting document from this meeting's agenda."""
    persona, meeting = _editor(db, meeting_id, demo_persona)
    files = ReportFileRepository(db)
    found = files.describe([file_id]).get(file_id)
    if found is None or found.uploaded_by not in svc.EDITORS or found.meeting_id != meeting_id:
        raise HTTPException(status_code=404, detail="Not found")
    agenda_repo = AgendaRepository(db)
    attached = any(
        p.get("file_id") == file_id
        for item in agenda_repo.list_items(meeting_id)
        for p in (item.papers or [])
    ) or any(
        p.get("file_id") == file_id
        for v in agenda_repo.list_versions(meeting_id)
        for it in (v.items or [])
        for p in (it.get("papers") or [])
    )
    if attached:
        raise HTTPException(
            status_code=409, detail="Remove this file from the agenda items before deleting it."
        )
    name = found.filename
    full = files.get(file_id)
    if full is not None:
        files.delete(full)
    _audit(persona, "delete_file", meeting, doc=name)
    return {"ok": True}


# --- "Is this agenda okay?" (CR-01) --------------------------------------------------------------
class AgendaAnswer(BaseModel):
    version: int
    vote: str
    reason: str | None = None
    confirmed: bool = False


def _asked(db: Session, meeting: Meeting) -> set[str]:
    members, _guests, senders = MessageRepository(db).invited(meeting.id)
    return votes_svc.asked(members | senders, meeting.invited_at is not None)


def _vote_view(db: Session, meeting: Meeting, persona_id: str) -> dict[str, Any]:
    latest = AgendaRepository(db).latest_version(meeting.id)
    asked = _asked(db, meeting)
    mine = AgendaVoteRepository(db).get(meeting.id, latest.version, persona_id) if latest else None
    out: dict[str, Any] = {
        "version": latest.version if latest else None,
        "upcoming": meeting.meeting_date >= today(),
        "can_vote": latest is not None and persona_id in asked,
        "mine": {"vote": mine.vote, "reason": mine.reason} if mine else None,
    }
    if persona_id in svc.EDITORS:
        out["invitation_sent"] = meeting.invited_at is not None
        if latest:
            names = {u: PERSONAS.get(u, {}).get("name", u) for u in asked}
            out["results"] = votes_svc.results(
                asked, AgendaVoteRepository(db).for_version(meeting.id, latest.version), names
            )
    return out


@router.get(BASE + "/vote")
def agenda_vote(
    meeting_id: str, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _persona(demo_persona)
    return _vote_view(db, _meeting(db, meeting_id), persona["id"])


@router.put(BASE + "/vote")
def answer_agenda(
    meeting_id: str,
    body: AgendaAnswer,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _persona(demo_persona)
    meeting = _meeting(db, meeting_id)
    if persona["id"] not in _asked(db, meeting):
        raise HTTPException(
            status_code=403, detail="Only the board members invited to this meeting answer this."
        )
    if meeting.meeting_date < today():
        raise HTTPException(status_code=409, detail="This meeting has already taken place.")
    latest = AgendaRepository(db).latest_version(meeting_id)
    if latest is None or latest.version != body.version:
        raise HTTPException(
            status_code=409, detail="The chair has published a newer agenda. Read it again, then answer."
        )
    try:
        vote, reason = votes_svc.check(body.vote, body.reason, body.confirmed)
    except votes_svc.AgendaVoteError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e
    AgendaVoteRepository(db).save(meeting_id, latest.version, persona["id"], vote, reason)
    okay = "is okay" if vote == "yes" else "is not okay"
    write_audit(
        persona["id"],
        "agenda.vote",
        meeting_id,
        f"{persona['name']} said version {latest.version} of the {meeting.title} agenda {okay}",
    )
    if vote == "no":  # the chair and the secretary hear at once, not only when they open the tab
        notify(
            db,
            persona,
            meeting,
            list(svc.EDITORS),
            f"{persona['name']} says the {meeting.title} {CHANGE_ASKED}",
            f"{persona['name']} says version {latest.version} of the agenda is not okay:\n\n{reason}\n\n"
            "Open the meeting's Agenda tab to see every answer.",
        )
    return _vote_view(db, meeting, persona["id"])
