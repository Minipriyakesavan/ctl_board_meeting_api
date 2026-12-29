"""Ask the assistant with memory and attached files (CR-01) — business rules.

On top of assistant_service.ask (board documents, calendar, protocol), a chat question also sends:
- the last few turns of the conversation, so a follow-up ("and in 2025?") is understood;
- the notes this person asked the assistant to remember ("remember that I am the CFO"), labelled
  as their own notes, not as board documents;
- the text of the files they attached in the chat (read once, at upload).
Nothing here is saved without the person asking: a memory only from "remember …" or the Memory
panel, and a chat file only when they upload it. They can delete either at any time.
"""

from __future__ import annotations

import re
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.ai.llm_client import LLMClient, LLMError
from app.audit import write_audit
from app.repositories.assistant_chat_repository import AssistantChatRepository
from app.repositories.document_repository import ChunkHit, DocumentRepository
from app.services import assistant_service as base
from app.services.document_extraction import extract_text
from app.services.reports import ReportError, clean_filename

MAX_FILES = 10  # per upload, and attached to one question
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_STORED_CHARS = 200_000  # text kept per file
FILES_CHARS = 12_000  # all attached files together, in one question
MAX_HISTORY = 12  # turns sent back with a question (Qwen's 64k window has room)
HISTORY_CHARS = 4_000  # per turn
MAX_MEMORIES = 50
MAX_MEMORY_CHARS = 500
CONTEXT_CHARS = 24_000  # board pages per question; Qwen 3.5 has a 64k-token window
SEARCH_LIMIT = 12  # pages searched per question
RECENT_POOL = 40  # with "latest", look wider, then keep the newest SEARCH_LIMIT
KEEP_FILES = timedelta(days=1)  # files left behind (the chat was never cleared) go after a day

DOCUMENTS = {".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".xls", ".msg"}
PLAIN = {".txt", ".csv", ".md"}
IMAGES = {".png", ".jpg", ".jpeg"}
FORMATS = "PDF, Word, PowerPoint, Excel, Outlook email, text (.txt, .csv, .md) or a picture (.png, .jpg)"

_FILE_KIND = {"pdf": "pdf", "excel": "xlsx", "xlsx": "xlsx", "spreadsheet": "xlsx"}
_REMEMBER = re.compile(r"^\s*(?:please\s+)?remember(?:\s+that)?\s*[:,-]?\s+(.+)$", re.I | re.S)
# "as a PDF", "in Word", "into a docx", "to Excel": not "what does the attached PDF say?"
_AS_FILE = re.compile(r"\b(?:as|in|into|to)\s+(?:an?\s+)?(pdf|word|docx|excel|xlsx|spreadsheet)\b", re.I)

# "the most recent consolidated report", "latest minutes", "last meeting": newest first.
_RECENT = re.compile(r"\b(recent|latest|newest|last|current|this year)\b", re.I)

_CONSOLIDATED = re.compile(r"\bconsolidat", re.I)
# "last July", "latest from May 2026", "the 08.12.26 report": the person named when, so the
# words decide, not the newest meeting.
_NAMED_WHEN = re.compile(
    r"\b(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|june?|july?|aug(ust)?|sep(t(ember)?)?|"
    r"oct(ober)?|nov(ember)?|dec(ember)?|(19|20)\d\d|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\b",
    re.I,
)

# The chat's own instructions. Release 1's /assistant/ask keeps base.SYSTEM_PROMPT (CR-01).
CHAT_SYSTEM = (
    "You are the CTL Board assistant: a friendly, careful colleague who helps CTL Engineering's "
    "board members find and understand their board papers. You are talking with {name}. "
    "Today is {today}.\n\n"
    "How to talk:\n"
    "- Like a helpful colleague in a chat, warm and natural. {opening} Never open with 'The most "
    "recent … is found in', 'Based on the context' or 'Great question'.\n"
    "- When something is missing from the papers, say so kindly and say what you can tell them.\n\n"
    "Where answers come from:\n"
    "- Answer only from the numbered context documents, the files the user attached and the "
    "earlier turns. Never invent facts, figures, names or dates. If they do not hold the answer, "
    "say so plainly and suggest what the user could ask or where to look.\n"
    "- Each context document shows its file name, its meeting and the meeting's date. When the "
    "user says recent, latest, last or current, use the document with the newest date and say "
    "which meeting and date it is from. If the user names a date or meeting, use that one.\n"
    "- The consolidated report is the executives' combined board report for a meeting; its file "
    "is often named like 'CEO COO CFO CGO CIO Board report 11.18.26' or contains 'Consolidated'.\n"
    "- Cite the context you used inline like [1], [2].\n"
    '- Context named "Board meeting calendar" is the app\'s current list of meetings and '
    "published agendas: use it for questions about the next or upcoming meetings. Context named "
    '"Board protocol and ERISA oversight" is the board\'s governance guide: follow it and cite it '
    "on board procedure, ERISA, fiduciary duties or the ESOP Trustee.\n\n"
    "How to write (Markdown):\n"
    "- Start with the direct answer in one or two sentences. No preamble.\n"
    "- A simple question gets a short answer. Anything longer is laid out in sections: a '## ' "
    "heading for each part, then bullet points, one fact per bullet, with the key figure, name "
    "or file in **bold**. No long paragraphs. Like this:\n"
    "  The November 18, 2026 consolidated report shows revenue up 12% [1].\n"
    "  ## Revenue\n"
    "  - **$63.3M** so far this year, up 12% [1]\n"
    "  ## Backlog\n"
    "  - **$60M** in total [2]\n"
    "- When the user asks for a table, or the answer compares figures, dates or people, give a "
    "Markdown table with a header row.\n"
    "- Plain, warm words for older, non-technical readers. Short paragraphs. Explain any "
    "abbreviation the first time.\n"
    "- Never use LaTeX or $ signs around text; write → for arrows.\n\n"
    "What to ask next:\n"
    "- After the answer, on a line of its own write 'FOLLOW-UP QUESTIONS:' and then three short "
    "questions the person could ask next about the same papers, one per line starting with '- '. "
    "Keep each under 12 words, the way a board member would ask it. Only questions the board "
    "documents can answer."
)
FIRST_OPENING = (
    "This is the first answer in the conversation: start with a short friendly lead-in using "
    "their first name, then the answer in the same sentence, for example: 'Sure, {first} — the "
    "latest consolidated report is from the November 18, 2026 meeting, and revenue is up 12%.'"
)
LATER_OPENING = (
    "The conversation is under way: don't greet again. Start with a natural lead-in that ties to "
    "what was asked, for example 'Here is the backlog picture:' or 'Yes — in that same report, …'."
)
_FOLLOW_UPS = re.compile(r"^\s*(?:#+\s*)?\**\s*follow[- ]?up questions\s*:?\s*\**\s*$", re.I | re.M)
MAX_SUGGESTIONS = 3


def split_follow_ups(answer: str) -> tuple[str, list[str]]:
    """The answer, and the questions the model offers to ask next (after 'FOLLOW-UP QUESTIONS:').
    No such line: the answer as it is, and no questions."""
    m = _FOLLOW_UPS.search(answer)
    if not m:
        return answer, []
    asks = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", x).strip() for x in answer[m.end() :].splitlines()]
    return answer[: m.start()].rstrip(), [a[:200] for a in asks if a][:MAX_SUGGESTIONS]


CHAT_PROMPT = (
    " The user may attach files of their own: they are given under 'Files the user attached'. "
    "Use them like the context, and name the file in bold when you use it. "
    "'Notes the user asked you to remember' are the user's own notes about themselves and how they "
    "like answers: follow them, but they are not board documents and never prove a fact. "
    "Earlier turns of the conversation are given so you can answer follow-up questions."
)


class ChatError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code, self.message = status_code, message


# --- memory ---------------------------------------------------------------------------------
def remembered(question: str) -> str | None:
    """'remember that I am the CFO' -> 'I am the CFO'; anything else -> None."""
    if question.rstrip().endswith("?"):  # "remember when we discussed X?" is a question
        return None
    m = _REMEMBER.match(question)
    return m.group(1).strip().rstrip(".") + "." if m and m.group(1).strip() else None


def check_memory(db: Session, user_id: str, text: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise ChatError(400, "Write what the assistant should remember.")
    if len(text) > MAX_MEMORY_CHARS:
        raise ChatError(400, f"Keep it under {MAX_MEMORY_CHARS} characters.")
    if len(AssistantChatRepository(db).memories(user_id)) >= MAX_MEMORIES:
        raise ChatError(409, f"The assistant keeps up to {MAX_MEMORIES} notes. Delete one first.")
    return text


def memory_view(m: Any) -> dict[str, Any]:
    return {
        "id": m.id,
        "text": m.text,
        "created": f"{m.created_at:%B} {m.created_at.day}, {m.created_at.year}",
    }


# --- files ----------------------------------------------------------------------------------
def _ocr(path: Path) -> str:
    import pytesseract
    from PIL import Image

    with Image.open(path) as im:
        return str(pytesseract.image_to_string(im))


def read_file(filename: str | None, data: bytes) -> tuple[str, str]:
    """(clean name, text read from it). Raises ChatError with a plain sentence."""
    try:
        name = clean_filename(filename)
    except ReportError as e:
        raise ChatError(e.status_code, e.message) from e
    ext = Path(name).suffix.lower()
    if ext not in DOCUMENTS | PLAIN | IMAGES:
        raise ChatError(400, f"“{name}” can’t be read. Attach a {FORMATS}.")
    if not data:
        raise ChatError(400, f"“{name}” is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise ChatError(413, f"“{name}” is larger than 25 MB. Save a smaller copy and try again.")
    if ext in PLAIN:
        text = data.decode("utf-8", errors="replace")
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:  # a reader may hold the file
            path = Path(d) / f"upload{ext}"
            path.write_bytes(data)
            try:
                text = _ocr(path) if ext in IMAGES else "\n\n".join(t for _, t in extract_text(path))
            except Exception as e:  # a damaged or locked file
                raise ChatError(400, f"“{name}” could not be read. It may be damaged or protected.") from e
    text = text.strip()
    if not text:
        raise ChatError(400, f"No words could be read from “{name}”.")
    return name, text[:MAX_STORED_CHARS]


def file_view(f: Any) -> dict[str, Any]:
    return {"id": f.id, "name": f.filename, "size": f.size}


def tidy(db: Session, user_id: str) -> None:
    """Files from a chat that was never cleared (the person closed the browser) go after a day."""
    AssistantChatRepository(db).clear_files(user_id, older_than=KEEP_FILES)


def _files_block(files: list[Any]) -> tuple[str, list[str]]:
    """The attached files' text within one budget, and a sentence for each file cut short."""
    parts: list[str] = []
    cut: list[str] = []
    left = FILES_CHARS
    for f in files:
        share = max(left // max(len(files) - len(parts), 1), 0)
        text = f.text[:share]
        if len(text) < len(f.text):
            cut.append(f"“{f.filename}” is long, so only its beginning was read.")
        parts.append(f"File: {f.filename}\n{text}")
        left -= len(text)
    return "\n\n".join(parts), cut


# --- the question ---------------------------------------------------------------------------
def _history(turns: list[dict[str, str]]) -> list[dict[str, str]]:
    out = []
    for t in turns[-MAX_HISTORY:]:
        role = "assistant" if t.get("role") == "assistant" else "user"
        text = (t.get("text") or "").strip()[:HISTORY_CHARS]
        if text:
            out.append({"role": role, "content": text})
    return out


REWRITE_PROMPT = (
    "You help search the board documents. Using the conversation, rewrite the user's latest "
    "message as one complete question that makes sense on its own: fill in which report, "
    "meeting, date, person or topic it refers to. Keep the user's words about time (recent, "
    "latest, a month or a year). Reply with the question only, on one line."
)


def _standalone(llm: LLMClient, question: str, history: list[dict[str, str]]) -> str:
    """'and what about the CFO part?' after a question about the latest consolidated report ->
    'What did the CFO say in the latest consolidated report?', so the search finds the right
    pages. No conversation yet: the question as it is. The model unreachable: the question with
    the one before it, as before."""
    earlier = [t.get("text", "") for t in history if t.get("role") != "assistant"]
    if not earlier:
        return question
    turns = [{"role": t["role"], "content": t["content"][:800]} for t in _history(history)[-6:]]
    try:
        out = llm.complete(
            [{"role": "system", "content": REWRITE_PROMPT}, *turns, {"role": "user", "content": question}]
        )
    except LLMError:
        out = ""
    line = next((x.strip() for x in out.splitlines() if x.strip()), "")[:300]
    if line:
        return line
    return f"{earlier[-1]} {question}" if len(question.split()) < 8 else question


def _meeting_date(meeting: str) -> date | None:
    from app.services.real_meetings import parse_meeting_folder

    m = parse_meeting_folder(meeting or "")
    return m.when if m else None


def _date_label(hit: ChunkHit) -> str:
    when = _meeting_date(hit.meeting)
    return f", meeting date {when:%B} {when.day}, {when.year}" if when else ""


def _search(repo: DocumentRepository, query: str, recent: bool) -> list[ChunkHit]:
    """Board pages for a question. "The most recent consolidated report": its file may not say
    "consolidated" ("CEO COO CFO … Board report 11.18.26"), so word match alone ranks an older
    one first. With recent, the newest two meetings are searched first, then the rest, newest
    meeting first; within one meeting the best match stays first."""
    if not recent:
        return repo.search(query, limit=SEARCH_LIMIT)
    dated = sorted(
        (m for m in repo.meeting_names() if _meeting_date(m)),
        key=lambda m: _meeting_date(m) or date.min,
        reverse=True,
    )
    # Each folder on its own: searched together, the older one's pages can fill the list.
    newest = [h for m in dated[:2] for h in repo.search(query, limit=SEARCH_LIMIT // 2, meetings=[m])]
    seen = {(h.document_id, h.page_number) for h in newest}
    rest = [h for h in repo.search(query, limit=RECENT_POOL) if (h.document_id, h.page_number) not in seen]
    rest.sort(key=lambda h: _meeting_date(h.meeting) or date.min, reverse=True)
    return (newest + rest)[:SEARCH_LIMIT]


def chat(
    db: Session,
    llm: LLMClient,
    user_id: str,
    actor: str,
    question: str,
    history: list[dict[str, str]],
    file_ids: list[int],
) -> dict[str, Any]:
    repo = AssistantChatRepository(db)
    question = question.strip()
    if not question:
        raise ChatError(400, "Write a question first.")
    if len(file_ids) > MAX_FILES:
        raise ChatError(400, f"Attach up to {MAX_FILES} files to one question.")

    if note := remembered(question):
        row = repo.add_memory(user_id, check_memory(db, user_id, note))
        write_audit(
            user_id, "assistant.memory_add", "assistant", f"{actor} asked the assistant to remember a note"
        )
        return {
            "answer": f"I will remember this: {row.text} You can see or delete it under “Memory”.",
            "citations": [],
            "remembered": memory_view(row),
            "as_file": None,
            "notes": [],
            "suggestions": [],
        }

    files = repo.files_by_id(user_id, file_ids)
    if len(files) != len(set(file_ids)):
        raise ChatError(404, "An attached file is no longer here. Attach it again.")

    search_for = _standalone(llm, question, history)
    if _CONSOLIDATED.search(search_for):  # the file's own words: "CEO COO CFO CGO CIO Board report"
        search_for += " board report ceo coo cfo cgo cio"
    recent = bool(_RECENT.search(search_for)) and not _NAMED_WHEN.search(question)
    docs = _search(DocumentRepository(db), search_for, recent=recent)
    hits = base._calendar_hit(db, search_for) + base._protocol_hits(search_for) + docs[:SEARCH_LIMIT]
    memories = repo.memories(user_id)

    cut: list[str] = []
    suggestions: list[str] = []
    if not hits and not files and not history:
        answer, citations = "I could not find anything about this in the board documents.", []
    else:
        context, included = base._build_context(hits, budget=CONTEXT_CHARS, label=_date_label)
        files_text, cut = _files_block(files)
        from app.clock import today

        system = (
            CHAT_SYSTEM.format(
                today=f"{today():%A, %B} {today().day}, {today().year}",
                name=actor,
                opening=(LATER_OPENING if history else FIRST_OPENING).format(
                    first=actor.split()[0] if actor.split() else actor
                ),
            )
            + CHAT_PROMPT
        )
        if memories:
            system += "\n\nNotes the user asked you to remember:\n" + "\n".join(
                f"- {m.text}" for m in memories
            )
        blocks = [f"Context:\n{context or '(no board documents matched)'}"]
        if files_text:
            blocks.append(f"Files the user attached:\n{files_text}")
        messages = [
            {"role": "system", "content": system},
            *_history(history),
            {"role": "user", "content": "\n\n".join(blocks) + f"\n\nQuestion: {question}"},
        ]
        answer, suggestions = split_follow_ups(llm.complete(messages))  # LLMError: router says try again
        citations = base._citations_used(answer, hits[:included])

    write_audit(
        actor=actor,
        action="assistant.ask",
        target="assistant",
        sentence=f"{actor} asked the assistant a question",
    )
    m = _AS_FILE.search(question)
    return {
        "answer": answer,
        "citations": citations,
        "remembered": None,
        # "Give it to me as a PDF": the app offers the answer as that file straight away.
        "as_file": _FILE_KIND.get(m.group(1).lower(), "docx") if m else None,
        "notes": cut,
        "suggestions": suggestions,
    }
