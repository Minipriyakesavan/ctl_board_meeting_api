"""Reports written in Ask the assistant (business rules).

Anyone signed in writes; the report goes to one or more board members (never the writer). The
assistant's draft is only a starting point: the writer reads and edits it, ticks a confirmation
and sends it — that is the human approval step for AI output (CLAUDE.md). Only the writer sees
a draft; the recipients see it once sent, and opening it marks it read.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai.llm_client import LLMClient
from app.clock import today
from app.models.assistant_report import AssistantReport
from app.repositories.assistant_report_repository import AssistantReportRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.meeting_repository import MeetingRepository
from app.roster import PERSONAS
from app.services import file_preview
from app.services.motions import tz
from app.services.reports import ReportError, check_upload, clean_filename

MAX_FILES = 10
MAX_TITLE = 200
MAX_BODY = 50_000
MAX_INSTRUCTIONS = 2_000
# ponytail: one fixed budget for all files, first come first served. Split it per file if long
# first files keep crowding out the rest.
CONTEXT_CHARS = 20_000
# Board documents found for a report asked for in the chat. The same budget as a chat answer
# (assistant_service._MAX_CONTEXT_CHARS): more overflows the model's context window.
DOCS_CHARS = 6_000
STATUS_LABEL = {"draft": "Draft — not sent", "submitted": "Sent — not yet read", "read": "Read"}

SYSTEM_PROMPT = (
    "You write a first draft of a report for the board of CTL Engineering. The writer will check "
    "and edit it before sending it. Use only the attached files, the board documents given and "
    "the writer's instructions. "
    "Write plain, short sentences. Use markdown: a '# ' title line, '## ' section headings, '- ' "
    "for lists. Never invent figures, names or dates: where the instructions ask for something "
    "the files do not give, write [To confirm: what is missing]. Copy every number exactly as the "
    "file shows it: add no currency, unit, 'million' or 'budget' the file does not state. Do not "
    "explain causes the files do not give. Do not mention that you are an AI."
)


def name(user_id: str | None) -> str:
    if not user_id:
        return ""
    p = PERSONAS.get(user_id)
    return f"{p['name']} ({p['role']})" if p and p.get("role") else (p["name"] if p else user_id)


def recipients_for(author: str) -> list[dict[str, str]]:
    """Every active board member but the writer (who can sign in to read it)."""
    return [{"id": r, "name": name(r)} for r, p in PERSONAS.items() if r != author and p.get("active", True)]


def meetings(db: Session) -> list[dict[str, str]]:
    now = today()
    return [
        {"id": m.id, "title": m.title, "date": m.meeting_date.isoformat()}
        for m in MeetingRepository(db).list_all()
        if m.meeting_date >= now
    ]


def _when(at: datetime | None) -> str | None:
    if at is None:
        return None
    at = at.astimezone(tz())
    return f"{at:%B} {at.day}, {at.year} at {at:%I:%M %p}".replace("at 0", "at ")


def summary(db: Session, r: AssistantReport, viewer: str | None = None) -> dict[str, Any]:
    """viewer: for a recipient, the status is their own reading; the writer sees "Read" once
    everyone has, and who has read it so far."""
    meeting = MeetingRepository(db).get(r.meeting_id) if r.meeting_id else None
    rows = AssistantReportRepository(db).recipients(r.id)
    ids = [x.user_id for x in rows]
    status = r.status
    mine = next((x for x in rows if x.user_id == viewer), None)
    if mine is not None and viewer != r.author and status != "draft":
        status = "read" if mine.read_at else "submitted"
    label = STATUS_LABEL[status]
    read_by = [x.user_id for x in rows if x.read_at]
    if viewer == r.author and status == "submitted" and len(ids) > 1 and read_by:
        label = f"Read by {len(read_by)} of {len(ids)}"
    return {
        "id": r.id,
        "title": r.title,
        "status": status,
        "status_label": label,
        "author": r.author,
        "author_name": name(r.author),
        "recipient": ids[0] if ids else r.recipient,
        "recipient_name": ", ".join(name(i) for i in ids) if ids else name(r.recipient),
        "recipients": ids,
        "read_by": [name(i) for i in read_by],
        "meeting_id": r.meeting_id,
        "meeting_title": meeting.title if meeting else None,
        "submitted": _when(r.submitted_at),
        "sent_at": r.submitted_at.isoformat() if r.submitted_at else None,  # for sorting
        "read": _when(r.read_at),
        "kind": r.kind,
    }


def full(db: Session, r: AssistantReport, viewer: str) -> dict[str, Any]:
    files = AssistantReportRepository(db).files(r.id)
    return {
        **summary(db, r, viewer),
        "body": r.body,
        "files": [{"id": f.id, "name": f.filename, "size": f.size} for f in files],
        "can_edit": viewer == r.author and r.status == "draft",
    }


def visible(db: Session, r: AssistantReport | None, viewer: str) -> bool:
    """The writer always; the recipients once it is sent. Everyone else: as if it did not exist."""
    if r is None:
        return False
    if r.author == viewer:
        return True
    ids = {x.user_id for x in AssistantReportRepository(db).recipients(r.id)}
    return r.status != "draft" and viewer in ids


def library_visible(r: AssistantReport, viewer: str) -> bool:
    """A report sent for a meeting, general or consolidated, is a board paper: everyone on the
    board may open it (its meeting's Documents folder). One sent for no meeting stays with its
    writer and recipients; a draft stays the writer's; only the writer may change it."""
    return r.meeting_id is not None and r.status != "draft" and viewer in PERSONAS


def in_library(
    db: Session, meeting_id: str, viewer: str, filed: frozenset[tuple[str, str]] = frozenset()
) -> list[dict[str, Any]]:
    """The meeting's sent reports this person may open, for its Documents folder. filed: the
    (uploader, file name) of the folder's uploads already listed. A general report sent to the COO
    became its writer's Word file on the meeting page (reports.file_from_generate_report), so it is
    listed once, as that file (23 Dec 2026)."""
    from app.services.report_export import file_name

    repo = AssistantReportRepository(db)
    rows = []
    for r in repo.sent_for_meeting(meeting_id):
        if not (visible(db, r, viewer) or library_visible(r, viewer)):
            continue
        if r.kind != "consolidated" and (r.author, file_name(r.title, "docx")) in filed:
            continue
        to = ", ".join(name(x.user_id) for x in repo.recipients(r.id))
        what = "Consolidated report" if r.kind == "consolidated" else "Report"
        when = f" on {_when(r.submitted_at)}" if r.submitted_at else ""
        rows.append(
            {
                "id": f"r-{r.id}",
                "report_id": r.id,
                "kind": r.kind or "general",
                "name": r.title,
                "type": "DOCX",
                "source": "Report",
                "status": "ready",
                "note": f"{what} sent by {name(r.author)}" + (f" to {to}" if to else "") + when,
            }
        )
    return rows


def from_whom(filename: str, sender: str | None, viewer: str) -> str:
    """A file someone else sent goes into a draft named after them, "CFO Q4 - Ali Jamshidi.pdf":
    two executives' reports with the same title both fit (and the assistant can tell whose is
    whose); the same file twice still gets the same name, so it is refused (23 Dec 2026)."""
    who = PERSONAS.get(sender or "", {}).get("name") if sender and sender != viewer else None
    stem, dot, ext = filename.rpartition(".")
    if not dot:
        stem, ext = filename, ""
    if not who or stem.endswith(f" - {who}"):
        return filename
    return f"{stem} - {who}{dot}{ext}"


def collect_source(
    db: Session, viewer: str, file_id: int | None, report_id: int | None, document_id: int | None
) -> tuple[str, bytes]:
    """A file someone was sent (an executive's upload, a sent report, a board paper), as a name and
    bytes for a draft's supporting files. Only what this person may open (else 404). A file from
    someone else carries their name (from_whom)."""
    from app.repositories.document_repository import DocumentRepository
    from app.repositories.report_file_repository import ReportFileRepository
    from app.routers.documents_real import NO_ORIGINAL, _original
    from app.services.reports import openable_file

    gone = ReportError(404, "That file does not exist, or it is not shared with you.")
    if sum(x is not None for x in (file_id, report_id, document_id)) != 1:
        raise ReportError(400, "Choose one file to add.")
    if file_id is not None:
        meta = openable_file(db, viewer, file_id)
        full = ReportFileRepository(db).get(meta.id) if meta else None
        if full is None:
            raise gone
        return from_whom(full.filename, full.uploaded_by, viewer), full.data
    if report_id is not None:
        r = AssistantReportRepository(db).get(report_id)
        if r is None or not (visible(db, r, viewer) or library_visible(r, viewer)) or r.status == "draft":
            raise gone
        if not r.body.strip():
            raise ReportError(400, "That report is empty, so there is no file to add.")
        from app.services import report_export

        name_ = from_whom(report_export.file_name(r.title, "docx"), r.author, viewer)
        return name_, report_export.docx_bytes(r.title, r.body)
    doc = DocumentRepository(db).get(document_id or 0)
    if doc is None:
        raise gone
    path = _original(doc.relative_path)
    if path is None:
        raise ReportError(404, NO_ORIGINAL)
    return doc.filename, path.read_bytes()


def collect_draft(db: Session, author: str, meeting_id: str | None) -> tuple[AssistantReport, bool]:
    """Where an added file goes: this person's latest draft for the meeting, else a new one."""
    repo = AssistantReportRepository(db)
    for r in repo.mine(author):  # newest first
        if r.status == "draft" and r.meeting_id == meeting_id:
            return r, False
    meeting = MeetingRepository(db).get(meeting_id) if meeting_id else None
    if meeting_id and meeting is None:
        raise ReportError(400, "That meeting no longer exists. Choose another, or none.")
    title = f"Report for the {meeting.title}" if meeting else "New report"
    return repo.add(author, title[:MAX_TITLE], meeting_id), True


def sent_consolidated_by(db: Session, meeting_id: str, author: str) -> AssistantReport | None:
    """The consolidated report this person sent for the meeting from Ask the assistant, if any:
    then the meeting page takes no second one from them."""
    found = AssistantReportRepository(db).sent_for_meeting(meeting_id, "consolidated", author)
    return found[-1] if found else None


def sent_title(
    db: Session, kind: str | None, title: str, meeting_id: str | None, on: date | None = None
) -> str:
    """Consolidated: renamed "Consolidated Report 16 Feb 2027" — the date the writer chose, else
    the meeting's date. With neither, the writer is asked for the date."""
    if kind != "consolidated":
        return title
    if on is None and meeting_id:
        meeting = MeetingRepository(db).get(meeting_id)
        on = meeting.meeting_date if meeting else None
    if on is None:
        raise ReportError(400, "Choose the date of the consolidated report.")
    return f"Consolidated Report {on.day} {on:%b} {on.year}"


def check_fields(db: Session, author: str, title: str, body: str, meeting_id: str | None) -> tuple[str, str]:
    title, body = (title or "").strip(), body or ""
    if not title:
        raise ReportError(400, "Give the report a title.")
    if len(title) > MAX_TITLE:
        raise ReportError(400, f"Keep the title under {MAX_TITLE} characters.")
    if len(body) > MAX_BODY:
        raise ReportError(400, f"The report is too long. Keep it under {MAX_BODY:,} characters.")
    if meeting_id and MeetingRepository(db).get(meeting_id) is None:
        raise ReportError(400, "That meeting no longer exists. Choose another, or none.")
    return title, body


def check_recipients(author: str, ids: list[str], required: bool) -> list[str]:
    """One or more board members, each once, in the order chosen."""
    ids = list(dict.fromkeys(i for i in ids if i))
    if not ids and required:
        raise ReportError(400, "Choose who the report goes to.")
    allowed = {r["id"] for r in recipients_for(author)}
    if any(i not in allowed for i in ids):
        raise ReportError(400, "Reports go to board members — not to yourself.")
    return ids


def check_file(r: AssistantReport, filename: str | None, data: bytes, count: int) -> tuple[str, str]:
    if count >= MAX_FILES:
        raise ReportError(400, f"A report can have at most {MAX_FILES} files. Remove one first.")
    clean = clean_filename(filename)
    return clean, check_upload(clean, data)


# Words of the request itself ("write a short report …, and add …"): searching for them finds
# every file called "report", not the subject.
_REQUEST_WORDS = re.compile(
    r"\b(write|make|prepare|draft|create|generate|ready|reports?|short|long|brief|add|include|"
    r"please|from|using|papers?|documents?|based)\b",
    re.I,
)


def _search_text(text: str) -> str:
    """The subject of the request, with "last year" as 2025, so the search finds that year's
    meeting folders and papers."""
    year = today().year
    text = re.sub(r"\blast year\b", str(year - 1), text, flags=re.I)
    text = re.sub(r"\bthis year\b", str(year), text, flags=re.I)
    return _REQUEST_WORDS.sub(" ", text)


def documents_context(db: Session, instructions: str) -> tuple[str, list[str]]:
    """The board documents that match the writer's request, as context for the draft, and a note
    naming each one so the writer can check where the draft came from."""
    hits = DocumentRepository(db).search(_search_text(instructions), limit=8)
    parts: list[str] = []
    used: dict[str, None] = {}
    left = DOCS_CHARS
    for h in hits:
        if left <= 0:
            break
        page = f", page {h.page_number}" if h.page_number else ""
        text = h.content[:left]
        left -= len(text)
        parts.append(f"=== Board document: {h.filename} ({h.meeting}{page}) ===\n{text}")
        used[f"{h.filename} ({h.meeting})"] = None
    if not parts:
        return "", ["No board documents matched what you asked for, so none were used."]
    return "\n\n".join(parts), ["Used from the board documents: " + "; ".join(used) + "."]


def draft(
    db: Session, llm: LLMClient, r: AssistantReport, instructions: str, use_documents: bool = False
) -> list[str]:
    """Asks the model for a draft from the report's files (and, when asked, the board documents
    that match the instructions); returns notes on what it read."""
    instructions = (instructions or "").strip()
    if len(instructions) > MAX_INSTRUCTIONS:
        raise ReportError(400, f"Keep the instructions under {MAX_INSTRUCTIONS:,} characters.")
    files = AssistantReportRepository(db).files_with_data(r.id)
    if not files and not instructions:
        raise ReportError(400, "Upload at least one file or say what the report should cover.")
    parts, notes, left = [], [], CONTEXT_CHARS
    for f in files:
        try:
            text = "\n".join(file_preview.extract(f.filename, f.data))
        except Exception:  # a damaged file: say so and go on with the others
            text = ""
        if not text.strip():
            notes.append(
                f"{f.filename}: its text could not be read (it may be a scanned image), so it was not used."
            )
            continue
        if left <= 0:
            notes.append(
                f"{f.filename}: not used — the earlier files already filled what the assistant can read."
            )
            continue
        if len(text) > left:
            notes.append(f"{f.filename}: only the first part was used — the file is long.")
            text = text[:left]
        left -= len(text)
        parts.append(f"=== File: {f.filename} ===\n{text}")
    if not parts and not instructions:
        raise ReportError(
            400, "None of the files could be read. Upload a file with text, or say what to cover."
        )
    user = f"Report title: {r.title}\n\nInstructions from the writer:\n{instructions or '(none)'}\n\n"
    user += "Attached files:\n\n" + ("\n\n".join(parts) if parts else "(none)")
    if use_documents:
        context, used = documents_context(db, instructions)
        notes += used
        user += "\n\nBoard documents:\n\n" + (context or "(none matched)")
    body = llm.complete([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}])
    repo = AssistantReportRepository(db)
    body = body.strip()[:MAX_BODY]
    heading = re.match(r"# (.+)", body)
    if use_documents and heading:
        # Asked for in the chat, the title was the request itself; the draft's own heading is the
        # name the files and the email carry. The writer can still change it.
        ids = [x.user_id for x in repo.recipients(r.id)]
        repo.save(r, heading.group(1).strip()[:MAX_TITLE], body, r.meeting_id, ids)
    else:
        repo.set_body(r, body)
    return notes


def attention(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Home items: reports sent to this person and not yet opened."""
    return [
        {
            "text": f"{name(r.author)} sent you a report: {r.title}",
            "link": f"/chat?report={r.id}",
            "late": False,
        }
        for r in AssistantReportRepository(db).unread_by(persona_id)
    ]
