"""Executive reports rules (spec 10, CR-01). Pure functions — the router does the I/O.

States per report: requested -> submitted -> (returned -> submitted) -> accepted.
The CEO/COO send one consolidated pack to the chair (needs a consolidated document and
confirmed: true). Once sent, everything is read-only (409); reports not accepted by then are
listed as "not included". Due date = meeting date - agenda lead time - 7 days.

Executives and the CEO/COO upload their files (stored in report_files, never in the document
library); the rules below protect the submission and who may open each file.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.clock import today
from app.models.meeting import Meeting
from app.models.report import ReportPack, ReportRequest
from app.models.report_file import ReportFile
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.report_file_repository import ReportFileRepository
from app.repositories.report_repository import ReportRepository
from app.roster import PERSONAS
from app.services.real_meetings import publish_by

# One place for who does what (spec 10 role table + CTL's real CGO).
EXECUTIVES = ("ceo", "cfo", "cio", "cgo")  # submit a report (the CEO too, client request 17 Dec 2026)
CONSOLIDATORS = ("coo",)  # reviews, consolidates, sends to the chair (only the COO since 17 Dec 2026)
AGENDA_EDITORS = ("chair", "sec")  # see the pack once sent; attach it to the agenda
MAX_DOCUMENTS = 5
MAX_TEXT = 500


class ReportError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def require(persona_id: str, allowed: tuple[str, ...]) -> None:
    if persona_id not in allowed:
        raise ReportError(404, "Not found")


def due_date(meeting: Meeting) -> date:
    return publish_by(meeting) - timedelta(days=7)


def long_date(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def check_documents(ids: list[int], found: set[int], uploads: int = 0) -> None:
    if not ids and not uploads:
        raise ReportError(400, "Choose at least one file for your report.")
    if len(ids) + uploads > MAX_DOCUMENTS:
        raise ReportError(400, f"Choose at most {MAX_DOCUMENTS} files.")
    if set(ids) - found:
        raise ReportError(400, "One of the chosen files no longer exists. Choose again.")


# --- uploads (spec 02 type rules, kept to what board reports use) ---------------------------
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # real board packs reach 91 MB; nginx allows more
UPLOAD_TYPES = {
    ".pdf": ("application/pdf", b"%PDF"),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\x03\x04"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK\x03\x04"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", b"PK\x03\x04"),
    ".xls": ("application/vnd.ms-excel", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),  # old Excel (97-2003)
}


def clean_filename(name: str | None) -> str:
    """Keep only the last path part, drop control characters, cap the length."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip()
    if not base:
        raise ReportError(400, "The file has no name.")
    if len(base) > 150:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: 150 - len(ext) - 1] + dot + ext) if dot else base[:150]
    return base


def check_upload(filename: str, data: bytes) -> str:
    """Returns the content type. Type is checked by extension AND the file's first bytes."""
    ext = filename[filename.rfind(".") :].lower() if "." in filename else ""
    if ext not in UPLOAD_TYPES:
        raise ReportError(
            400, "Upload a PDF, Word (.docx), Excel (.xlsx or .xls) or PowerPoint (.pptx) file."
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise ReportError(413, "The file is larger than 100 MB. Save a smaller copy and try again.")
    if not data:
        raise ReportError(400, "The file is empty.")
    content_type, magic = UPLOAD_TYPES[ext]
    if not data.startswith(magic):
        raise ReportError(400, f"This doesn't look like a real {ext} file. Check the file and try again.")
    return content_type


def can_download(
    persona_id: str,
    uploaded_by: str,
    in_accepted_report: bool,
    pack_sent: bool,
    in_published_agenda: bool,
    sent: bool = False,
) -> bool:
    """Spec 10 visibility for uploaded files (everyone else gets 404). Sent for the meeting (an
    executive's submitted or accepted report, or the consolidated report sent to the chair): a
    board paper for the whole board, in the meeting's Documents folder (client request, Dec 2026)."""
    if sent or persona_id == uploaded_by or persona_id in CONSOLIDATORS:
        return True
    if persona_id in AGENDA_EDITORS and uploaded_by in AGENDA_EDITORS:
        return True  # the agenda's shared supporting documents
    if persona_id in AGENDA_EDITORS and pack_sent and in_accepted_report:
        return True
    return in_published_agenda


def openable_files(db: Session, persona_id: str, meeting_id: str) -> list[ReportFile]:
    """The meeting's uploaded files this person may open (names and sizes, no bytes). The one
    rule for the Documents folder, the download and the preview, so nothing is listed that then
    refuses to open."""
    repo = ReportRepository(db)
    requests, pack = repo.list_requests(meeting_id), repo.get_pack(meeting_id)
    accepted = set(pack_file_ids(requests, pack))
    sent = set(sent_file_ids(requests, pack))
    latest = AgendaRepository(db).latest_version(meeting_id)
    published = {p.get("file_id") for i in (latest.items if latest else []) for p in i.get("papers", [])}
    return [
        f
        for f in ReportFileRepository(db).list_for_meeting(meeting_id)
        if can_download(
            persona_id, f.uploaded_by, f.id in accepted, pack is not None, f.id in published, f.id in sent
        )
    ]


def sent_file_ids(requests: list[ReportRequest], pack: ReportPack | None) -> list[int]:
    """Files someone has sent for the meeting: a submitted or accepted executive report, and the
    consolidated report once the pack is sent. A returned report is with its writer again."""
    cover = [pack.cover_file_id] if pack is not None and pack.cover_file_id else []
    return cover + [f for r in requests if r.status in ("submitted", "accepted") for f in (r.file_ids or [])]


def openable_file(db: Session, persona_id: str, file_id: int) -> ReportFile | None:
    """The file (names only) if this person may open it, else None (the caller says 404)."""
    meta = ReportFileRepository(db).describe([file_id]).get(file_id)
    if meta is None:
        return None
    return next((f for f in openable_files(db, persona_id, meta.meeting_id) if f.id == file_id), None)


def pack_file_ids(requests: list[ReportRequest], pack: ReportPack | None = None) -> list[int]:
    """Uploaded files in the pack — the consolidated report plus accepted reports' files — which
    the chair and secretary may open and attach once the pack is sent."""
    cover = [pack.cover_file_id] if pack is not None and pack.cover_file_id else []
    return cover + [f for r in requests if r.status == "accepted" for f in (r.file_ids or [])]


def check_text(text: str | None, label: str, required: bool = False) -> str | None:
    text = (text or "").strip()
    if required and not text:
        raise ReportError(400, f"Say {label}.")
    if len(text) > MAX_TEXT:
        raise ReportError(400, f"Keep it under {MAX_TEXT} characters.")
    return text or None


def check_not_sent(pack: ReportPack | None) -> None:
    if pack is not None:
        raise ReportError(409, "The reports have been sent to the chair, so they can no longer be changed.")


def submit(status: str) -> str:
    if status == "accepted":
        raise ReportError(
            409, "The COO has accepted your report. Ask the COO to return it if it needs changing."
        )
    return "submitted"


def accept(status: str) -> str:
    if status != "submitted":
        raise ReportError(409, "Only a submitted report can be accepted.")
    return "accepted"


def return_report(status: str) -> str:
    if status not in ("submitted", "accepted"):
        raise ReportError(409, "Only a submitted or accepted report can be returned.")
    return "returned"


def received(requests: list[ReportRequest]) -> int:
    return sum(1 for r in requests if r.status in ("submitted", "accepted"))


def pack_document_ids(pack: ReportPack, requests: list[ReportRequest]) -> list[int]:
    """Library documents the chair may attach: a library consolidated report plus accepted reports'."""
    ids = [pack.cover_document_id] if pack.cover_document_id else []
    for r in requests:
        if r.status == "accepted":
            ids += [d for d in r.document_ids if d not in ids]
    return ids


def sentence(name: str, action: str, meeting_title: str, **kw: Any) -> str:
    return {
        "submit": f"{name} submitted their report for the {meeting_title}",
        "accept": f"{name} accepted the {kw.get('who')} report for the {meeting_title}",
        "return": f"{name} returned the {kw.get('who')} report for the {meeting_title}: {kw.get('reason')}",
        "send": f"{name} sent the consolidated report for the {meeting_title}",  # + who it went to
        "attach": f'{name} attached "{kw.get("doc")}" to "{kw.get("item")}" on the {meeting_title} agenda',
        "detach": f'{name} removed "{kw.get("doc")}" from "{kw.get("item")}" on the {meeting_title} agenda',
        "upload": f'{name} uploaded "{kw.get("doc")}" for their {meeting_title} report',
        "remove_upload": f'{name} removed the upload "{kw.get("doc")}" from their {meeting_title} report',
    }[action]


def attention(db: Session, persona_id: str, names: dict[str, str]) -> list[dict[str, Any]]:
    """Home items (spec 07 CR-01) for upcoming scheduled meetings."""
    out: list[dict[str, Any]] = []
    repo, now = ReportRepository(db), today()
    upcoming = [m for m in MeetingRepository(db).list_all() if m.meeting_date >= now]
    # Executives and consolidators get at most one card (nearest meeting) to avoid pile-up.
    exec_shown = False
    consol_shown = False
    for meeting in upcoming:
        requests, pack = repo.list_requests(meeting.id), repo.get_pack(meeting.id)
        link = f"/real-meetings/{meeting.id}"
        if persona_id in EXECUTIVES and pack is None and not exec_shown:
            mine = next((r for r in requests if r.executive == persona_id), None)
            if mine and mine.status == "returned":
                out.append(
                    {"text": f"Your report was returned: {mine.return_reason}", "link": link, "late": False}
                )
                exec_shown = True
            elif mine and mine.status == "requested":
                due = due_date(meeting)
                late = due < now
                out.append(
                    {
                        "text": f"Your {meeting.title} report is due on {long_date(due)}"
                        + (" — it is overdue" if late else ""),
                        "link": link,
                        "late": late,
                    }
                )
                exec_shown = True
        if persona_id in CONSOLIDATORS and pack is None and requests and not consol_shown:
            out.append(
                {
                    "text": f"{received(requests)} of {len(requests)} reports received for the {meeting.title} — review them and send to the chair",
                    "link": link,
                    "late": False,
                }
            )
            consol_shown = True
        if persona_id in AGENDA_EDITORS and pack is not None:
            attached = any(i.papers for i in AgendaRepository(db).list_items(meeting.id))
            if not attached:
                out.append(
                    {
                        "text": f"Reports received from {names.get(pack.sent_by, pack.sent_by)} "
                        f"for the {meeting.title} — attach them to the agenda",
                        "link": link,
                        "late": False,
                    }
                )
    return out


# --- "Send to" on the meeting page ------------------------------------------------------------
DEFAULT_TO = {"report": ["coo"], "pack": ["chair"]}  # when no choice was sent (older pages)


def check_recipients(chosen: list[str] | None, sender: str, kind: str) -> list[str]:
    """The people chosen, in order, without the sender or repeats. Nobody: 400."""
    if chosen is None:
        chosen = DEFAULT_TO[kind]
    if any(r not in PERSONAS for r in chosen):
        raise ReportError(400, "Choose the people to send it to from the list.")
    out = list(dict.fromkeys(r for r in chosen if r != sender))
    if not out:
        raise ReportError(400, "Choose at least one person to send it to.")
    return out


def names_of(ids: list[str]) -> str:
    return ", ".join(PERSONAS.get(i, {}).get("name", i) for i in ids)


def received_from_meeting_page(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Reports sent to this person from a meeting page (an executive's report, or the
    consolidated report), so Generate report lists them beside the ones written there."""
    repo, meetings = ReportRepository(db), MeetingRepository(db)
    out: list[dict[str, Any]] = []
    for r in repo.received_by(persona_id):
        meeting = meetings.get(r.meeting_id)
        if meeting is None:
            continue
        out.append(
            {
                "meeting_id": r.meeting_id,
                "meeting_title": meeting.title,
                "kind": r.kind,  # "report" | "pack"
                "sender": r.sender,
                "sender_name": PERSONAS.get(r.sender, {}).get("name", r.sender),
                "file_id": r.file_id,
                "sent": long_date(r.sent_at.date()) if r.sent_at else None,
                "sent_at": r.sent_at.isoformat() if r.sent_at else None,  # for sorting
                "read": r.read_at is not None,
            }
        )
    return out


def recipient_attention(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Notices for reports sent to this person from the meeting page, until they open the file.
    Only while the report is still sent (a returned one is with its writer again) and the
    meeting is still to come."""
    repo, meetings, now = ReportRepository(db), MeetingRepository(db), today()
    out: list[dict[str, Any]] = []
    for r in repo.unread_for(persona_id):
        meeting = meetings.get(r.meeting_id)
        if meeting is None or meeting.meeting_date < now:
            continue
        sender = PERSONAS.get(r.sender, {}).get("name", r.sender)
        if r.kind == "report":
            req = repo.get_request(r.meeting_id, r.sender)
            if req is None or req.status not in ("submitted", "accepted"):
                continue
            text = f"{sender} sent you a report for the {meeting.title}"
        else:
            if repo.get_pack(r.meeting_id) is None:
                continue
            text = f"{sender} sent you the consolidated report for the {meeting.title}"
        # ponytail: no file (library documents only) -> Documents; the notice then stays until the meeting.
        link = f"/documents?file={r.file_id}" if r.file_id else "/documents"
        out.append({"text": text, "link": link, "late": False})
    return out


def file_from_generate_report(
    db: Session,
    meeting_id: str | None,
    author: str,
    kind: str | None,
    recipients: list[str],
    title: str,
    body: str,
) -> bool:
    """A general report an executive sends the CEO/COO from Generate report, for a meeting that
    asked them for one, goes into their row on the meeting page as a Word file — so it can be
    accepted into the pack or returned, like an upload (client request, 16 Dec 2026). No meeting-page
    recipients are added: Generate report already lists and notifies it. An accepted report, or a
    pack already sent, is left alone. True when the row was filled."""
    if kind == "consolidated" or not meeting_id or not set(recipients) & set(CONSOLIDATORS):
        return False
    repo = ReportRepository(db)
    row = repo.get_request(meeting_id, author)
    if row is None or row.status == "accepted" or repo.get_pack(meeting_id) is not None:
        return False
    from app.services import report_export  # python-docx loads only when a report is sent

    [(name, mime, word)], _ = report_export.files(title, body)
    f = ReportFileRepository(db).add(meeting_id, author, name, mime, word)
    repo.save_request(row, "submitted", summary=None, document_ids=[], file_ids=[f.id], submitted=True)
    return True
